from fastapi import APIRouter
from sqlalchemy import func, select

from app.modules.export.models import ExportTarget
from app.modules.export.queries import owned_by
from app.modules.export.schemas import ExportTargetOut
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])


@router.get("/export-targets")
async def list_export_targets(session: SessionDep, user: CurrentUserDep) -> list[ExportTargetOut]:
    targets = await session.scalars(
        select(ExportTarget)
        .where(owned_by(user))
        .order_by(func.lower(ExportTarget.name), ExportTarget.id)
    )
    return [ExportTargetOut.from_model(target) for target in targets]
