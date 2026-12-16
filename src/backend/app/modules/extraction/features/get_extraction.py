from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.modules.documents import public as documents
from app.modules.extraction.models import Extraction
from app.modules.extraction.schemas import Contract, DocType, Invoice
from app.modules.identity.public import CurrentUserDep, sees_all_data
from app.shared.db import SessionDep

router = APIRouter(tags=["extraction"])


class ExtractionOut(BaseModel):
    id: UUID
    document_id: UUID
    attempt: int
    doc_type: DocType | None
    invoice: Invoice | None
    contract: Contract | None
    input_mode: str | None
    model: str | None
    prompt_version: str
    tokens_in: int | None
    tokens_cached: int | None
    tokens_out: int | None
    cost: Decimal | None
    latency_ms: int | None
    error: str | None
    created_at: datetime


@router.get(
    "/documents/{document_id:uuid}/extraction",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Document has no extraction"}},
)
async def get_document_extraction(
    document_id: UUID, session: SessionDep, user: CurrentUserDep
) -> ExtractionOut:
    if await documents.get_visible_document(session, user, document_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document has no extraction")
    extraction = await session.scalar(
        select(Extraction)
        .where(Extraction.document_id == document_id)
        .order_by(Extraction.attempt.desc())
        .limit(1)
    )
    if extraction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document has no extraction")
    doc_type = DocType(extraction.doc_type) if extraction.doc_type else None
    data = extraction.data
    is_contract = doc_type is DocType.CONTRACT
    return ExtractionOut(
        id=extraction.id,
        document_id=extraction.document_id,
        attempt=extraction.attempt,
        doc_type=doc_type,
        invoice=Invoice.model_validate(data) if data is not None and not is_contract else None,
        contract=Contract.model_validate(data) if data is not None and is_contract else None,
        input_mode=extraction.input_mode,
        model=extraction.model,
        prompt_version=extraction.prompt_version,
        tokens_in=extraction.tokens_in,
        tokens_cached=extraction.tokens_cached,
        tokens_out=extraction.tokens_out,
        cost=extraction.cost if sees_all_data(user) else None,
        latency_ms=extraction.latency_ms,
        error=extraction.error,
        created_at=extraction.created_at,
    )
