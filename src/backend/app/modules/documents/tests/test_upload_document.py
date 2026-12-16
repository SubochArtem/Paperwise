from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain
from app.modules.documents.domain import DocumentSource
from app.modules.documents.features import upload_document
from app.modules.documents.features.upload_document import receive_document
from app.modules.documents.models import Document, StatusHistory
from app.modules.documents.tests.conftest import ADMIN, MAX_UPLOAD_BYTES
from app.modules.documents.tests.fakes import InMemoryFileStorage
from app.shared.outbox import OutboxMessage

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


async def upload(
    client: AsyncClient, data: bytes, filename: str = "invoice.pdf"
) -> dict[str, object]:
    response = await client.post("/api/documents", files={"file": (filename, data, "text/plain")})
    return {"status_code": response.status_code, **response.json()}


async def test_upload_stores_file_and_publishes_event(
    client: AsyncClient, session: AsyncSession, storage: InMemoryFileStorage
) -> None:
    body = await upload(client, PDF, "../Invoice 42.pdf")

    assert body["status_code"] == 201
    assert body["filename"] == "Invoice 42.pdf"
    assert body["mime_type"] == "application/pdf"
    assert body["size_bytes"] == len(PDF)
    assert body["status"] == "received"
    assert body["source"] == "upload"
    assert body["duplicate"] is False

    document = await session.get(Document, body["id"])
    assert document is not None
    assert document.file_key == domain.file_key(domain.file_hash(PDF))
    assert storage.objects[document.file_key] == (PDF, "application/pdf")

    history = list(await session.scalars(select(StatusHistory)))
    assert [(h.document_id, h.from_status, h.to_status) for h in history] == [
        (document.id, None, "received")
    ]
    events = list(await session.scalars(select(OutboxMessage)))
    assert [e.event_type for e in events] == ["documents.DocumentReceived"]
    assert events[0].payload["document_id"] == str(document.id)
    assert events[0].payload["file_key"] == document.file_key


async def test_upload_with_an_api_key_is_marked_as_api(
    client: AsyncClient, session: AsyncSession
) -> None:
    response = await client.post(
        "/api/documents",
        files={"file": ("invoice.pdf", PDF, "application/pdf")},
        headers={"Authorization": "Bearer pw_key"},
    )

    assert response.status_code == 201
    assert response.json()["source"] == "api"
    document = await session.get(Document, response.json()["id"])
    assert document is not None
    assert document.source_ref == str(ADMIN.id)


async def test_same_file_returns_existing_document(
    client: AsyncClient, session: AsyncSession
) -> None:
    first = await upload(client, PDF, "a.pdf")
    second = await upload(client, PDF, "b.pdf")

    assert second["status_code"] == 200
    assert second["duplicate"] is True
    assert second["id"] == first["id"]
    assert second["filename"] == "a.pdf"
    assert await session.scalar(select(func.count()).select_from(Document)) == 1
    assert await session.scalar(select(func.count()).select_from(OutboxMessage)) == 1


@pytest.mark.parametrize(
    ("data", "status_code"),
    [
        pytest.param(b"", 422, id="empty"),
        pytest.param(b"PK\x03\x04 not a pdf", 415, id="unsupported"),
        pytest.param(b"%PDF-" + b"x" * MAX_UPLOAD_BYTES, 413, id="too-large"),
    ],
)
async def test_rejected_uploads_store_nothing(
    client: AsyncClient,
    session: AsyncSession,
    storage: InMemoryFileStorage,
    data: bytes,
    status_code: int,
) -> None:
    response = await client.post("/api/documents", files={"file": ("x.pdf", data)})

    assert response.status_code == status_code
    assert storage.objects == {}
    assert await session.scalar(select(func.count()).select_from(Document)) == 0


async def test_concurrent_duplicate_returns_the_winner(
    session: AsyncSession, storage: InMemoryFileStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    winner = await receive_document(
        session, storage, PDF, filename="a.pdf", source=DocumentSource.UPLOAD
    )
    find_by_hash = upload_document._find_by_hash
    calls = 0

    # The first lookup misses, as if the other upload committed right after it.
    async def racing_find(s: AsyncSession, owner_id: UUID | None, sha256: str) -> Document | None:
        nonlocal calls
        calls += 1
        return None if calls == 1 else await find_by_hash(s, owner_id, sha256)

    monkeypatch.setattr(upload_document, "_find_by_hash", racing_find)

    loser = await receive_document(
        session, storage, PDF, filename="b.pdf", source=DocumentSource.TELEGRAM
    )

    assert loser.duplicate is True
    assert loser.document.id == winner.document.id
    assert await session.scalar(select(func.count()).select_from(Document)) == 1
