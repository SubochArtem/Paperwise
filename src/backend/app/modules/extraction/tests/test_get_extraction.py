from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.models import Extraction
from app.modules.extraction.router import router
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.db import get_session
from app.shared.testing import insert_document

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.REVIEWER)


@pytest.fixture
def app(session: AsyncSession) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: STAFF
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_returns_latest_attempt(client: AsyncClient, session: AsyncSession) -> None:
    document_id = await insert_document(session)
    session.add_all(
        [
            Extraction(
                document_id=document_id, attempt=1, prompt_version="v1", error="Model timed out"
            ),
            Extraction(
                document_id=document_id,
                attempt=2,
                prompt_version="v1",
                doc_type="invoice",
                data={"number": "INV-7", "gross_total": "120.50", "lines": [{"quantity": "2"}]},
                model="deepseek-flash",
                tokens_in=900,
                cost=Decimal("0.000420"),
            ),
        ]
    )
    await session.flush()

    response = await client.get(f"/api/documents/{document_id}/extraction")

    assert response.status_code == 200
    body = response.json()
    assert (body["attempt"], body["doc_type"], body["error"]) == (2, "invoice", None)
    assert body["invoice"]["number"] == "INV-7"
    assert body["invoice"]["gross_total"] == "120.50"
    assert body["invoice"]["lines"][0]["quantity"] == "2"
    assert (body["tokens_in"], body["cost"]) == (900, "0.000420")


async def test_failed_extraction_has_no_invoice(client: AsyncClient, session: AsyncSession) -> None:
    document_id = await insert_document(session)
    session.add(Extraction(document_id=document_id, attempt=1, prompt_version="v1", error="boom"))
    await session.flush()

    body = (await client.get(f"/api/documents/{document_id}/extraction")).json()

    assert (body["invoice"], body["error"]) == (None, "boom")


async def test_unknown_document_is_not_found(client: AsyncClient) -> None:
    response = await client.get(f"/api/documents/{uuid7()}/extraction")
    assert response.status_code == 404


async def test_demo_users_do_not_see_the_cost(
    app: FastAPI, client: AsyncClient, session: AsyncSession
) -> None:
    demo = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
    app.dependency_overrides[current_user] = lambda: demo
    document_id = await insert_document(session, owner_id=demo.id)
    session.add(
        Extraction(
            document_id=document_id, attempt=1, prompt_version="v1", cost=Decimal("0.000420")
        )
    )
    await session.flush()

    response = await client.get(f"/api/documents/{document_id}/extraction")

    assert response.status_code == 200
    assert response.json()["cost"] is None
