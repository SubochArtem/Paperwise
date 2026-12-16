import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties import public
from app.modules.counterparties.router import router
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.db import get_session

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.REVIEWER)
DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


@pytest.fixture
def viewer() -> list[CurrentUser]:
    """The user of the next requests; a test may switch it."""
    return [STAFF]


@pytest.fixture
async def client(session: AsyncSession, viewer: list[CurrentUser]) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: viewer[0]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def create(client: AsyncClient, **body: Any) -> dict[str, Any]:
    response = await client.post("/api/counterparties", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


async def test_create_and_get(client: AsyncClient) -> None:
    created = await create(
        client, name='  ООО  "Ромашка" ', tax_id=" 7707083893 ", aliases=["Romashka", "Ромашка"]
    )

    assert created["name"] == 'ООО "Ромашка"'
    assert created["tax_id"] == "7707083893"
    assert created["aliases"] == ["Romashka"]
    response = await client.get(f"/api/counterparties/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


async def test_create_rejects_blank_name(client: AsyncClient) -> None:
    response = await client.post("/api/counterparties", json={"name": "  "})
    assert response.status_code == 422


async def test_tax_id_is_unique_after_normalization(client: AsyncClient) -> None:
    await create(client, name="Ромашка", tax_id="7707083893")

    response = await client.post(
        "/api/counterparties", json={"name": "Другая", "tax_id": "7707-083-893"}
    )

    assert response.status_code == 409


async def test_list_search_and_paging(client: AsyncClient) -> None:
    await create(client, name="Ромашка", tax_id="7707083893")
    await create(client, name="Acme", aliases=["Акме Рус"])
    await create(client, name="Василёк")

    page = (await client.get("/api/counterparties", params={"limit": 2})).json()
    assert page["total"] == 3
    assert [c["name"] for c in page["items"]] == ["Acme", "Василёк"]

    async def search(q: str) -> list[str]:
        response = await client.get("/api/counterparties", params={"q": q})
        return [c["name"] for c in response.json()["items"]]

    assert await search("ромаш") == ["Ромашка"]
    assert await search("770708") == ["Ромашка"]
    assert await search("акме") == ["Acme"]
    assert await search("%") == []


async def test_update(client: AsyncClient, session: AsyncSession) -> None:
    created = await create(client, name="Ромашка")
    other = await create(client, name="Acme", tax_id="7707083893")

    conflict = await client.put(
        f"/api/counterparties/{created['id']}", json={"name": "Ромашка", "tax_id": "7707083893"}
    )
    assert conflict.status_code == 409
    same_tax_id = await client.put(
        f"/api/counterparties/{other['id']}", json={"name": "Acme Inc", "tax_id": "7707083893"}
    )
    assert same_tax_id.status_code == 200

    response = await client.put(
        f"/api/counterparties/{created['id']}",
        json={"name": "Ромашка", "tax_id": "500100732259", "aliases": ["Chamomile"]},
    )

    assert response.status_code == 200
    assert response.json()["aliases"] == ["Chamomile"]
    found = await public.match(session, None, "Chamomile Ltd", None)
    assert found is not None
    assert str(found.counterparty_id) == created["id"]


async def test_delete(client: AsyncClient) -> None:
    created = await create(client, name="Ромашка")

    assert (await client.delete(f"/api/counterparties/{created['id']}")).status_code == 204
    assert (await client.get(f"/api/counterparties/{created['id']}")).status_code == 404
    assert (await client.delete(f"/api/counterparties/{created['id']}")).status_code == 404


async def test_public_match(client: AsyncClient, session: AsyncSession) -> None:
    romashka = await create(client, name="Ромашка", tax_id="7707083893")
    await create(client, name="Acme")

    by_tax = await public.match(session, None, "Неизвестно", "7707083893")
    by_name = await public.match(session, None, "ACME LLC", "1234567890")

    assert by_tax is not None
    assert (str(by_tax.counterparty_id), by_tax.method) == (romashka["id"], "tax_id")
    assert by_name is not None
    assert (by_name.name, by_name.method, by_name.tax_id_conflict) == ("Acme", "name", False)
    assert await public.match(session, None, "Василёк", None) is None


# Raw SQL: counterparties may not import the documents or review models.
async def approve(
    session: AsyncSession,
    counterparty_id: str | None,
    invoice: dict[str, Any],
    approved_at: str,
    filename: str = "invoice.pdf",
    *,
    owner_id: UUID | None = None,
) -> UUID:
    document_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, owner_id, file_key, file_hash, filename, mime_type, size_bytes, source, status)"
            " VALUES (:id, :owner_id, :key, :hash, :filename, 'application/pdf', 1, 'upload',"
            " 'approved')"
        ),
        {
            "id": document_id,
            "owner_id": owner_id,
            "key": f"k/{document_id}",
            "hash": document_id.hex,
            "filename": filename,
        },
    )
    await session.execute(
        text(
            "INSERT INTO review.approved_documents"
            " (document_id, extraction_id, data, counterparty_id, approved_by, approved_at)"
            " VALUES (:id, :extraction_id, CAST(:data AS jsonb), :counterparty_id, 'system',"
            " :approved_at)"
        ),
        {
            "id": document_id,
            "extraction_id": uuid7(),
            "data": json.dumps(invoice),
            "counterparty_id": counterparty_id,
            "approved_at": datetime.fromisoformat(approved_at),
        },
    )
    return document_id


async def test_documents_history(client: AsyncClient, session: AsyncSession) -> None:
    acme = await create(client, name="Acme")
    other = await create(client, name="Other")
    older = await approve(
        session,
        acme["id"],
        {"number": "A-1", "issue_date": "2026-01-10", "currency": "EUR", "gross_total": "120.50"},
        "2026-01-11T10:00:00Z",
        filename="a1.pdf",
    )
    newer = await approve(session, acme["id"], {"number": "A-2"}, "2026-02-01T10:00:00Z", "a2.pdf")
    await approve(session, other["id"], {"number": "O-1"}, "2026-02-02T10:00:00Z")
    # Staff linked a demo user's invoice to the organization's entry: it stays out of its history.
    await approve(session, acme["id"], {"number": "D-1"}, "2026-02-03T10:00:00Z", owner_id=uuid7())

    response = await client.get(f"/api/counterparties/{acme['id']}/documents")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [i["document_id"] for i in body["items"]] == [str(newer), str(older)]
    assert body["items"][0]["filename"] == "a2.pdf"
    assert body["items"][1] | {"approved_at": None} == {
        "document_id": str(older),
        "filename": "a1.pdf",
        "invoice_number": "A-1",
        "issue_date": "2026-01-10",
        "gross_total": "120.50",
        "currency": "EUR",
        "approved_by": "system",
        "approved_at": None,
    }
    paged = await client.get(
        f"/api/counterparties/{acme['id']}/documents", params={"limit": 1, "offset": 1}
    )
    assert [i["document_id"] for i in paged.json()["items"]] == [str(older)]


async def test_documents_history_unknown_counterparty(client: AsyncClient) -> None:
    response = await client.get(f"/api/counterparties/{uuid7()}/documents")
    assert response.status_code == 404


async def test_demo_user_has_a_registry_of_their_own(
    client: AsyncClient, session: AsyncSession, viewer: list[CurrentUser]
) -> None:
    org = await create(client, name="Ромашка", tax_id="7707083893")
    viewer[0] = DEMO
    own = await create(client, name="Ромашка", tax_id="7707083893")

    listed = (await client.get("/api/counterparties")).json()
    assert [item["id"] for item in listed["items"]] == [own["id"]]
    assert (await client.get(f"/api/counterparties/{org['id']}")).status_code == 404
    assert (await client.delete(f"/api/counterparties/{org['id']}")).status_code == 404
    conflict = await client.post("/api/counterparties", json={"name": "X", "tax_id": "7707083893"})
    assert conflict.status_code == 409

    viewer[0] = STAFF
    staff_listed = (await client.get("/api/counterparties")).json()
    assert [item["id"] for item in staff_listed["items"]] == [org["id"]]
    assert (await client.get(f"/api/counterparties/{own['id']}")).status_code == 200

    demo_match = await public.match(session, DEMO.id, "Ромашка", None)
    org_match = await public.match(session, None, "Ромашка", None)
    assert demo_match is not None
    assert org_match is not None
    assert (str(demo_match.counterparty_id), str(org_match.counterparty_id)) == (
        own["id"],
        org["id"],
    )
