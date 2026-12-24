from decimal import Decimal

import pytest

from app.modules.billing.domain import OrderStatus, next_status
from app.shared.payments import PaymentState

PRICE = Decimal("20.00")


@pytest.mark.parametrize(
    ("current", "state", "paid", "expected"),
    [
        (OrderStatus.PENDING, PaymentState.PENDING, "0", OrderStatus.PENDING),
        (OrderStatus.PENDING, PaymentState.CONFIRMED, "20", OrderStatus.PAID),
        (OrderStatus.PENDING, PaymentState.CONFIRMED, "25", OrderStatus.PAID),
        (OrderStatus.PENDING, PaymentState.CONFIRMED, "19.99", OrderStatus.UNDERPAID),
        (OrderStatus.PENDING, PaymentState.EXPIRED, "0", OrderStatus.EXPIRED),
        (OrderStatus.PENDING, PaymentState.FAILED, "0", OrderStatus.FAILED),
        (OrderStatus.UNDERPAID, PaymentState.CONFIRMED, "20", OrderStatus.PAID),
        (OrderStatus.UNDERPAID, PaymentState.EXPIRED, "5", OrderStatus.UNDERPAID),
        (OrderStatus.EXPIRED, PaymentState.CONFIRMED, "20", OrderStatus.PAID),
        (OrderStatus.PAID, PaymentState.EXPIRED, "0", OrderStatus.PAID),
        (OrderStatus.PAID, PaymentState.CONFIRMED, "1", OrderStatus.PAID),
    ],
)
def test_next_status(
    current: OrderStatus, state: PaymentState, paid: str, expected: OrderStatus
) -> None:
    assert next_status(current, state, paid_usd=Decimal(paid), price_usd=PRICE) == expected
