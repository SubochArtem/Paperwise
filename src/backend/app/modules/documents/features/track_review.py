from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain import DocumentStatus
from app.modules.documents.features.change_status import change_status
from app.modules.documents.models import Document
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired


async def on_review_required(session: AsyncSession, event: ReviewRequired) -> None:
    await change_status(session, event.document_id, DocumentStatus.NEEDS_REVIEW)


async def on_document_approved(session: AsyncSession, event: DocumentApproved) -> None:
    await change_status(
        session,
        event.document_id,
        DocumentStatus.APPROVED,
        reason=f"Approved by {event.approved_by}",
    )
    # The reviewer's choice is final, even when it clears the counterparty.
    await session.execute(
        update(Document)
        .where(Document.id == event.document_id)
        .values(counterparty_id=event.counterparty_id)
    )


async def on_document_rejected(session: AsyncSession, event: DocumentRejected) -> None:
    await change_status(
        session,
        event.document_id,
        DocumentStatus.REJECTED,
        reason=f"Rejected by {event.rejected_by}: {event.reason}",
    )
