from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete

from app.modules.identity.public import BROWSER_ONLY, SessionCurrentUserDep
from app.modules.notifications import domain
from app.modules.notifications.models import TelegramLinkCode
from app.modules.notifications.schemas import TelegramLinkCodeResponse
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["notifications"])


@router.post(
    "/telegram/link-code",
    status_code=status.HTTP_201_CREATED,
    responses={
        **BROWSER_ONLY,
        status.HTTP_409_CONFLICT: {"description": "The Telegram bot is not configured"},
    },
)
async def create_telegram_link_code(
    session: SessionDep, settings: SettingsDep, user: SessionCurrentUserDep
) -> TelegramLinkCodeResponse:
    """A one-time deep link that connects the Telegram chat that opens it to the current user."""
    if not settings.telegram_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "The Telegram bot is not configured")
    now = datetime.now(UTC)
    await session.execute(
        delete(TelegramLinkCode).where(
            (TelegramLinkCode.user_id == user.id) | (TelegramLinkCode.expires_at <= now)
        )
    )
    code = TelegramLinkCode(
        code=domain.new_link_code(), user_id=user.id, expires_at=now + domain.LINK_CODE_TTL
    )
    session.add(code)
    await session.commit()
    return TelegramLinkCodeResponse(
        url=f"https://t.me/{settings.telegram_bot_username}?start={code.code}",
        expires_at=code.expires_at,
    )
