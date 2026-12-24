from uuid import uuid7

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import public
from app.modules.documents.domain import DocumentSource, DocumentStatus
from app.modules.documents.events import DocumentDeleted
from app.modules.documents.features.delete_document import DeleteFile
from app.modules.documents.features.upload_document import receive_document
from app.modules.documents.models import Document, StatusHistory
from app.modules.documents.tests.factories import PDF, add_document
from app.modules.documents.tests.fakes import InMemoryFileStorage
from app.modules.identity.public import CurrentUser, Role
from app.shared.outbox import OutboxMessage

DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


async def test_deletes_document_with_history_and_publishes_event(
    client: AsyncClient, session: AsyncSession
) -> None:
    document = await add_document(session, status=DocumentStatus.APPROVED)
    session.add(StatusHistory(document_id=document.id, to_status=DocumentStatus.APPROVED))
    await session.flush()

    response = await client.delete(f"/api/documents/{document.id}")

    assert response.status_code == 204
    assert await session.get(Document, document.id, populate_existing=True) is None
    history = select(func.count()).select_from(StatusHistory)
    assert await session.scalar(history.where(StatusHistory.document_id == document.id)) == 0
    [event] = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == DocumentDeleted.event_type)
    )
    assert event.payload["document_id"] == str(document.id)
    assert event.payload["file_key"] == document.file_key


@pytest.mark.parametrize(
    "status", [DocumentStatus.RECEIVED, DocumentStatus.EXTRACTING, DocumentStatus.VALIDATING]
)
async def test_document_in_processing_cannot_be_deleted(
    client: AsyncClient, session: AsyncSession, status: DocumentStatus
) -> None:
    document = await add_document(session, status=status)

    response = await client.delete(f"/api/documents/{document.id}")

    assert response.status_code == 409
    assert await session.get(Document, document.id) is not None


@pytest.mark.parametrize("current", [DEMO])
async def test_demo_user_deletes_only_own_documents(
    client: AsyncClient, session: AsyncSession
) -> None:
    own = await add_document(session, status=DocumentStatus.FAILED, owner_id=DEMO.id)
    others = await add_document(session, status=DocumentStatus.FAILED, owner_id=uuid7())
    organization = await add_document(session, status=DocumentStatus.FAILED)

    assert (await client.delete(f"/api/documents/{others.id}")).status_code == 404
    assert (await client.delete(f"/api/documents/{organization.id}")).status_code == 404
    assert (await client.delete(f"/api/documents/{own.id}")).status_code == 204


async def test_unknown_document_is_not_found(client: AsyncClient) -> None:
    assert (await client.delete(f"/api/documents/{uuid7()}")).status_code == 404


async def test_file_is_removed_when_no_document_uses_it(session: AsyncSession) -> None:
    storage = InMemoryFileStorage()
    result = await receive_document(
        session, storage, PDF, filename="a.pdf", source=DocumentSource.UPLOAD
    )
    key = result.document.file_key
    await session.delete(result.document)
    await session.flush()

    await DeleteFile(storage)(session, DocumentDeleted(document_id=uuid7(), file_key=key))

    assert key not in storage.objects


async def test_file_shared_with_another_owner_is_kept(session: AsyncSession) -> None:
    storage = InMemoryFileStorage()
    ours = await receive_document(
        session, storage, PDF, filename="a.pdf", source=DocumentSource.UPLOAD
    )
    theirs = await receive_document(
        session, storage, PDF, filename="b.pdf", source=DocumentSource.UPLOAD, owner_id=uuid7()
    )
    assert ours.document.file_key == theirs.document.file_key
    await session.delete(ours.document)
    await session.flush()

    await DeleteFile(storage)(
        session, DocumentDeleted(document_id=ours.document.id, file_key=ours.document.file_key)
    )

    assert ours.document.file_key in storage.objects


async def test_lock_document_returns_none_for_a_deleted_document(session: AsyncSession) -> None:
    document = await add_document(session)
    assert await public.lock_document(session, document.id) is not None

    await session.delete(document)
    await session.flush()

    assert await public.lock_document(session, document.id) is None
