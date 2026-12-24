from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain
from app.modules.documents.domain import DocumentStatus
from app.modules.documents.models import Document, StatusHistory
from app.modules.documents.notifications import notify_status_changed

logger = structlog.get_logger(__name__)


async def change_status(
    session: AsyncSession,
    document_id: UUID,
    to_status: DocumentStatus,
    *,
    reason: str | None = None,
) -> bool:
    """Applies a transition for an event consumer; returns False if the event is stale or repeated,
    or the document was deleted.

    Does not commit: the consumer's transaction also records the processed event.
    """
    # The row lock serialises consumers of different events for the same document.
    document = await session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        # Deleted while its events were still in flight.
        logger.info(
            "status_change_skipped_deleted", document_id=str(document_id), to_status=to_status
        )
        return False

    from_status = DocumentStatus(document.status)
    if not domain.can_transition(from_status, to_status):
        if from_status != to_status:
            logger.info(
                "status_transition_ignored",
                document_id=str(document_id),
                from_status=from_status,
                to_status=to_status,
            )
        return False

    document.status = to_status
    session.add(
        StatusHistory(
            document_id=document_id,
            from_status=from_status,
            to_status=to_status,
            reason=reason[: domain.MAX_STATUS_REASON_LENGTH] if reason else None,
        )
    )
    await session.flush()
    await notify_status_changed(
        session, document_id, to_status, from_status, owner_id=document.owner_id
    )
    logger.info(
        "status_changed", document_id=str(document_id), from_status=from_status, to_status=to_status
    )
    return True
