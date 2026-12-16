from datetime import datetime

from pydantic import BaseModel

from app.modules.notifications.domain import NotificationKind
from app.modules.notifications.models import TelegramLink


class TelegramLinkInfo(BaseModel):
    username: str | None
    linked_at: datetime
    muted: list[NotificationKind]

    @classmethod
    def from_model(cls, link: TelegramLink) -> TelegramLinkInfo:
        known = set(NotificationKind)
        return cls(
            username=link.username,
            linked_at=link.linked_at,
            muted=[NotificationKind(kind) for kind in link.muted if kind in known],
        )


class TelegramStatus(BaseModel):
    enabled: bool
    bot_username: str | None
    link: TelegramLinkInfo | None


class TelegramLinkCodeResponse(BaseModel):
    url: str
    expires_at: datetime
