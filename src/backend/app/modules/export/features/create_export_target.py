from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.modules.export.models import ExportTarget
from app.modules.export.queries import (
    TARGET_EXISTS,
    SheetsClientDep,
    ensure_public_webhook,
    ensure_spreadsheet_allowed,
)
from app.modules.export.schemas import ExportTargetIn, ExportTargetOut
from app.modules.identity.public import BROWSER_ONLY, SessionCurrentUserDep, owner_scope
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])


@router.post(
    "/export-targets",
    status_code=status.HTTP_201_CREATED,
    responses={
        **BROWSER_ONLY,
        status.HTTP_409_CONFLICT: {"description": "A demo user already has a target"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid target, or a kind or spreadsheet not allowed for demo users"
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "The spreadsheet owner could not be checked"
        },
    },
)
async def create_export_target(
    body: ExportTargetIn,
    session: SessionDep,
    settings: SettingsDep,
    user: SessionCurrentUserDep,
    sheets: SheetsClientDep,
) -> ExportTargetOut:
    ensure_public_webhook(body, settings)
    await ensure_spreadsheet_allowed(session, body, user, sheets)
    target = ExportTarget(
        owner_id=owner_scope(user),
        name=body.name,
        kind=body.config.kind,
        config=body.config.to_stored(),
        enabled=body.enabled,
    )
    session.add(target)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, TARGET_EXISTS) from None
    await session.refresh(target)
    return ExportTargetOut.from_model(target)
