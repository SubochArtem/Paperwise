"""Payment provider for local development: nobody pays, webhooks are sent by hand.

uv run python -m app.infrastructure.fake_payments <order id> <amount in USD>
"""

import argparse
import hashlib
import hmac
import json
from collections.abc import Mapping
from decimal import Decimal
from uuid import UUID

import httpx2

from app.shared.payments import (
    InvalidWebhookError,
    Invoice,
    InvoiceRequest,
    PaymentState,
    PaymentUpdate,
)

SIGNATURE_HEADER = "x-fake-signature"
_SECRET = b"paperwise-fake-payments"


def sign(body: bytes) -> str:
    return hmac.new(_SECRET, body, hashlib.sha256).hexdigest()


def webhook_body(update: PaymentUpdate) -> bytes:
    return json.dumps(
        {
            "order_id": str(update.order_id),
            "state": update.state,
            "paid_usd": str(update.paid_usd),
        }
    ).encode()


class FakePaymentProvider:
    name = "fake"

    async def create_invoice(self, request: InvoiceRequest) -> Invoice:
        return Invoice(
            provider_invoice_id=f"fake-{request.order_id}",
            payment_url=f"https://payments.invalid/{request.order_id}",
        )

    def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> PaymentUpdate:
        signature = headers.get(SIGNATURE_HEADER, "")
        if not hmac.compare_digest(signature.encode(), sign(body).encode()):
            raise InvalidWebhookError("Wrong signature")
        try:
            data = json.loads(body)
            return PaymentUpdate(
                order_id=UUID(data["order_id"]),
                state=PaymentState(data["state"]),
                paid_usd=Decimal(data["paid_usd"]),
            )
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            raise InvalidWebhookError("Malformed body") from error


def main() -> None:
    parser = argparse.ArgumentParser(description="Confirm a fake payment of a local order")
    parser.add_argument("order_id", type=UUID)
    parser.add_argument("amount", type=Decimal)
    parser.add_argument("--state", type=PaymentState, default=PaymentState.CONFIRMED)
    parser.add_argument("--api", default="http://localhost:8000")
    args = parser.parse_args()
    body = webhook_body(PaymentUpdate(args.order_id, args.state, args.amount))
    response = httpx2.post(
        f"{args.api}/api/billing/webhook", content=body, headers={SIGNATURE_HEADER: sign(body)}
    )
    print(response.status_code, response.text)


if __name__ == "__main__":
    main()
