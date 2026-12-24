from collections.abc import Mapping
from typing import Protocol

from app.shared.payments import Invoice, InvoiceRequest, PaymentUpdate


class PaymentProvider(Protocol):
    @property
    def name(self) -> str: ...

    async def create_invoice(self, request: InvoiceRequest) -> Invoice:
        """Raises PaymentProviderError."""
        ...

    def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> PaymentUpdate:
        """Checks the signature first; raises InvalidWebhookError."""
        ...
