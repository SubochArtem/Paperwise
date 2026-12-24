from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.domain import Outcome
from app.modules.analytics.models import DocumentMetric
from app.modules.documents import public as documents
from app.modules.extraction import public as extraction
from app.modules.review import public as review
from app.modules.review.events import DocumentApproved, DocumentRejected

logger = structlog.get_logger(__name__)


async def on_document_approved(session: AsyncSession, event: DocumentApproved) -> None:
    await _record(
        session,
        event.document_id,
        Outcome.APPROVED,
        event.occurred_at,
        auto_approved=event.approved_by == review.SYSTEM_APPROVER,
    )


async def on_document_rejected(session: AsyncSession, event: DocumentRejected) -> None:
    await _record(session, event.document_id, Outcome.REJECTED, event.occurred_at)


async def _record(
    session: AsyncSession,
    document_id: UUID,
    outcome: Outcome,
    finished_at: datetime,
    *,
    auto_approved: bool = False,
) -> None:
    document = await documents.lock_document(session, document_id)
    if document is None:
        logger.info("metrics_skipped_deleted", document_id=str(document_id))
        return
    usage = await extraction.get_usage(session, document_id)
    values = {
        "outcome": outcome.value,
        "auto_approved": auto_approved,
        "received_at": document.created_at,
        "finished_at": finished_at,
        "processing_ms": max(0, round((finished_at - document.created_at).total_seconds() * 1000)),
        "corrections_count": await review.corrections_count(session, document_id),
        "cost": usage.cost,
    }
    statement = insert(DocumentMetric).values(document_id=document_id, **values)
    await session.execute(
        statement.on_conflict_do_update(index_elements=["document_id"], set_=values)
    )
