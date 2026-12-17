from uuid import UUID

from fastapi import APIRouter, status

from app.modules.export.queries import (
    SheetsClientDep,
    ensure_public_webhook,
    ensure_spreadsheet_allowed,
    get_target_or_404,
)
from app.modules.export.schemas import ExportTargetIn, ExportTargetOut
from app.modules.identity.public import BROWSER_ONLY, SessionCurrentUserDep
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])


@router.put(
    "/export-targets/{target_id:uuid}",
    responses={
        **BROWSER_ONLY,
        status.HTTP_404_NOT_FOUND: {"description": "Export target not found"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid target, or a kind or spreadsheet not allowed for demo users"
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "The spreadsheet owner could not be checked"
        },
    },
)
async def update_export_target(
    target_id: UUID,
    body: ExportTargetIn,
    *,
    session: SessionDep,
    settings: SettingsDep,
    user: SessionCurrentUserDep,
    sheets: SheetsClientDep,
) -> ExportTargetOut:
    ensure_public_webhook(body, settings)
    target = await get_target_or_404(session, user, target_id)
    await ensure_spreadsheet_allowed(session, body, user, sheets)
    target.name = body.name
    target.enabled = body.enabled
    target.kind = body.config.kind
    target.config = body.config.to_stored(target.config)
    await session.commit()
    await session.refresh(target)
    return ExportTargetOut.from_model(target)
