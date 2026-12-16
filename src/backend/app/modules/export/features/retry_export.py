from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.modules.documents import public as documents
from app.modules.export.domain import JobStatus
from app.modules.export.events import ExportRequested
from app.modules.export.features.list_exports import export_job_out
from app.modules.export.models import ExportJob, ExportTarget
from app.modules.export.queries import owned_by
from app.modules.export.schemas import ExportJobOut
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep
from app.shared.outbox import publish

router = APIRouter(tags=["export"])


@router.post(
    "/exports/{job_id:uuid}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Export job not found"},
        status.HTTP_409_CONFLICT: {"description": "Only failed jobs can be retried"},
    },
)
async def retry_export(job_id: UUID, session: SessionDep, user: CurrentUserDep) -> ExportJobOut:
    job = await session.scalar(
        select(ExportJob)
        .join(ExportTarget, ExportTarget.id == ExportJob.target_id)
        .where(ExportJob.id == job_id, owned_by(user))
        .with_for_update(of=ExportJob)
    )
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Export job not found")
    if job.status != JobStatus.FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed jobs can be retried")
    job.status = JobStatus.PENDING
    job.error = None
    job.completed_at = None
    publish(session, ExportRequested(job_id=job.id, document_id=job.document_id))
    target = await session.get_one(ExportTarget, job.target_id)
    document = await documents.get_document(session, job.document_id)
    await session.commit()
    return export_job_out(job, target.name, document.filename if document else None)
