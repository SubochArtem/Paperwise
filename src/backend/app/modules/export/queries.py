from typing import Annotated, cast
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.export.models import ExportTarget
from app.modules.export.ports import SheetsClient
from app.modules.export.schemas import ExportTargetIn, GoogleSheetsConfigIn, WebhookConfigIn
from app.modules.identity.public import CurrentUser, owner_scope
from app.shared.config import Settings
from app.shared.google_sheets import SheetsApiError
from app.shared.network import is_private_host

WEBHOOK_URL_NOT_PUBLIC = "webhook_url_not_public"
TARGET_KIND_NOT_ALLOWED = "target_kind_not_allowed"
SPREADSHEET_IN_USE = "spreadsheet_in_use"
SPREADSHEET_NOT_OWNED = "spreadsheet_not_owned"
SPREADSHEET_NOT_SHARED = "spreadsheet_not_shared"
SPREADSHEET_CHECK_FAILED = "spreadsheet_check_failed"
TARGET_EXISTS = "target_exists"
NOT_FOUND = 404

logger = structlog.get_logger(__name__)


def get_sheets_client(request: Request) -> SheetsClient | None:
    return cast(SheetsClient | None, getattr(request.app.state, "sheets_client", None))


SheetsClientDep = Annotated[SheetsClient | None, Depends(get_sheets_client)]


def owned_by(user: CurrentUser) -> ColumnElement[bool]:
    """Targets the user manages: the organization's for staff, their own for a demo user."""
    return ExportTarget.owner_id.is_not_distinct_from(owner_scope(user))


async def get_target_or_404(
    session: AsyncSession, user: CurrentUser, target_id: UUID
) -> ExportTarget:
    target = await session.scalar(
        select(ExportTarget).where(ExportTarget.id == target_id, owned_by(user))
    )
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Export target not found")
    return target


async def ensure_spreadsheet_allowed(
    session: AsyncSession, body: ExportTargetIn, user: CurrentUser, sheets: SheetsClient | None
) -> None:
    """Demo users export only to a Google Sheet they own. The service account can write to every
    spreadsheet shared with it, so the Drive owner must be the demo user's Google account, and a
    spreadsheet already used by another owner (e.g. the organization) is refused."""
    owner_id = owner_scope(user)
    config = body.config
    if owner_id is not None and not isinstance(config, GoogleSheetsConfigIn):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, TARGET_KIND_NOT_ALLOWED)
    if not isinstance(config, GoogleSheetsConfigIn):
        return
    if owner_id is not None:
        await _ensure_owned_by(sheets, config.spreadsheet_id, user.email)
    # Serializes saves of one spreadsheet until commit, so two owners cannot both pass the check.
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(config.spreadsheet_id))))
    if owner_id is None:
        return
    in_use = await session.scalar(
        select(
            exists().where(
                ExportTarget.config["spreadsheet_id"].astext == config.spreadsheet_id,
                ExportTarget.owner_id.is_distinct_from(owner_id),
            )
        )
    )
    if in_use:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, SPREADSHEET_IN_USE)


async def _ensure_owned_by(sheets: SheetsClient | None, spreadsheet_id: str, email: str) -> None:
    if sheets is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, SPREADSHEET_CHECK_FAILED)
    try:
        owners = await sheets.get_owner_emails(spreadsheet_id)
    except SheetsApiError as error:
        if error.status_code == NOT_FOUND:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, SPREADSHEET_NOT_SHARED
            ) from None
        logger.warning("spreadsheet_owner_check_failed", error=str(error))
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, SPREADSHEET_CHECK_FAILED) from None
    if email.casefold() not in {owner.casefold() for owner in owners}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, SPREADSHEET_NOT_OWNED)


def ensure_public_webhook(body: ExportTargetIn, settings: Settings) -> None:
    config = body.config
    if settings.webhook_allow_private_networks or not isinstance(config, WebhookConfigIn):
        return
    if config.url.host is None or is_private_host(config.url.host):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, WEBHOOK_URL_NOT_PUBLIC)
