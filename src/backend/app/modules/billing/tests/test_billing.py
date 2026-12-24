import asyncio
from collections.abc import AsyncIterator, Mapping
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.infrastructure.fake_payments import (
    SIGNATURE_HEADER,
    FakePaymentProvider,
    sign,
    webhook_body,
)
from app.modules.billing.cli import settle_order
from app.modules.billing.domain import MAX_ORDERS_PER_HOUR
from app.modules.billing.features.receive_payment import apply_payment
from app.modules.billing.models import Balance, LedgerEntry, Order
from app.modules.billing.public import purchased_documents
from app.modules.billing.router import router, webhook_router
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.config import Settings
from app.shared.db import create_session_factory, get_session
from app.shared.payments import (
    Invoice,
    InvoiceRequest,
    PaymentProviderError,
    PaymentState,
    PaymentUpdate,
)

DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
OTHER = CurrentUser(id=uuid7(), email="other@example.com", role=Role.DEMO)
ADMIN = CurrentUser(id=uuid7(), email="admin@example.com", role=Role.ADMIN)


class BrokenProvider:
    name = "broken"

    async def create_invoice(self, request: InvoiceRequest) -> Invoice:
        raise PaymentProviderError("down")

    def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> PaymentUpdate:
        raise NotImplementedError


@pytest.fixture
def app(session: AsyncSession) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.include_router(webhook_router, prefix="/api")
    app.state.settings = Settings(app_env="test")
    app.state.payment_provider = FakePaymentProvider()

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    sign_in(app, DEMO)
    return app


def sign_in(app: FastAPI, user: CurrentUser) -> None:
    app.dependency_overrides[current_user] = lambda: user


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def buy(client: AsyncClient, package: str = "pro") -> dict[str, Any]:
    response = await client.post("/api/billing/orders", json={"package": package})
    assert response.status_code == 201, response.text
    order: dict[str, Any] = response.json()
    return order


async def notify(
    client: AsyncClient, order_id: str, paid: str, state: PaymentState = PaymentState.CONFIRMED
) -> int:
    body = webhook_body(PaymentUpdate(UUID(order_id), state, Decimal(paid)))
    response = await client.post(
        "/api/billing/webhook", content=body, headers={SIGNATURE_HEADER: sign(body)}
    )
    return response.status_code


async def test_packages(client: AsyncClient, app: FastAPI) -> None:
    body = (await client.get("/api/billing/packages")).json()
    assert body["purchases_enabled"] is True
    assert {"code": "pro", "price_usd": "20.00", "documents": 2000} in body["items"]

    assert body["support_email"] is None

    app.state.payment_provider = None
    app.state.settings = Settings(app_env="test", support_email="help@example.com")
    body = (await client.get("/api/billing/packages")).json()
    assert (body["purchases_enabled"], body["support_email"]) == (False, "help@example.com")


async def test_test_package_is_sold_only_when_enabled(
    client: AsyncClient, app: FastAPI, session: AsyncSession
) -> None:
    async def codes() -> list[str]:
        items = (await client.get("/api/billing/packages")).json()["items"]
        return [item["code"] for item in items]

    assert "test" not in await codes()
    refused = await client.post("/api/billing/orders", json={"package": "test"})
    assert refused.status_code == 404

    app.state.settings = Settings(app_env="test", billing_test_package=True)
    assert await codes() == ["test", "starter", "pro", "business"]
    await notify(client, (await buy(client, "test"))["id"], "0.10")
    assert await purchased_documents(session, DEMO.id) == 10


async def test_paid_order_is_credited_once(client: AsyncClient, session: AsyncSession) -> None:
    order = await buy(client)
    assert order["status"] == "pending"
    assert (order["price_usd"], order["paid_usd"]) == ("20.00", "0.00")
    assert order["payment_url"]
    assert await purchased_documents(session, DEMO.id) == 0

    assert await notify(client, order["id"], "20") == 204
    assert await notify(client, order["id"], "20") == 204
    assert await notify(client, order["id"], "0", PaymentState.EXPIRED) == 204

    assert await purchased_documents(session, DEMO.id) == 2000
    listed = (await client.get("/api/billing/orders")).json()
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "paid"
    assert listed["items"][0]["paid_at"] is not None


async def test_orders_add_up_to_the_ledger(client: AsyncClient, session: AsyncSession) -> None:
    for package, price in (("starter", "5"), ("pro", "20")):
        await notify(client, (await buy(client, package))["id"], price)

    assert await purchased_documents(session, DEMO.id) == 2400
    assert await session.scalar(select(func.sum(LedgerEntry.documents))) == 2400


async def test_underpaid_order_is_credited_after_a_top_up(
    client: AsyncClient, session: AsyncSession
) -> None:
    order = await buy(client)

    await notify(client, order["id"], "19.999")
    listed = (await client.get("/api/billing/orders")).json()["items"][0]
    assert (listed["status"], listed["paid_usd"]) == ("underpaid", "19.99")
    assert await purchased_documents(session, DEMO.id) == 0

    await notify(client, order["id"], "20")
    assert await purchased_documents(session, DEMO.id) == 2000


async def test_settling_an_order_by_hand_credits_it_once(
    client: AsyncClient, session: AsyncSession
) -> None:
    order = await buy(client)
    await notify(client, order["id"], "0", PaymentState.EXPIRED)

    assert "Credited 2000" in await settle_order(session, UUID(order["id"]))
    assert "Already paid" in await settle_order(session, UUID(order["id"]))
    assert await settle_order(session, uuid7()) == "Order not found"
    assert await purchased_documents(session, DEMO.id) == 2000


async def test_webhook_must_be_signed_and_known(client: AsyncClient, app: FastAPI) -> None:
    order = await buy(client)
    body = webhook_body(PaymentUpdate(UUID(order["id"]), PaymentState.CONFIRMED, Decimal(20)))

    unsigned = await client.post("/api/billing/webhook", content=body)
    forged = await client.post(
        "/api/billing/webhook", content=body, headers={SIGNATURE_HEADER: sign(b"other")}
    )
    assert (unsigned.status_code, forged.status_code) == (400, 400)
    assert (await client.get("/api/billing/orders")).json()["items"][0]["status"] == "pending"
    assert await notify(client, str(uuid7()), "20") == 404

    app.state.payment_provider = None
    assert await notify(client, order["id"], "20") == 404


async def test_orders_of_other_users_are_hidden(client: AsyncClient, app: FastAPI) -> None:
    await buy(client)
    sign_in(app, OTHER)
    assert (await client.get("/api/billing/orders")).json() == {"items": [], "total": 0}


async def test_refused_orders(client: AsyncClient, app: FastAPI) -> None:
    async def order(package: str = "pro", **headers: str) -> int:
        response = await client.post(
            "/api/billing/orders", json={"package": package}, headers=headers
        )
        return response.status_code

    assert await order("unknown") == 404
    assert await order(Authorization="Bearer pw_key") == 403
    sign_in(app, ADMIN)
    assert await order() == 409
    app.state.payment_provider = None
    assert await order() == 503


async def test_orders_per_hour_are_limited(client: AsyncClient) -> None:
    for _ in range(MAX_ORDERS_PER_HOUR):
        await buy(client)
    response = await client.post("/api/billing/orders", json={"package": "pro"})
    assert response.status_code == 429


async def test_provider_failure_marks_the_order(client: AsyncClient, app: FastAPI) -> None:
    app.state.payment_provider = BrokenProvider()
    response = await client.post("/api/billing/orders", json={"package": "pro"})
    assert response.status_code == 502
    assert (await client.get("/api/billing/orders")).json()["items"][0]["status"] == "failed"


async def test_quota_adds_purchased_documents(
    client: AsyncClient, app: FastAPI, session: AsyncSession
) -> None:
    await session.execute(
        text(
            "INSERT INTO identity.users (id, email, role, documents_uploaded)"
            " VALUES (:id, :email, 'demo', 3)"
        ),
        {"id": DEMO.id, "email": DEMO.email},
    )
    session.add(Balance(user_id=DEMO.id, documents=400))
    await session.flush()

    assert (await client.get("/api/quota")).json() == {
        "unlimited": False,
        "limit": 20,
        "used": 3,
        "purchased": 400,
        "remaining": 417,
    }
    sign_in(app, ADMIN)
    quota = (await client.get("/api/quota")).json()
    assert quota["unlimited"] is True
    assert quota["remaining"] is None


async def test_concurrent_webhooks_credit_once(engine: AsyncEngine) -> None:
    sessions = create_session_factory(engine)
    user_id = uuid7()
    order = Order(
        user_id=user_id, package="pro", price_usd=Decimal(20), documents=2000, provider="fake"
    )
    async with sessions() as session:
        session.add(order)
        await session.commit()
    update = PaymentUpdate(order.id, PaymentState.CONFIRMED, Decimal(20))

    async def deliver() -> None:
        async with sessions() as session:
            await apply_payment(session, "fake", update)

    try:
        await asyncio.gather(*(deliver() for _ in range(5)))
        async with sessions() as session:
            assert await purchased_documents(session, user_id) == 2000
    finally:
        async with sessions() as session:
            for model in (LedgerEntry, Balance, Order):
                await session.execute(delete(model).where(model.user_id == user_id))
            await session.commit()
