from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models import DocumentMetric
from app.modules.analytics.router import router
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.config import Settings
from app.shared.db import get_session
from app.shared.testing import insert_document

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.ADMIN)


@pytest.fixture
def app(session: AsyncSession) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = Settings(app_env="test", demo_daily_document_limit=5)

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: STAFF
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def add_metric(
    session: AsyncSession,
    finished_at: datetime,
    *,
    outcome: str = "approved",
    auto: bool = True,
    seconds: int = 10,
    corrections: int = 0,
    cost: str | None = "0.001",
    owner_id: UUID | None = None,
) -> None:
    session.add(
        DocumentMetric(
            document_id=await insert_document(session, owner_id=owner_id),
            outcome=outcome,
            auto_approved=auto,
            received_at=finished_at - timedelta(seconds=seconds),
            finished_at=finished_at,
            processing_ms=seconds * 1000,
            corrections_count=corrections,
            cost=Decimal(cost) if cost else None,
        )
    )


async def test_empty_summary(client: AsyncClient) -> None:
    response = await client.get("/api/analytics/summary", params={"days": 3})

    body = response.json()
    assert response.status_code == 200
    assert body["totals"]["finished"] == 0
    assert body["totals"]["stp_rate"] is None
    assert body["totals"]["cost_total"] == "0"
    assert len(body["daily"]) == 3
    assert body["top_issues"] == []


async def test_summary_aggregates_finished_documents(
    client: AsyncClient, session: AsyncSession
) -> None:
    now = datetime.now(UTC)
    await add_metric(session, now, seconds=4)
    await add_metric(session, now, seconds=8)
    await add_metric(session, now, auto=False, seconds=600, corrections=2, cost="0.003")
    await add_metric(session, now, outcome="rejected", auto=False, seconds=60, cost=None)
    await add_metric(session, now - timedelta(days=40))
    await session.flush()

    response = await client.get("/api/analytics/summary", params={"days": 7})

    totals = response.json()["totals"]
    assert totals["finished"] == 4
    assert (totals["approved"], totals["auto_approved"], totals["rejected"]) == (3, 2, 1)
    assert totals["stp_rate"] == 0.5
    assert totals["avg_corrections"] == 2
    assert Decimal(totals["cost_total"]) == Decimal("0.005")
    assert Decimal(totals["cost_avg"]) == Decimal("0.001667")
    assert totals["median_seconds_auto"] == 6
    assert totals["median_seconds_reviewed"] == 600
    today = response.json()["daily"][-1]
    assert (today["auto_approved"], today["reviewed"], today["rejected"]) == (2, 1, 1)


async def test_days_are_local_to_the_time_zone(client: AsyncClient, session: AsyncSession) -> None:
    # 23:30 UTC on Dec 1 is already Dec 2 in Tokyo.
    await add_metric(session, datetime(2026, 12, 1, 23, 30, tzinfo=UTC))
    await session.flush()

    response = await client.get("/api/analytics/summary", params={"days": 365, "tz": "Asia/Tokyo"})

    busy = [day["date"] for day in response.json()["daily"] if day["auto_approved"]]
    assert busy == ["2026-12-02"]


async def test_unknown_time_zone_is_rejected(client: AsyncClient) -> None:
    response = await client.get("/api/analytics/summary", params={"tz": "Mars/Base"})

    assert response.status_code == 422


async def test_top_issues_come_from_validation(client: AsyncClient, session: AsyncSession) -> None:
    run_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO validation.validation_runs (id, document_id, extraction_id, decision)"
            " VALUES (:id, :document_id, :extraction_id, 'review')"
        ),
        {"id": run_id, "document_id": await insert_document(session), "extraction_id": uuid7()},
    )
    for rule in ["total_mismatch", "total_mismatch", "missing_field"]:
        await session.execute(
            text(
                "INSERT INTO validation.validation_issues"
                " (run_id, rule_code, severity, message, params)"
                " VALUES (:run_id, :rule, 'error', 'm', '{}')"
            ),
            {"run_id": run_id, "rule": rule},
        )

    response = await client.get("/api/analytics/summary")

    assert response.json()["top_issues"] == [
        {"rule_code": "total_mismatch", "count": 2},
        {"rule_code": "missing_field", "count": 1},
    ]


async def test_summary_covers_only_the_users_own_documents(
    client: AsyncClient, session: AsyncSession
) -> None:
    now = datetime.now(UTC)
    await add_metric(session, now)
    await add_metric(session, now, owner_id=uuid7())
    await session.flush()

    response = await client.get("/api/analytics/summary", params={"days": 1})

    assert response.json()["totals"]["finished"] == 1


async def test_demo_users_do_not_see_costs(
    app: FastAPI, client: AsyncClient, session: AsyncSession
) -> None:
    demo = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
    app.dependency_overrides[current_user] = lambda: demo
    await add_metric(session, datetime.now(UTC), owner_id=demo.id)
    await session.flush()

    response = await client.get("/api/analytics/summary", params={"days": 1})

    totals = response.json()["totals"]
    assert totals["finished"] == 1
    assert (totals["cost_total"], totals["cost_avg"]) == (None, None)
    assert response.json()["demo_daily"] is None


async def test_staff_see_the_shared_demo_daily_limit(
    client: AsyncClient, session: AsyncSession
) -> None:
    await insert_document(session, owner_id=uuid7())
    await insert_document(session, owner_id=uuid7())
    await insert_document(session)
    await session.execute(
        text(
            "UPDATE documents.documents SET created_at = now() - interval '2 days' WHERE id = :id"
        ),
        {"id": await insert_document(session, owner_id=uuid7())},
    )

    response = await client.get("/api/analytics/summary", params={"days": 1})

    usage = response.json()["demo_daily"]
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    assert (usage["limit"], usage["used"], usage["remaining"]) == (5, 2, 3)
    assert datetime.fromisoformat(usage["resets_at"]) == datetime.combine(
        tomorrow, datetime.min.time(), tzinfo=UTC
    )
