from uuid import uuid7

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import public as documents
from app.modules.export.domain import JobStatus
from app.modules.export.events import ExportRequested
from app.modules.export.models import ExportJob, ExportTarget
from app.modules.review.events import DocumentApproved
from app.shared.outbox import publish

logger = structlog.get_logger(__name__)


async def queue_exports(session: AsyncSession, event: DocumentApproved) -> None:
    """Creates one job per enabled target of the document's owner (a demo user's own target, or
    the organization's targets); a document without targets stays approved. Contracts are not
    exported: targets receive invoice data."""
    if event.is_contract:
        return
    document = await documents.lock_document(session, event.document_id)
    if document is None:
        logger.info("export_skipped_deleted", document_id=str(event.document_id))
        return
    targets = await session.scalars(
        select(ExportTarget.id).where(
            ExportTarget.enabled, ExportTarget.owner_id.is_not_distinct_from(document.owner_id)
        )
    )
    for target_id in targets:
        job_id = await session.scalar(
            insert(ExportJob)
            .values(
                id=uuid7(),
                document_id=event.document_id,
                target_id=target_id,
                status=JobStatus.PENDING,
            )
            .on_conflict_do_nothing()
            .returning(ExportJob.id)
        )
        if job_id is not None:
            publish(session, ExportRequested(job_id=job_id, document_id=event.document_id))
            logger.info(
                "export_queued",
                document_id=str(event.document_id),
                job_id=str(job_id),
                target_id=str(target_id),
            )
