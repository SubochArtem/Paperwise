import csv
import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.export.features import download_approved
from app.modules.export.router import router
from app.modules.export.tests.factories import add_approved_document, add_counterparty
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.db import get_session

INVOICE: dict[str, Any] = {
    "number": "INV-1",
    "currency": "RUB",
    "supplier": {"name": "ООО Бумажный двор"},
    "lines": [{"description": "Бумага", "gross_amount": "100.00"}],
    "gross_total": "100.00",
}

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.ADMIN)


@pytest.fixture
def current() -> CurrentUser:
    return STAFF


@pytest.fixture
async def client(session: AsyncSession, current: CurrentUser) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: current
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def read_csv(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))


async def test_xlsx_lists_approved_invoices(client: AsyncClient, session: AsyncSession) -> None:
    counterparty_id = await add_counterparty(session, "Бумажный двор")
    await add_approved_document(
        session, filename="a.pdf", invoice=INVOICE, counterparty_id=counterparty_id
    )
    await add_approved_document(session, filename="demo.pdf", owner_id=uuid7())

    response = await client.get("/api/exports/download")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == download_approved.XLSX_MEDIA_TYPE
    assert response.headers["content-disposition"].startswith('attachment; filename="paperwise-')
    assert response.headers["content-disposition"].endswith('-invoices.xlsx"')
    workbook = load_workbook(io.BytesIO(response.content))
    invoices = [[cell.value for cell in row] for row in workbook["Invoices"].iter_rows()]
    header = invoices[0]
    row = dict(zip(header, invoices[1], strict=True))
    assert row["File"] == "a.pdf"
    assert row["Counterparty"] == "Бумажный двор"
    assert row["Auto-approved"] is True
    assert workbook["Lines"].max_row == 2


async def test_csv_filters_by_approval_time_in_order(
    client: AsyncClient, session: AsyncSession
) -> None:
    for day, number in [(3, "late"), (1, "early"), (2, "middle"), (5, "outside")]:
        await add_approved_document(
            session,
            filename=f"{number}.pdf",
            invoice=INVOICE | {"number": number},
            approved_by="user-1",
            approved_at=datetime(2026, 11, day, 21, 30, tzinfo=UTC),
        )

    response = await client.get(
        "/api/exports/download",
        params={
            "format": "csv",
            "approved_from": "2026-11-01T00:00:00+03:00",
            "approved_before": "2026-11-05T00:00:00+03:00",
            "tz": "Europe/Minsk",
        },
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"].endswith('-invoices.csv"')
    rows = read_csv(response.content)
    assert [row["Number"] for row in rows] == ["early", "middle", "late"]
    assert rows[0]["Approved at"] == "2026-11-02T00:30:00+03:00"
    assert rows[0]["Auto-approved"] == "false"


async def test_csv_lines(client: AsyncClient, session: AsyncSession) -> None:
    await add_approved_document(session, invoice=INVOICE)

    response = await client.get("/api/exports/download", params={"format": "csv", "rows": "lines"})

    rows = read_csv(response.content)
    assert [(row["Number"], row["Line"], row["Gross amount"]) for row in rows] == [
        ("INV-1", "1", "100.00")
    ]


async def test_empty_range_gives_header_only(client: AsyncClient) -> None:
    response = await client.get("/api/exports/download", params={"format": "csv"})

    assert response.status_code == 200
    assert read_csv(response.content) == []


@pytest.mark.parametrize(
    "params",
    [
        {"tz": "Mars/Olympus"},
        {"format": "pdf"},
        {"approved_from": "2026-11-01T00:00:00"},
    ],
)
async def test_rejects_bad_params(client: AsyncClient, params: dict[str, str]) -> None:
    response = await client.get("/api/exports/download", params=params)

    assert response.status_code == 422


async def test_rejects_too_many_documents(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(download_approved, "MAX_DOWNLOAD_DOCUMENTS", 1)
    await add_approved_document(session)
    await add_approved_document(session)

    response = await client.get("/api/exports/download")

    assert response.status_code == 422
    assert "narrow the date range" in response.json()["detail"]


DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


@pytest.mark.parametrize("current", [DEMO])
async def test_demo_user_downloads_only_their_own_invoices(
    session: AsyncSession, client: AsyncClient
) -> None:
    await add_approved_document(session, filename="organization.pdf")
    await add_approved_document(session, filename="mine.pdf", owner_id=DEMO.id)

    response = await client.get("/api/exports/download", params={"format": "csv"})

    assert [row["File"] for row in read_csv(response.content)] == ["mine.pdf"]
