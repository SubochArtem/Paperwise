"""Value types of the payment port: adapters may not import modules."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from uuid import UUID


@dataclass(frozen=True)
class InvoiceRequest:
    order_id: UUID
    amount_usd: Decimal
    description: str


@dataclass(frozen=True)
class Invoice:
    provider_invoice_id: str
    payment_url: str


class PaymentState(StrEnum):
    PENDING = "pending"
    # Money has arrived and is final; whether it is enough is decided by the order's price.
    CONFIRMED = "confirmed"
    EXPIRED = "expired"
    FAILED = "failed"


@dataclass(frozen=True)
class PaymentUpdate:
    order_id: UUID
    state: PaymentState
    # Total received for the order as far as the provider knows, not the last transfer.
    paid_usd: Decimal


class PaymentProviderError(Exception):
    pass


class InvalidWebhookError(Exception):
    """The webhook is not signed by the provider or cannot be read."""
