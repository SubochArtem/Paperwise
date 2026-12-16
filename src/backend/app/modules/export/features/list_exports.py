from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.modules.documents import public as documents
from app.modules.export.domain import JobStatus
from app.modules.export.models import ExportJob, ExportTarget
from app.modules.export.queries import owned_by
from app.modules.export.schemas import ExportJobList, ExportJobOut
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])

MAX_LIMIT = 200


@router.get("/exports")
async def list_exports(
    session: SessionDep,
    user: CurrentUserDep,
    *,
    status: Annotated[list[JobStatus] | None, Query()] = None,
    document_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExportJobList:
    """Jobs of the targets the user manages, newest first."""
    query = select(ExportJob).join(ExportTarget, ExportTarget.id == ExportJob.target_id)
    query = query.where(owned_by(user))
    if status:
        query = query.where(ExportJob.status.in_(status))
    if document_id is not None:
        query = query.where(ExportJob.document_id == document_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.execute(
            query.add_columns(ExportTarget.name)
            .order_by(ExportJob.created_at.desc(), ExportJob.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    infos = await documents.get_documents(session, {job.document_id for job, _ in rows})
    return ExportJobList(
        items=[
            export_job_out(
                job, target_name, info.filename if (info := infos.get(job.document_id)) else None
            )
            for job, target_name in rows
        ],
        total=total or 0,
    )


def export_job_out(job: ExportJob, target_name: str, filename: str | None) -> ExportJobOut:
    return ExportJobOut(
        id=job.id,
        document_id=job.document_id,
        filename=filename,
        target_id=job.target_id,
        target_name=target_name,
        status=JobStatus(job.status),
        attempts=job.attempts,
        response_status=job.response_status,
        error=job.error,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )
