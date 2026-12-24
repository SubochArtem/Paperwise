import hashlib
import hmac
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from decimal import ROUND_DOWN, Decimal
from typing import Any
from uuid import UUID

import httpx2
import structlog

from app.shared.payments import (
    InvalidWebhookError,
    Invoice,
    InvoiceRequest,
    PaymentProviderError,
    PaymentState,
    PaymentUpdate,
)

logger = structlog.get_logger(__name__)

API_URL = "https://api.nowpayments.io/v1"
SANDBOX_API_URL = "https://api-sandbox.nowpayments.io/v1"
SIGNATURE_HEADER = "x-nowpayments-sig"
TIMEOUT_SECONDS = 20.0
CENT = Decimal("0.01")
# A `finished` payment may be short by network fees; NOWPayments has already accepted it.
FINISHED_MIN_SHARE = Decimal("0.99")

_STATES = {
    "waiting": PaymentState.PENDING,
    "confirming": PaymentState.PENDING,
    "confirmed": PaymentState.PENDING,
    "sending": PaymentState.PENDING,
    "partially_paid": PaymentState.CONFIRMED,
    "finished": PaymentState.CONFIRMED,
    "expired": PaymentState.EXPIRED,
    "failed": PaymentState.FAILED,
    "refunded": PaymentState.FAILED,
}


class _Number(str):
    """A JSON number as written: the signature covers the sender's formatting (1e-7, not 1e-07)."""

    __slots__ = ()


def _canonical(value: object) -> str:
    """The same text as JSON.stringify of the value with its keys sorted at every level."""
    match value:
        case _Number():
            return str(value)
        case dict():
            pairs = (f"{_canonical(key)}:{_canonical(value[key])}" for key in sorted(value))
            return "{" + ",".join(pairs) + "}"
        case list():
            return "[" + ",".join(map(_canonical, value)) + "]"
        case _:
            return json.dumps(value, ensure_ascii=False)


def _parse(body: bytes) -> dict[str, Any]:
    data = json.loads(body, parse_int=_Number, parse_float=_Number)
    if not isinstance(data, dict):
        raise ValueError("Not an object")
    return data


def sign(body: bytes, ipn_secret: str) -> str:
    text = _canonical(_parse(body))
    return hmac.new(ipn_secret.encode(), text.encode(), hashlib.sha512).hexdigest()


class NowPaymentsProvider:
    name = "nowpayments"

    def __init__(
        self,
        client: httpx2.AsyncClient,
        *,
        api_key: str,
        ipn_secret: str,
        app_base_url: str,
        sandbox: bool = False,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self._ipn_secret = ipn_secret
        self._app_base_url = app_base_url.rstrip("/")
        self._sandbox = sandbox
        self._api_url = SANDBOX_API_URL if sandbox else API_URL

    async def create_invoice(self, request: InvoiceRequest) -> Invoice:
        billing_page = f"{self._app_base_url}/billing"
        try:
            response = await self._client.post(
                f"{self._api_url}/invoice",
                headers={"x-api-key": self._api_key},
                json={
                    # The API documents a JSON number; cents survive the float exactly as printed.
                    "price_amount": float(request.amount_usd),
                    "price_currency": "usd",
                    "order_id": str(request.order_id),
                    "order_description": request.description,
                    "ipn_callback_url": f"{self._app_base_url}/api/billing/webhook",
                    "success_url": billing_page,
                    "cancel_url": billing_page,
                    "partially_paid_url": billing_page,
                },
            )
        except httpx2.HTTPError as error:
            raise PaymentProviderError(f"Invoice request failed: {error}") from error
        if not response.is_success:
            raise PaymentProviderError(
                f"Invoice request failed: {response.status_code} {response.text[:300]}"
            )
        try:
            data = response.json()
            invoice_id, url = data["id"], data["invoice_url"]
        except (ValueError, KeyError, TypeError) as error:
            raise PaymentProviderError("Unexpected invoice response") from error
        if not isinstance(url, str) or not url.startswith("https://"):
            raise PaymentProviderError("Invoice has no payment page")
        return Invoice(provider_invoice_id=str(invoice_id), payment_url=url)

    def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> PaymentUpdate:
        signature = headers.get(SIGNATURE_HEADER, "")
        try:
            expected = sign(body, self._ipn_secret)
        except (ValueError, RecursionError) as error:
            raise InvalidWebhookError("Malformed body") from error
        if not hmac.compare_digest(signature.strip().encode(), expected.encode()):
            raise InvalidWebhookError("Wrong signature")
        try:
            return _to_update(_parse(body), sandbox=self._sandbox)
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            raise InvalidWebhookError("Unexpected payload") from error


def _to_update(data: Mapping[str, Any], *, sandbox: bool) -> PaymentUpdate:
    order_id = UUID(data["order_id"])
    status = data["payment_status"]
    state = _STATES[status]
    # Repeated and wrong-asset deposits point to the payment they follow. Their amounts do not
    # relate to the order's price, and NOWPayments advises against acting on them automatically.
    if data.get("parent_payment_id") not in (None, "", "0"):
        logger.warning(
            "payment_needs_manual_check",
            order_id=str(order_id),
            payment_id=data.get("payment_id"),
            payment_status=status,
        )
        return PaymentUpdate(order_id, PaymentState.PENDING, Decimal(0))
    if state != PaymentState.CONFIRMED:
        return PaymentUpdate(order_id, state, Decimal(0))
    if data["price_currency"].lower() != "usd":
        raise ValueError("Price is not in USD")
    price = Decimal(data["price_amount"])
    # Sandbox payments are simulated: they finish with nothing actually paid.
    if sandbox and status == "finished":
        return PaymentUpdate(order_id, state, price)
    share = Decimal(data["actually_paid"]) / Decimal(data["pay_amount"])
    if not share.is_finite() or share < 0:
        raise ValueError("Invalid amounts")
    if status == "finished" and share >= FINISHED_MIN_SHARE:
        return PaymentUpdate(order_id, state, price)
    # Anything else is short of the price, whatever rounding makes of the share.
    paid = min(price * share, price - CENT).quantize(CENT, ROUND_DOWN)
    return PaymentUpdate(order_id, state, max(paid, Decimal(0)))


@asynccontextmanager
async def open_nowpayments(
    *, api_key: str, ipn_secret: str, app_base_url: str, sandbox: bool
) -> AsyncIterator[NowPaymentsProvider]:
    async with httpx2.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        yield NowPaymentsProvider(
            client,
            api_key=api_key,
            ipn_secret=ipn_secret,
            app_base_url=app_base_url,
            sandbox=sandbox,
        )
