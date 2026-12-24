import json
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.review.domain import SYSTEM_APPROVER, ReviewStatus
from app.modules.review.events import DocumentApproved, ReviewRequired
from app.modules.review.features.route_document import route_document
from app.modules.review.models import ApprovedDocument, ReviewTask
from app.modules.review.public import get_approved_document
from app.modules.validation.events import ValidationCompleted
from app.shared.events import Event
from app.shared.outbox import OutboxMessage

INVOICE: dict[str, Any] = {"number": "INV-42", "gross_total": "240.00", "currency": "RUB"}


# Raw SQL: review may not import the extraction module's models.
async def validated(
    session: AsyncSession, decision: str, *, data: dict[str, Any] | None = INVOICE
) -> ValidationCompleted:
    document_id, extraction_id = uuid7(), uuid7()
    await session.execute(
        text(
            "INSERT INTO extraction.extractions"
            " (id, document_id, attempt, page_count, doc_type, data, prompt_version)"
            " VALUES (:id, :document_id, 1, 1, 'invoice', CAST(:data AS jsonb), 'test')"
        ),
        {
            "id": extraction_id,
            "document_id": document_id,
            "data": json.dumps(data) if data is not None else None,
        },
    )
    return ValidationCompleted(
        document_id=document_id,
        extraction_id=extraction_id,
        validation_run_id=uuid7(),
        decision=decision,
        counterparty_id=uuid7(),
    )


async def published[E: Event](session: AsyncSession, event_class: type[E]) -> list[E]:
    messages = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == event_class.event_type)
    )
    return [event_class.model_validate(m.payload) for m in messages]


async def tasks(session: AsyncSession, document_id: UUID) -> list[ReviewTask]:
    return list(
        await session.scalars(select(ReviewTask).where(ReviewTask.document_id == document_id))
    )


async def test_auto_decision_approves_as_system(session: AsyncSession) -> None:
    event = await validated(session, "auto")

    await route_document(session, event)

    approved = await session.get(ApprovedDocument, event.document_id)
    assert approved is not None
    assert approved.extraction_id == event.extraction_id
    assert approved.approved_by == SYSTEM_APPROVER
    assert approved.counterparty_id == event.counterparty_id
    assert approved.data["number"] == "INV-42"
    assert approved.data["gross_total"] == "240.00"
    [message] = await published(session, DocumentApproved)
    assert (message.document_id, message.extraction_id) == (event.document_id, event.extraction_id)
    assert message.approved_by == SYSTEM_APPROVER
    assert message.counterparty_id == event.counterparty_id
    assert await tasks(session, event.document_id) == []


async def test_review_decision_creates_task(session: AsyncSession) -> None:
    event = await validated(session, "review")

    await route_document(session, event)

    [task] = await tasks(session, event.document_id)
    assert task.status == ReviewStatus.PENDING
    assert (task.extraction_id, task.validation_run_id) == (
        event.extraction_id,
        event.validation_run_id,
    )
    assert task.counterparty_id == event.counterparty_id
    [message] = await published(session, ReviewRequired)
    assert (message.document_id, message.review_task_id) == (event.document_id, task.id)
    assert await session.get(ApprovedDocument, event.document_id) is None


@pytest.mark.parametrize("first", ["auto", "review"])
@pytest.mark.parametrize("second", ["auto", "review"])
async def test_document_is_routed_once(session: AsyncSession, first: str, second: str) -> None:
    event = await validated(session, first)
    await route_document(session, event)

    await route_document(
        session,
        event.model_copy(update={"decision": second, "validation_run_id": uuid7()}),
    )

    assert len(await tasks(session, event.document_id)) == (first == "review")
    assert len(await published(session, ReviewRequired)) == (first == "review")
    assert len(await published(session, DocumentApproved)) == (first == "auto")


async def test_auto_without_invoice_fails(session: AsyncSession) -> None:
    event = await validated(session, "auto", data=None)

    with pytest.raises(LookupError):
        await route_document(session, event)


async def test_get_approved_document(session: AsyncSession) -> None:
    event = await validated(session, "auto")
    assert await get_approved_document(session, event.document_id) is None

    await route_document(session, event)

    approved = await get_approved_document(session, event.document_id)
    assert approved is not None
    assert approved.invoice.number == "INV-42"
    assert (approved.counterparty_id, approved.approved_by) == (
        event.counterparty_id,
        SYSTEM_APPROVER,
    )
