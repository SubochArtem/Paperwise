from uuid import uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain import DocumentStatus
from app.modules.documents.features.track_review import (
    on_document_approved,
    on_document_rejected,
    on_review_required,
)
from app.modules.documents.models import StatusHistory
from app.modules.documents.tests.factories import add_document
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired


async def test_review_required_moves_document_to_needs_review(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.VALIDATING)

    await on_review_required(
        session, ReviewRequired(document_id=document.id, review_task_id=uuid7())
    )

    await session.refresh(document)
    assert document.status == DocumentStatus.NEEDS_REVIEW


async def test_approval_moves_document_to_approved(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.VALIDATING)

    await on_document_approved(
        session,
        DocumentApproved(document_id=document.id, extraction_id=uuid7(), approved_by="system"),
    )

    await session.refresh(document)
    assert document.status == DocumentStatus.APPROVED
    reason = await session.scalar(
        select(StatusHistory.reason).where(StatusHistory.document_id == document.id)
    )
    assert reason == "Approved by system"


async def test_approval_records_the_reviewers_counterparty(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.NEEDS_REVIEW)
    document.counterparty_id = uuid7()
    await session.flush()
    chosen = uuid7()

    await on_document_approved(
        session,
        DocumentApproved(
            document_id=document.id,
            extraction_id=uuid7(),
            approved_by="someone",
            counterparty_id=chosen,
        ),
    )

    await session.refresh(document)
    assert document.counterparty_id == chosen


async def test_stale_review_required_after_approval_is_ignored(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.APPROVED)

    await on_review_required(
        session, ReviewRequired(document_id=document.id, review_task_id=uuid7())
    )

    await session.refresh(document)
    assert document.status == DocumentStatus.APPROVED


async def test_rejection_moves_document_to_rejected(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.NEEDS_REVIEW)

    await on_document_rejected(
        session,
        DocumentRejected(
            document_id=document.id,
            review_task_id=uuid7(),
            rejected_by="anonymous",
            reason="Not our invoice",
        ),
    )

    await session.refresh(document)
    assert document.status == DocumentStatus.REJECTED
    reason = await session.scalar(
        select(StatusHistory.reason).where(StatusHistory.document_id == document.id)
    )
    assert reason == "Rejected by anonymous: Not our invoice"
