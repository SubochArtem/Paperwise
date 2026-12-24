from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from uuid import UUID

from pydantic import BaseModel

from app.modules.billing.domain import OrderStatus
from app.modules.billing.models import Order


class OrderOut(BaseModel):
    id: UUID
    package: str
    price_usd: Decimal
    paid_usd: Decimal
    documents: int
    status: OrderStatus
    payment_url: str | None
    created_at: datetime
    paid_at: datetime | None

    @classmethod
    def from_model(cls, order: Order) -> OrderOut:
        return cls(
            id=order.id,
            package=order.package,
            price_usd=order.price_usd,
            # Rounded down, so an underpaid order never looks fully paid.
            paid_usd=order.paid_usd.quantize(order.price_usd, ROUND_DOWN),
            documents=order.documents,
            status=OrderStatus(order.status),
            payment_url=order.payment_url,
            created_at=order.created_at,
            paid_at=order.paid_at,
        )
