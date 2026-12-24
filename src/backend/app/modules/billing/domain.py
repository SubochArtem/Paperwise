from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.shared.payments import PaymentState


@dataclass(frozen=True)
class Package:
    code: str
    price_usd: Decimal
    documents: int


PACKAGES = (
    Package("starter", Decimal("5.00"), 400),
    Package("pro", Decimal("20.00"), 2000),
    Package("business", Decimal("50.00"), 6000),
)

# A real purchase for cents, to check live payments; offered only while the setting is on.
TEST_PACKAGE = Package("test", Decimal("0.10"), 10)

MAX_ORDERS_PER_HOUR = 10


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    UNDERPAID = "underpaid"
    EXPIRED = "expired"
    FAILED = "failed"


class EntryReason(StrEnum):
    PURCHASE = "purchase"
    DOCUMENT = "document"


def available_packages(*, with_test: bool) -> tuple[Package, ...]:
    return (TEST_PACKAGE, *PACKAGES) if with_test else PACKAGES


def find_package(code: str, *, with_test: bool) -> Package | None:
    packages = available_packages(with_test=with_test)
    return next((package for package in packages if package.code == code), None)


def next_status(
    current: OrderStatus, state: PaymentState, *, paid_usd: Decimal, price_usd: Decimal
) -> OrderStatus:
    """Only `paid` is final: crypto may arrive after the invoice expired, and an underpaid order
    may be topped up. Webhooks can repeat and come out of order."""
    if current == OrderStatus.PAID:
        return current
    match state:
        case PaymentState.CONFIRMED:
            return OrderStatus.PAID if paid_usd >= price_usd else OrderStatus.UNDERPAID
        case PaymentState.PENDING:
            return current
        case PaymentState.EXPIRED | PaymentState.FAILED if current == OrderStatus.UNDERPAID:
            return current
        case PaymentState.EXPIRED:
            return OrderStatus.EXPIRED
        case PaymentState.FAILED:
            return OrderStatus.FAILED
