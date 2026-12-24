import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import public as documents
from app.modules.identity import public as identity
from app.modules.notifications import domain
from app.modules.notifications.messages import Texts, render, texts, with_link
from app.modules.notifications.models import TelegramLink
from app.shared.config import Settings

logger = structlog.get_logger(__name__)


async def receive_from_telegram(
    session: AsyncSession,
    storage: documents.FileStorage,
    link: TelegramLink,
    data: bytes,
    *,
    filename: str | None,
    message_id: int,
    settings: Settings,
) -> str:
    """Takes in a file sent to the bot on behalf of the chat's user; returns the reply."""
    t = texts(link.language)
    user = await identity.get_active_user(session, link.user_id)
    if user is None:
        return t.not_linked
    origin = domain.TelegramOrigin(chat_id=link.chat_id, message_id=message_id)
    try:
        result = await documents.receive_user_document(
            session,
            storage,
            settings,
            user,
            data,
            filename=filename,
            source=documents.DocumentSource.TELEGRAM,
            source_ref=domain.source_ref(origin),
        )
    except (
        identity.DocumentQuotaExceededError,
        documents.DemoDailyLimitError,
        documents.EmptyFileError,
        documents.UnsupportedFileTypeError,
    ) as error:
        return _refusal(t, error, settings)

    document = result.document
    url = domain.document_url(settings.app_base_url, document.id)
    logger.info(
        "telegram_document_received",
        document_id=str(document.id),
        user_id=str(link.user_id),
        duplicate=result.duplicate,
    )
    if result.duplicate:
        status = documents.DocumentStatus(document.status)
        reply = render(t.duplicate, filename=document.filename, status=t.statuses[status])
        return with_link(reply, url, t.open_original)
    return with_link(render(t.received, filename=document.filename), url, t.open_document)


def _refusal(t: Texts, error: Exception, settings: Settings) -> str:
    match error:
        case identity.DocumentQuotaExceededError():
            return _offer(t, render(t.quota_exceeded, limit=settings.demo_document_quota), settings)
        case documents.DemoDailyLimitError():
            return _offer(t, t.daily_limit, settings)
        case documents.EmptyFileError():
            return t.empty
        case _:
            return t.unsupported


def _offer(t: Texts, reply: str, settings: Settings) -> str:
    if settings.payment_provider is None:
        return reply
    return with_link(reply, domain.billing_url(settings.app_base_url), t.buy_documents)
