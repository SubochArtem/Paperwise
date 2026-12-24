import hashlib
import hmac
import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx2
import pytest

from app.infrastructure.nowpayments import SIGNATURE_HEADER, NowPaymentsProvider, sign
from app.modules.billing.ports import PaymentProvider
from app.shared.payments import (
    InvalidWebhookError,
    InvoiceRequest,
    PaymentProviderError,
    PaymentState,
    PaymentUpdate,
)

SECRET = "ipn-secret"
ORDER_ID = UUID("01980000-0000-7000-8000-000000000001")
REQUEST = InvoiceRequest(ORDER_ID, Decimal("5.00"), "Paperwise: 400 documents")


def make_provider(
    handler: Callable[[httpx2.Request], httpx2.Response] = lambda _: httpx2.Response(500),
    *,
    sandbox: bool = False,
) -> NowPaymentsProvider:
    return NowPaymentsProvider(
        httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        api_key="api-key",
        ipn_secret=SECRET,
        app_base_url="https://paperwise.test/",
        sandbox=sandbox,
    )


def receive(*, sandbox: bool = False, **changes: Any) -> PaymentUpdate:
    payload = {
        "payment_id": 123456789,
        "parent_payment_id": None,
        "invoice_id": 4522625843,
        "payment_status": "finished",
        "price_amount": 20,
        "price_currency": "usd",
        "pay_amount": 64.5,
        "actually_paid": 64.5,
        "actually_paid_at_fiat": 0,
        "pay_currency": "trx",
        "order_id": str(ORDER_ID),
        "fee": {"currency": "btc", "depositFee": 0.09853637216235617, "serviceFee": 0},
    } | changes
    body = json.dumps(payload).encode()
    provider = make_provider(sandbox=sandbox)
    return provider.parse_webhook(body, {SIGNATURE_HEADER: sign(body, SECRET)})


async def test_creates_an_invoice() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        url = "https://nowpayments.io/payment/?iid=4522625843"
        return httpx2.Response(200, json={"id": "4522625843", "invoice_url": url})

    provider: PaymentProvider = make_provider(handler)
    invoice = await provider.create_invoice(REQUEST)

    assert invoice.provider_invoice_id == "4522625843"
    assert invoice.payment_url == "https://nowpayments.io/payment/?iid=4522625843"
    assert str(seen[0].url) == "https://api.nowpayments.io/v1/invoice"
    assert seen[0].headers["x-api-key"] == "api-key"
    assert json.loads(seen[0].content) == {
        "price_amount": 5.0,
        "price_currency": "usd",
        "order_id": str(ORDER_ID),
        "order_description": "Paperwise: 400 documents",
        "ipn_callback_url": "https://paperwise.test/api/billing/webhook",
        "success_url": "https://paperwise.test/billing",
        "cancel_url": "https://paperwise.test/billing",
        "partially_paid_url": "https://paperwise.test/billing",
    }


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(403, json={"message": "Invalid api key"}),
        httpx2.Response(200, json={"id": "1"}),
        httpx2.Response(200, json=[]),
        httpx2.Response(200, text="<html>"),
        httpx2.Response(200, json={"id": "1", "invoice_url": "javascript:alert(1)"}),
    ],
)
async def test_refused_or_odd_invoice_responses(response: httpx2.Response) -> None:
    with pytest.raises(PaymentProviderError):
        await make_provider(lambda _: response).create_invoice(REQUEST)


async def test_network_failure() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    with pytest.raises(PaymentProviderError):
        await make_provider(handler).create_invoice(REQUEST)


def test_signature_covers_sorted_json_with_the_numbers_as_sent() -> None:
    body = '{"b": {"z": 1e-7, "a": [1, {"d": null, "c": true}]}, "a": 0.10, "é": "/ü"}'.encode()
    canonical = '{"a":0.10,"b":{"a":[1,{"c":true,"d":null}],"z":1e-7},"é":"/ü"}'
    expected = hmac.new(SECRET.encode(), canonical.encode(), hashlib.sha512).hexdigest()
    assert sign(body, SECRET) == expected


@pytest.mark.parametrize(
    ("changes", "state", "paid"),
    [
        ({}, PaymentState.CONFIRMED, "20"),
        ({"actually_paid": 64.2}, PaymentState.CONFIRMED, "20"),
        ({"actually_paid": 32.25}, PaymentState.CONFIRMED, "10"),
        (
            {"payment_status": "partially_paid", "actually_paid": 48.375},
            PaymentState.CONFIRMED,
            "15",
        ),
        # A partial payment never adds up to the price, e.g. when it came in another coin.
        (
            {"payment_status": "partially_paid", "actually_paid": 900},
            PaymentState.CONFIRMED,
            "19.99",
        ),
        ({"payment_status": "waiting", "actually_paid": 0}, PaymentState.PENDING, "0"),
        ({"payment_status": "confirmed"}, PaymentState.PENDING, "0"),
        ({"payment_status": "expired"}, PaymentState.EXPIRED, "0"),
        ({"payment_status": "failed"}, PaymentState.FAILED, "0"),
        ({"payment_status": "refunded"}, PaymentState.FAILED, "0"),
        # Repeated and wrong-asset deposits are left to a person.
        ({"parent_payment_id": 987654321}, PaymentState.PENDING, "0"),
    ],
)
def test_payment_statuses(changes: dict[str, Any], state: PaymentState, paid: str) -> None:
    assert receive(**changes) == PaymentUpdate(ORDER_ID, state, Decimal(paid))


def test_finished_without_money_counts_only_in_the_sandbox() -> None:
    assert receive(actually_paid=0).paid_usd == 0
    assert receive(actually_paid=0, sandbox=True).paid_usd == 20


@pytest.mark.parametrize(
    "changes",
    [
        {"order_id": None},
        {"order_id": "RGDBP-21314"},
        {"payment_status": "unheard_of"},
        {"price_currency": "eur"},
        {"pay_amount": 0},
        {"actually_paid": None},
        {"actually_paid": -1},
    ],
)
def test_unexpected_payloads(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidWebhookError):
        receive(**changes)


@pytest.mark.parametrize(
    "body", [b"", b"not json", b"[]", b"\xff", b"[" * 200_000, b'{"order_id": "1"}']
)
def test_unsigned_webhooks(body: bytes) -> None:
    for headers in ({}, {SIGNATURE_HEADER: "0" * 128}, {SIGNATURE_HEADER: "é"}):
        with pytest.raises(InvalidWebhookError):
            make_provider().parse_webhook(body, headers)
