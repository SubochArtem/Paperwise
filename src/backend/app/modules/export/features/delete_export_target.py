from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select

from app.modules.export.models import ExportJob
from app.modules.export.queries import get_target_or_404
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])


@router.delete(
    "/export-targets/{target_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Export target not found"},
        status.HTTP_409_CONFLICT: {"description": "Target has export jobs; disable it instead"},
    },
)
async def delete_export_target(
    target_id: UUID, session: SessionDep, user: CurrentUserDep
) -> Response:
    target = await get_target_or_404(session, user, target_id)
    if await session.scalar(select(exists().where(ExportJob.target_id == target_id))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Target has export jobs; disable it instead")
    await session.delete(target)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
