from uuid import uuid7

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain, public
from app.modules.documents.domain import DocumentStatus
from app.modules.documents.features.change_status import change_status
from app.modules.documents.models import Document, StatusHistory
from app.modules.documents.tests.factories import add_document


async def history(
    session: AsyncSession, document: Document
) -> list[tuple[str | None, str, str | None]]:
    rows = await session.scalars(
        select(StatusHistory)
        .where(StatusHistory.document_id == document.id)
        .order_by(StatusHistory.id)
    )
    return [(row.from_status, row.to_status, row.reason) for row in rows]


async def test_changes_status_and_records_history(session: AsyncSession) -> None:
    document = await add_document(session)

    assert await change_status(session, document.id, DocumentStatus.EXTRACTING)
    assert await change_status(session, document.id, DocumentStatus.FAILED, reason="LLM timeout")

    await session.refresh(document)
    assert document.status == DocumentStatus.FAILED
    assert await history(session, document) == [
        ("received", "extracting", None),
        ("extracting", "failed", "LLM timeout"),
    ]


async def test_ignores_stale_event(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.NEEDS_REVIEW)

    assert not await change_status(session, document.id, DocumentStatus.VALIDATING)

    await session.refresh(document)
    assert document.status == DocumentStatus.NEEDS_REVIEW
    assert await history(session, document) == []


async def test_ignores_repeated_status(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.APPROVED)

    assert not await change_status(session, document.id, DocumentStatus.APPROVED)
    assert await history(session, document) == []


async def test_truncates_long_reason(session: AsyncSession) -> None:
    document = await add_document(session)

    await change_status(session, document.id, DocumentStatus.FAILED, reason="x" * 5000)

    [(_, _, reason)] = await history(session, document)
    assert reason is not None
    assert len(reason) == domain.MAX_STATUS_REASON_LENGTH


async def test_deleted_document_is_skipped(session: AsyncSession) -> None:
    assert not await change_status(session, uuid7(), DocumentStatus.EXPORTED)


async def test_start_rerun_moves_failed_document_to_extracting(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.FAILED)

    assert await public.start_rerun(session, document.id)

    await session.refresh(document)
    assert document.status == DocumentStatus.EXTRACTING
    assert await history(session, document) == [("failed", "extracting", "Rerun")]


@pytest.mark.parametrize("status", [DocumentStatus.EXTRACTING, DocumentStatus.VALIDATING])
async def test_start_rerun_ignores_documents_that_are_not_failed(
    session: AsyncSession, status: DocumentStatus
) -> None:
    document = await add_document(session, status=status)

    assert not await public.start_rerun(session, document.id)

    await session.refresh(document)
    assert document.status == status


async def test_start_rerun_of_unknown_document_is_rejected(session: AsyncSession) -> None:
    assert not await public.start_rerun(session, uuid7())
