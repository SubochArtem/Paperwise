from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.export.models import ExportTarget
from app.modules.export.schemas import ExportTargetIn, GoogleSheetsConfigIn, WebhookConfigIn
from app.modules.identity.public import CurrentUser, owner_scope
from app.shared.config import Settings
from app.shared.network import is_private_host

WEBHOOK_URL_NOT_PUBLIC = "webhook_url_not_public"
TARGET_KIND_NOT_ALLOWED = "target_kind_not_allowed"
SPREADSHEET_IN_USE = "spreadsheet_in_use"
TARGET_EXISTS = "target_exists"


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


async def ensure_allowed_for_demo(
    session: AsyncSession, body: ExportTargetIn, user: CurrentUser
) -> None:
    """Demo users export only to a Google Sheet of their own. The service account can write to
    every spreadsheet shared with it, so a spreadsheet of another owner (e.g. the
    organization's) is refused."""
    owner_id = owner_scope(user)
    if owner_id is None:
        return
    config = body.config
    if not isinstance(config, GoogleSheetsConfigIn):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, TARGET_KIND_NOT_ALLOWED)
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


def ensure_public_webhook(body: ExportTargetIn, settings: Settings) -> None:
    config = body.config
    if settings.webhook_allow_private_networks or not isinstance(config, WebhookConfigIn):
        return
    if config.url.host is None or is_private_host(config.url.host):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, WEBHOOK_URL_NOT_PUBLIC)
