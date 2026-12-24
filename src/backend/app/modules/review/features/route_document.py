from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts.events import ContractAnalyzed
from app.modules.extraction import public as extraction
from app.modules.review.domain import SYSTEM_APPROVER, ReviewStatus
from app.modules.review.events import DocumentApproved, ReviewRequired
from app.modules.review.models import ApprovedDocument, ReviewTask
from app.modules.validation.events import ValidationCompleted
from app.shared.outbox import publish

logger = structlog.get_logger(__name__)


async def route_document(session: AsyncSession, event: ValidationCompleted) -> None:
    await _route(
        session,
        event.document_id,
        event.extraction_id,
        event.decision,
        validation_run_id=event.validation_run_id,
        counterparty_id=event.counterparty_id,
    )


async def route_contract(session: AsyncSession, event: ContractAnalyzed) -> None:
    await _route(
        session,
        event.document_id,
        event.extraction_id,
        event.decision,
        contract_analysis_id=event.analysis_id,
    )


async def _route(
    session: AsyncSession,
    document_id: UUID,
    extraction_id: UUID,
    decision: str,
    *,
    validation_run_id: UUID | None = None,
    contract_analysis_id: UUID | None = None,
    counterparty_id: UUID | None = None,
) -> None:
    log = logger.bind(document_id=str(document_id), decision=decision)
    if await _already_routed(session, document_id):
        log.info("routing_skipped_already_routed")
        return

    if decision == "review":
        task = ReviewTask(
            document_id=document_id,
            extraction_id=extraction_id,
            validation_run_id=validation_run_id,
            contract_analysis_id=contract_analysis_id,
            counterparty_id=counterparty_id,
            status=ReviewStatus.PENDING,
        )
        session.add(task)
        await session.flush()
        log.info("review_required", review_task_id=str(task.id))
        publish(session, ReviewRequired(document_id=document_id, review_task_id=task.id))
        return

    result = await extraction.get_extraction(session, extraction_id)
    data: BaseModel | None = (result.contract or result.invoice) if result is not None else None
    if result is None or result.doc_type is None or data is None:
        raise LookupError(f"Extraction {extraction_id} has no data to approve")
    session.add(
        ApprovedDocument(
            document_id=document_id,
            extraction_id=extraction_id,
            doc_type=result.doc_type.value,
            data=data.model_dump(mode="json"),
            counterparty_id=counterparty_id,
            approved_by=SYSTEM_APPROVER,
        )
    )
    await session.flush()
    log.info("document_auto_approved")
    publish(
        session,
        DocumentApproved(
            document_id=document_id,
            extraction_id=extraction_id,
            approved_by=SYSTEM_APPROVER,
            doc_type=result.doc_type.value,
            counterparty_id=counterparty_id,
        ),
    )


async def _already_routed(session: AsyncSession, document_id: UUID) -> bool:
    # Validation runs again only after a rerun, which is possible only before review;
    # a second routing event for the same document is therefore a duplicate.
    approved = exists().where(ApprovedDocument.document_id == document_id)
    pending = exists().where(
        ReviewTask.document_id == document_id, ReviewTask.status == ReviewStatus.PENDING
    )
    return bool(await session.scalar(select(approved | pending)))
