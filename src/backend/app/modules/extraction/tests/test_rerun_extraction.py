from collections.abc import AsyncIterator
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.extraction.events import ExtractionStarted
from app.modules.extraction.models import Extraction
from app.modules.extraction.router import router
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.config import Settings
from app.shared.db import get_session
from app.shared.outbox import OutboxMessage

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.REVIEWER)
DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


@pytest.fixture
def viewer(request: pytest.FixtureRequest) -> CurrentUser:
    user: CurrentUser = getattr(request, "param", STAFF)
    return user


@pytest.fixture
async def client(session: AsyncSession, viewer: CurrentUser) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = Settings(app_env="test", extraction_max_attempts=2)

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: viewer
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# Raw SQL: extraction may not import the documents module's models or test factories.
async def add_document(session: AsyncSession, status: str) -> UUID:
    document_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, file_key, file_hash, filename, mime_type, size_bytes, source, status)"
            " VALUES (:id, :key, :hash, 'invoice.pdf', 'application/pdf', 1, 'upload', :status)"
        ),
        {
            "id": document_id,
            "key": f"documents/{document_id}",
            "hash": document_id.hex,
            "status": status,
        },
    )
    return document_id


async def document_status(session: AsyncSession, document_id: UUID) -> str | None:
    status: str | None = await session.scalar(
        text("SELECT status FROM documents.documents WHERE id = :id"), {"id": document_id}
    )
    return status


async def started_events(session: AsyncSession) -> list[ExtractionStarted]:
    messages = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == ExtractionStarted.event_type)
    )
    return [ExtractionStarted.model_validate(m.payload) for m in messages]


async def test_rerun_of_failed_document_starts_extraction(
    client: AsyncClient, session: AsyncSession
) -> None:
    document_id = await add_document(session, "failed")

    response = await client.post(f"/api/documents/{document_id}/extraction/rerun")

    assert response.status_code == 202
    assert await document_status(session, document_id) == "extracting"
    [event] = await started_events(session)
    assert event.document_id == document_id
    assert (event.file_key, event.mime_type) == (f"documents/{document_id}", "application/pdf")


@pytest.mark.parametrize("status", ["received", "extracting", "validating", "approved"])
async def test_only_failed_documents_can_be_rerun(
    client: AsyncClient, session: AsyncSession, status: str
) -> None:
    document_id = await add_document(session, status)

    response = await client.post(f"/api/documents/{document_id}/extraction/rerun")

    assert response.status_code == 409
    assert await started_events(session) == []


async def test_rerun_of_unknown_document_is_not_found(client: AsyncClient) -> None:
    response = await client.post(f"/api/documents/{uuid7()}/extraction/rerun")

    assert response.status_code == 404


async def test_repeated_rerun_is_rejected(client: AsyncClient, session: AsyncSession) -> None:
    document_id = await add_document(session, "failed")

    first = await client.post(f"/api/documents/{document_id}/extraction/rerun")
    second = await client.post(f"/api/documents/{document_id}/extraction/rerun")

    assert (first.status_code, second.status_code) == (202, 409)
    assert len(await started_events(session)) == 1


@pytest.mark.parametrize("viewer", [DEMO], indirect=True)
async def test_demo_user_cannot_touch_another_owner_document(
    client: AsyncClient, session: AsyncSession
) -> None:
    document_id = await add_document(session, "failed")

    rerun = await client.post(f"/api/documents/{document_id}/extraction/rerun")
    extraction = await client.get(f"/api/documents/{document_id}/extraction")

    assert (rerun.status_code, extraction.status_code) == (404, 404)


async def test_rerun_is_refused_once_attempts_are_used_up(
    client: AsyncClient, session: AsyncSession
) -> None:
    document_id = await add_document(session, "failed")
    session.add(Extraction(document_id=document_id, attempt=1, prompt_version="v", error="bad"))
    await session.flush()

    allowed = await client.post(f"/api/documents/{document_id}/extraction/rerun")
    await session.execute(
        text("UPDATE documents.documents SET status = 'failed' WHERE id = :id"),
        {"id": document_id},
    )
    session.add(Extraction(document_id=document_id, attempt=2, prompt_version="v", error="bad"))
    await session.flush()
    refused = await client.post(f"/api/documents/{document_id}/extraction/rerun")

    assert (allowed.status_code, refused.status_code) == (202, 409)
    assert refused.json() == {"detail": "rerun_limit_reached"}
    assert await document_status(session, document_id) == "failed"
    assert len(await started_events(session)) == 1
