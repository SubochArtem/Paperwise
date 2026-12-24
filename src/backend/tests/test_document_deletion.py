from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.modules.analytics.models import DocumentMetric
from app.modules.contracts.models import (
    ContractAnalysis,
    ContractIssue,
    ContractReminder,
    RegisteredContract,
)
from app.modules.documents.events import DocumentDeleted
from app.modules.documents.tests.fakes import InMemoryFileStorage
from app.modules.export.models import ExportJob, ExportTarget
from app.modules.export.tests.fakes import FakeWebhookClient
from app.modules.extraction.models import Extraction
from app.modules.extraction.tests.fakes import FakeLLMProvider
from app.modules.review.models import ApprovedDocument, FieldCorrection, ReviewTask
from app.modules.validation.models import ValidationIssue, ValidationRun
from app.shared.config import Settings
from app.worker import build_registry

NOW = datetime(2026, 12, 24, tzinfo=UTC)


async def add_rows(session: AsyncSession, document_id: UUID, target_id: UUID) -> None:
    extraction = Extraction(document_id=document_id, attempt=1, prompt_version="v1")
    session.add(extraction)
    await session.flush()
    run = ValidationRun(document_id=document_id, extraction_id=extraction.id, decision="review")
    analysis = ContractAnalysis(
        document_id=document_id, extraction_id=extraction.id, decision="review"
    )
    task = ReviewTask(document_id=document_id, extraction_id=extraction.id, status="approved")
    session.add_all([run, analysis, task])
    await session.flush()
    issue: dict[str, Any] = {"rule_code": "x", "severity": "error", "message": "m", "params": {}}
    session.add_all(
        [
            ValidationIssue(run_id=run.id, **issue),
            ContractIssue(analysis_id=analysis.id, **issue),
            FieldCorrection(task_id=task.id, field_path="number"),
            ApprovedDocument(
                document_id=document_id, extraction_id=extraction.id, data={}, approved_by="u"
            ),
            RegisteredContract(document_id=document_id, approved_at=NOW),
            ContractReminder(document_id=document_id, days_before=7),
            ExportJob(document_id=document_id, target_id=target_id, status="succeeded"),
            DocumentMetric(
                document_id=document_id,
                outcome="approved",
                auto_approved=False,
                received_at=NOW,
                finished_at=NOW,
                processing_ms=1,
                corrections_count=0,
            ),
        ]
    )
    await session.flush()


TABLES: list[InstrumentedAttribute[Any]] = [
    Extraction.document_id,
    ValidationRun.document_id,
    ContractAnalysis.document_id,
    ReviewTask.document_id,
    ApprovedDocument.document_id,
    RegisteredContract.document_id,
    ContractReminder.document_id,
    ExportJob.document_id,
    DocumentMetric.document_id,
]


async def counts(session: AsyncSession, document_id: UUID) -> list[int]:
    result = []
    for column in TABLES:
        query = select(func.count()).select_from(column.class_).where(column == document_id)
        result.append(await session.scalar(query) or 0)
    return result


async def test_every_module_purges_the_deleted_document(session: AsyncSession) -> None:
    target = ExportTarget(name="Hook", kind="webhook", config={})
    session.add(target)
    await session.flush()
    deleted, kept = uuid7(), uuid7()
    await add_rows(session, deleted, target.id)
    await add_rows(session, kept, target.id)
    registry = build_registry(
        FakeLLMProvider(), InMemoryFileStorage(), FakeWebhookClient(), Settings(app_env="test")
    )

    event = DocumentDeleted(document_id=deleted, file_key="documents/ab/abc")
    for consumer in registry.consumers_for(DocumentDeleted.event_type):
        await consumer.handler(session, event)

    assert await counts(session, deleted) == [0] * len(TABLES)
    assert await counts(session, kept) == [1] * len(TABLES)
    for child in (ValidationIssue, ContractIssue, FieldCorrection):
        assert await session.scalar(select(func.count()).select_from(child)) == 1
