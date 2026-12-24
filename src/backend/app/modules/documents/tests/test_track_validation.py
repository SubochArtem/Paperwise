from typing import Literal
from uuid import UUID, uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain import DocumentStatus
from app.modules.documents.features.track_validation import on_validation_completed
from app.modules.documents.tests.factories import add_document
from app.modules.validation.events import ValidationCompleted


def validated(
    document_id: UUID, counterparty_id: UUID | None, decision: Literal["auto", "review"] = "review"
) -> ValidationCompleted:
    return ValidationCompleted(
        document_id=document_id,
        extraction_id=uuid7(),
        validation_run_id=uuid7(),
        decision=decision,
        counterparty_id=counterparty_id,
    )


async def test_records_the_matched_counterparty(session: AsyncSession) -> None:
    document = await add_document(session, status=DocumentStatus.VALIDATING)
    matched = uuid7()

    await on_validation_completed(session, validated(document.id, matched))

    await session.refresh(document)
    assert document.counterparty_id == matched


@pytest.mark.parametrize("status", [DocumentStatus.APPROVED, DocumentStatus.EXPORTED])
async def test_late_event_keeps_the_approved_counterparty(
    session: AsyncSession, status: DocumentStatus
) -> None:
    document = await add_document(session, status=status)
    approved = uuid7()
    document.counterparty_id = approved
    await session.flush()

    await on_validation_completed(session, validated(document.id, uuid7()))

    await session.refresh(document)
    assert document.counterparty_id == approved
