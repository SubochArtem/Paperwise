from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid7

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.billing.domain import OrderStatus
from app.shared.db import Base


class Balance(Base):
    """Purchased documents a user has left; always equals the sum of their ledger entries."""

    __tablename__ = "balances"
    __table_args__ = (
        CheckConstraint("documents >= 0", name="documents_not_negative"),
        {"schema": "billing"},
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    documents: Mapped[int] = mapped_column(Integer)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = {"schema": "billing"}  # noqa: RUF012

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[UUID] = mapped_column(index=True)
    # Price and size are copied, so changing a package does not change orders made before.
    package: Mapped[str] = mapped_column(String(50))
    price_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    documents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default=OrderStatus.PENDING)
    paid_usd: Mapped[Decimal] = mapped_column(Numeric(18, 8), default=Decimal(0))
    provider: Mapped[str] = mapped_column(String(50))
    provider_invoice_id: Mapped[str | None] = mapped_column(String(200))
    payment_url: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = {"schema": "billing"}  # noqa: RUF012

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[UUID] = mapped_column(index=True)
    documents: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))
    # Unique: an order is credited once and a document is charged once.
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("billing.orders.id"), unique=True)
    document_id: Mapped[UUID | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
