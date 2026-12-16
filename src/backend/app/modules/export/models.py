from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base


class ExportTarget(Base):
    __tablename__ = "export_targets"
    __table_args__ = (
        # A demo user has at most one target; the organization's (null owner) are unlimited.
        Index(
            "uq_export_targets_owner_id",
            "owner_id",
            unique=True,
            postgresql_where=text("owner_id IS NOT NULL"),
        ),
        {"schema": "export"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    # A demo user's target, which receives only their documents; null = the organization's.
    owner_id: Mapped[UUID | None]
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    # Kind-specific settings, including secrets that the API never returns.
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ExportJob(Base):
    __tablename__ = "export_jobs"
    __table_args__ = (
        UniqueConstraint("document_id", "target_id"),
        {"schema": "export"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    # The unique constraint's index also serves lookups by document.
    document_id: Mapped[UUID]
    # Targets with jobs cannot be deleted, only disabled.
    target_id: Mapped[UUID] = mapped_column(
        ForeignKey("export.export_targets.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[str] = mapped_column(String(20), index=True)
    # Delivery rounds: the first one plus manual retries; transient retries are not counted.
    attempts: Mapped[int] = mapped_column(default=0)
    response_status: Mapped[int | None]
    response: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
