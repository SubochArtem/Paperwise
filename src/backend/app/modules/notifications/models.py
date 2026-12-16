from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, String, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base


class TelegramLink(Base):
    __tablename__ = "telegram_links"
    __table_args__ = {"schema": "notifications"}  # noqa: RUF012

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    username: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(5))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Kinds the user turned off; new kinds are on by default.
    muted: Mapped[list[str]] = mapped_column(ARRAY(String(32)), server_default=text("'{}'"))


class TelegramLinkCode(Base):
    __tablename__ = "telegram_link_codes"
    __table_args__ = {"schema": "notifications"}  # noqa: RUF012

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
