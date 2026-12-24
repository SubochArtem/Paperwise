from datetime import date, datetime
from uuid import UUID, uuid7

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.crypto import EncryptedText
from app.shared.db import Base


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        # Duplicates are detected per owner, so one user's upload reveals nothing about another's.
        UniqueConstraint(
            "owner_id",
            "file_hash",
            name="uq_documents_owner_id_file_hash",
            postgresql_nulls_not_distinct=True,
        ),
        {"schema": "documents"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    # Demo user (identity) who uploaded the document; null for the organization's documents.
    owner_id: Mapped[UUID | None] = mapped_column(index=True)
    # Indexed for the check whether another document still uses the file.
    file_key: Mapped[str] = mapped_column(String(200), index=True)
    file_hash: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    page_count: Mapped[int | None]
    source: Mapped[str] = mapped_column(String(20))
    source_ref: Mapped[str | None] = mapped_column(String(500))
    doc_type: Mapped[str | None] = mapped_column(String(50))
    # Copied from validation and review events, so the list can be filtered by it.
    counterparty_id: Mapped[UUID | None] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DemoDailyIntake(Base):
    """New demo documents per UTC day, all demo users together; deleting a document does not
    give its place back."""

    __tablename__ = "demo_daily_intake"
    __table_args__ = {"schema": "documents"}  # noqa: RUF012

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    accepted: Mapped[int]


class StatusHistory(Base):
    __tablename__ = "status_history"
    __table_args__ = {"schema": "documents"}  # noqa: RUF012

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.documents.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(1000))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Mailbox(Base):
    __tablename__ = "mailboxes"
    __table_args__ = (
        # A demo user has at most one mailbox; the organization's (null owner) are unlimited.
        Index(
            "uq_mailboxes_owner_id",
            "owner_id",
            unique=True,
            postgresql_where=text("owner_id IS NOT NULL"),
        ),
        {"schema": "documents"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    # A demo user's mailbox; null = the organization's.
    owner_id: Mapped[UUID | None]
    name: Mapped[str] = mapped_column(String(200))
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int]
    use_ssl: Mapped[bool] = mapped_column(default=True)
    username: Mapped[str] = mapped_column(String(255))
    # The API never returns it.
    password: Mapped[str] = mapped_column(EncryptedText)
    folder: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(default=True)
    # Null until the first poll, which only records the current position (no history import).
    last_uid: Mapped[int | None] = mapped_column(BigInteger)
    uid_validity: Mapped[int | None] = mapped_column(BigInteger)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
