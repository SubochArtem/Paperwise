from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.features.record_metrics import on_document_approved, on_document_rejected
from app.modules.analytics.models import DocumentMetric
from app.modules.review.events import DocumentApproved, DocumentRejected
from app.modules.review.public import SYSTEM_APPROVER

RECEIVED_AT = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


# Raw SQL: analytics may not import other modules' models.
async def add_document(session: AsyncSession) -> UUID:
    document_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, file_key, file_hash, filename, mime_type, size_bytes, source, status,"
            " created_at)"
            " VALUES (:id, 'k', :hash, 'a.pdf', 'application/pdf', 1, 'upload', 'received', :at)"
        ),
        {"id": document_id, "hash": document_id.hex.ljust(64, "0"), "at": RECEIVED_AT},
    )
    return document_id


async def add_extraction(
    session: AsyncSession, document_id: UUID, attempt: int, cost: str | None
) -> UUID:
    extraction_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO extraction.extractions"
            " (id, document_id, attempt, prompt_version, cost, latency_ms)"
            " VALUES (:id, :document_id, :attempt, 'test', :cost, 1000)"
        ),
        {"id": extraction_id, "document_id": document_id, "attempt": attempt, "cost": cost},
    )
    return extraction_id


async def add_review(session: AsyncSession, document_id: UUID, corrections: int) -> None:
    task_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO review.review_tasks"
            " (id, document_id, extraction_id, validation_run_id, status)"
            " VALUES (:id, :document_id, :extraction_id, :run_id, 'approved')"
        ),
        {"id": task_id, "document_id": document_id, "extraction_id": uuid7(), "run_id": uuid7()},
    )
    for index in range(corrections):
        await session.execute(
            text(
                "INSERT INTO review.field_corrections (task_id, field_path, new_value)"
                " VALUES (:task_id, :path, 'x')"
            ),
            {"task_id": task_id, "path": f"field{index}"},
        )


def approved(document_id: UUID, approved_by: str, after: timedelta) -> DocumentApproved:
    return DocumentApproved(
        document_id=document_id,
        extraction_id=uuid7(),
        approved_by=approved_by,
        occurred_at=RECEIVED_AT + after,
    )


async def test_auto_approval_is_recorded_with_cost_and_duration(session: AsyncSession) -> None:
    document_id = await add_document(session)
    await add_extraction(session, document_id, 1, "0.000300")
    await add_extraction(session, document_id, 2, "0.000200")

    await on_document_approved(
        session, approved(document_id, SYSTEM_APPROVER, timedelta(seconds=7))
    )

    metric = await session.get(DocumentMetric, document_id)
    assert metric is not None
    assert (metric.outcome, metric.auto_approved, metric.corrections_count) == ("approved", True, 0)
    assert metric.cost == Decimal("0.0005")
    assert metric.processing_ms == 7000
    assert metric.received_at == RECEIVED_AT


async def test_manual_approval_counts_corrections(session: AsyncSession) -> None:
    document_id = await add_document(session)
    await add_extraction(session, document_id, 1, None)
    await add_review(session, document_id, corrections=3)

    await on_document_approved(session, approved(document_id, str(uuid7()), timedelta(hours=2)))

    metric = await session.get(DocumentMetric, document_id)
    assert metric is not None
    assert (metric.auto_approved, metric.corrections_count, metric.cost) == (False, 3, None)


async def test_rejection_is_recorded(session: AsyncSession) -> None:
    document_id = await add_document(session)
    event = DocumentRejected(
        document_id=document_id,
        review_task_id=uuid7(),
        rejected_by="u",
        reason="spam",
        occurred_at=RECEIVED_AT + timedelta(minutes=1),
    )

    await on_document_rejected(session, event)

    metric = await session.get(DocumentMetric, document_id)
    assert metric is not None
    assert (metric.outcome, metric.auto_approved) == ("rejected", False)


async def test_redelivery_updates_the_same_row(session: AsyncSession) -> None:
    document_id = await add_document(session)
    event = approved(document_id, SYSTEM_APPROVER, timedelta(seconds=1))

    await on_document_approved(session, event)
    await on_document_approved(session, event)

    assert await session.get(DocumentMetric, document_id) is not None


async def test_deleted_document_is_skipped(session: AsyncSession) -> None:
    document_id = uuid7()

    await on_document_approved(session, approved(document_id, SYSTEM_APPROVER, timedelta()))

    assert await session.get(DocumentMetric, document_id) is None
