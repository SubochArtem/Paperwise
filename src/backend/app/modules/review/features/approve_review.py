from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func

from app.modules.documents import public as documents
from app.modules.extraction import public as extraction
from app.modules.extraction.public import Contract, DocType, Invoice
from app.modules.review.dependencies import CounterpartyAccessDep, ReviewerDep
from app.modules.review.domain import Correction, ReviewStatus, clean_strings, diff_fields
from app.modules.review.events import DocumentApproved
from app.modules.review.models import ApprovedDocument, FieldCorrection
from app.modules.review.queries import get_visible_task, review_detail
from app.modules.review.schemas import ReviewDetail
from app.shared.db import SessionDep
from app.shared.outbox import publish

router = APIRouter(tags=["review"])
logger = structlog.get_logger(__name__)

COUNTERPARTY_FIELD = "counterparty_id"


class ApproveRequest(BaseModel):
    # Exactly one, matching the document: `contract` for contracts, `invoice` otherwise.
    invoice: Invoice | None = None
    contract: Contract | None = None
    # Omitted: keep the entry matched during validation; null: no registry entry.
    counterparty_id: UUID | None = None


@router.post(
    "/reviews/{review_id:uuid}/approve",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Review not found"},
        status.HTTP_409_CONFLICT: {"description": "Review is already completed"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Body does not match the document type or the counterparty is unknown"
        },
    },
)
async def approve_review(
    review_id: UUID,
    body: ApproveRequest,
    session: SessionDep,
    reviewer: ReviewerDep,
    counterparty_access: CounterpartyAccessDep,
) -> ReviewDetail:
    task = await get_visible_task(session, reviewer, review_id, lock=True)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    if task.status != ReviewStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Review is already completed")
    # The document may have been deleted after the task was loaded.
    if await documents.lock_document(session, task.document_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")

    result = await extraction.get_extraction(session, task.extraction_id)
    doc_type = result.doc_type if result and result.doc_type else DocType.OTHER
    extracted: Invoice | Contract
    approved: Invoice | Contract
    if doc_type is DocType.CONTRACT:
        if body.contract is None or body.invoice is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A contract is approved with `contract`"
            )
        extracted = result.contract if result and result.contract else Contract()
        approved = Contract.model_validate(clean_strings(body.contract.model_dump(mode="json")))
    else:
        if body.invoice is None or body.contract is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "This document is approved with `invoice`"
            )
        extracted = result.invoice if result and result.invoice else Invoice()
        approved = Invoice.model_validate(clean_strings(body.invoice.model_dump(mode="json")))
    corrections = diff_fields(extracted.model_dump(), approved.model_dump())
    counterparty_id = (
        body.counterparty_id
        if COUNTERPARTY_FIELD in body.model_fields_set
        else task.counterparty_id
    )
    if counterparty_id != task.counterparty_id:
        if counterparty_id is not None and not await counterparty_access(
            session, reviewer, counterparty_id
        ):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Counterparty not found")
        corrections.append(
            Correction(
                COUNTERPARTY_FIELD,
                str(task.counterparty_id) if task.counterparty_id else None,
                str(counterparty_id) if counterparty_id else None,
            )
        )

    task.status = ReviewStatus.APPROVED
    task.completed_by = str(reviewer.id)
    task.completed_at = func.now()
    task.counterparty_id = counterparty_id
    session.add_all(
        [
            FieldCorrection(
                task_id=task.id,
                field_path=c.field_path,
                old_value=c.old_value,
                new_value=c.new_value,
            )
            for c in corrections
        ]
    )
    session.add(
        ApprovedDocument(
            document_id=task.document_id,
            extraction_id=task.extraction_id,
            doc_type=doc_type.value,
            data=approved.model_dump(mode="json"),
            counterparty_id=counterparty_id,
            approved_by=str(reviewer.id),
        )
    )
    publish(
        session,
        DocumentApproved(
            document_id=task.document_id,
            extraction_id=task.extraction_id,
            approved_by=str(reviewer.id),
            doc_type=doc_type.value,
            counterparty_id=counterparty_id,
        ),
    )
    await session.flush()
    await session.refresh(task)
    logger.info(
        "review_approved",
        review_task_id=str(task.id),
        document_id=str(task.document_id),
        corrections=len(corrections),
    )
    detail = await review_detail(session, task)
    await session.commit()
    return detail
