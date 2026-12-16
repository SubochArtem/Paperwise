from collections.abc import Callable
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts.events import ContractExpiring
from app.modules.documents import public as documents
from app.modules.export.events import ExportFailed
from app.modules.extraction.events import ExtractionFailed
from app.modules.identity import public as identity
from app.modules.notifications import domain
from app.modules.notifications.messages import Texts, render, texts, with_link
from app.modules.notifications.models import TelegramLink
from app.modules.notifications.ports import TelegramSender
from app.modules.review import public as review
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired
from app.shared.telegram import TelegramChatUnavailableError

logger = structlog.get_logger(__name__)

type Render = Callable[[Texts, str], str]


class Notify:
    """Event consumers that send Telegram messages.

    Messages about a document go only to its owner: a demo user's document to that user, an
    organization's document to the staff. Broadcasts go to every such linked active user; the
    sender of a Telegram document gets them as a reply to their message. Outcomes (approved,
    rejected) go only to whoever sent the document through Telegram or with an API key; web and
    email uploads get none, their users see the outcome in the app. Muted kinds are skipped.
    A failed send is retried by the outbox for the whole event, so a broadcast may reach some
    chats twice.
    """

    def __init__(self, sender: TelegramSender | None, app_base_url: str) -> None:
        self._sender = sender
        self._base_url = app_base_url

    async def on_review_required(self, session: AsyncSession, event: ReviewRequired) -> None:
        url = domain.review_url(self._base_url, event.review_task_id)
        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.REVIEW_REQUIRED,
            broadcast=True,
            render_text=lambda t, name: with_link(
                render(t.review_required, filename=name), url, t.open_review
            ),
        )

    async def on_extraction_failed(self, session: AsyncSession, event: ExtractionFailed) -> None:
        url = domain.document_url(self._base_url, event.document_id)
        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.EXTRACTION_FAILED,
            broadcast=True,
            render_text=lambda t, name: with_link(
                render(t.extraction_failed, filename=name, reason=event.reason),
                url,
                t.open_document,
            ),
        )

    async def on_export_failed(self, session: AsyncSession, event: ExportFailed) -> None:
        url = domain.failed_exports_url(self._base_url)
        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.EXPORT_FAILED,
            broadcast=True,
            render_text=lambda t, name: with_link(
                render(t.export_failed, filename=name, reason=event.error), url, t.open_exports
            ),
        )

    async def on_document_approved(self, session: AsyncSession, event: DocumentApproved) -> None:
        auto = event.approved_by == review.SYSTEM_APPROVER
        url = domain.document_url(self._base_url, event.document_id)
        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.APPROVED,
            broadcast=False,
            render_text=lambda t, name: with_link(
                render(t.approved_auto if auto else t.approved_reviewed, filename=name),
                url,
                t.open_document,
            ),
        )

    async def on_document_rejected(self, session: AsyncSession, event: DocumentRejected) -> None:
        url = domain.document_url(self._base_url, event.document_id)
        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.REJECTED,
            broadcast=False,
            render_text=lambda t, name: with_link(
                render(t.rejected, filename=name, reason=event.reason), url, t.open_document
            ),
        )

    async def on_contract_expiring(self, session: AsyncSession, event: ContractExpiring) -> None:
        url = domain.contract_url(self._base_url, event.document_id)

        def render_text(t: Texts, _filename: str) -> str:
            # The label is escaped already; render() would escape its markup again.
            text = t.contract_expiring.format(
                contract=t.contract_label(event.number, event.supplier_name),
                end_date=t.format_date(event.end_date),
                days_left=t.days_left(event.days_left),
            )
            return with_link(text, url, t.open_contract)

        await self._deliver(
            session,
            event.document_id,
            domain.NotificationKind.CONTRACT_EXPIRING,
            broadcast=True,
            render_text=render_text,
        )

    async def _deliver(
        self,
        session: AsyncSession,
        document_id: UUID,
        kind: domain.NotificationKind,
        *,
        broadcast: bool,
        render_text: Render,
    ) -> None:
        log = logger.bind(document_id=str(document_id))
        if self._sender is None:
            return
        document = await documents.get_document(session, document_id)
        if document is None:
            log.warning("notification_skipped_unknown_document")
            return
        origin = (
            domain.parse_source_ref(document.source_ref)
            if document.source == documents.DocumentSource.TELEGRAM
            else None
        )
        if not broadcast and origin is None and document.api_uploader_id is None:
            return

        query = (
            select(TelegramLink)
            .where(~TelegramLink.muted.contains([kind.value]))
            .order_by(TelegramLink.chat_id)
        )
        if not broadcast and origin is not None:
            query = query.where(TelegramLink.chat_id == origin.chat_id)
        elif not broadcast:
            query = query.where(TelegramLink.user_id == document.api_uploader_id)
        if document.owner_id is not None:
            query = query.where(TelegramLink.user_id == document.owner_id)
        links = list(await session.scalars(query))
        user_ids = {link.user_id for link in links}
        active = (
            await identity.active_staff_ids(session, user_ids)
            if document.owner_id is None
            else await identity.active_user_ids(session, user_ids)
        )
        for link in links:
            if link.user_id not in active:
                continue
            reply_to = origin.message_id if origin and origin.chat_id == link.chat_id else None
            text = render_text(texts(link.language), document.filename)
            try:
                await self._sender.send_message(link.chat_id, text, reply_to_message_id=reply_to)
            except TelegramChatUnavailableError as error:
                log.warning(
                    "telegram_chat_unavailable", user_id=str(link.user_id), error=str(error)
                )
