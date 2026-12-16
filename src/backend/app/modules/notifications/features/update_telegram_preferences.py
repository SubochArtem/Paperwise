from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.modules.identity.public import CurrentUserDep
from app.modules.notifications.domain import NotificationKind
from app.modules.notifications.models import TelegramLink
from app.modules.notifications.schemas import TelegramLinkInfo
from app.shared.db import SessionDep

router = APIRouter(tags=["notifications"])


class TelegramPreferences(BaseModel):
    muted: list[NotificationKind]


@router.put(
    "/telegram/preferences",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Telegram is not linked"}},
)
async def update_telegram_preferences(
    body: TelegramPreferences, session: SessionDep, user: CurrentUserDep
) -> TelegramLinkInfo:
    link = await session.get(TelegramLink, user.id)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram is not linked")
    link.muted = sorted({kind.value for kind in body.muted})
    await session.commit()
    await session.refresh(link)
    return TelegramLinkInfo.from_model(link)
