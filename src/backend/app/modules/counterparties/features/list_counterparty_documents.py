from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel

from app.modules.counterparties.queries import get_or_404
from app.modules.documents import public as documents
from app.modules.identity.public import CurrentUserDep
from app.modules.review import public as review
from app.shared.db import SessionDep

router = APIRouter(tags=["counterparties"])

MAX_LIMIT = 200


class CounterpartyDocument(BaseModel):
    document_id: UUID
    filename: str | None
    invoice_number: str | None
    issue_date: date | None
    gross_total: Decimal | None
    currency: str | None
    approved_by: str
    approved_at: datetime


class CounterpartyDocumentList(BaseModel):
    items: list[CounterpartyDocument]
    total: int


@router.get(
    "/counterparties/{counterparty_id:uuid}/documents",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Counterparty not found"}},
)
async def list_counterparty_documents(
    counterparty_id: UUID,
    session: SessionDep,
    user: CurrentUserDep,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CounterpartyDocumentList:
    counterparty = await get_or_404(session, user, counterparty_id)
    approved, total = await review.approved_documents_for_counterparty(
        session, counterparty_id, counterparty.owner_id, limit, offset
    )
    files = await documents.get_documents(session, [a.document_id for a in approved])
    items = []
    for a in approved:
        file = files.get(a.document_id)
        items.append(
            CounterpartyDocument(
                document_id=a.document_id,
                filename=file.filename if file else None,
                invoice_number=a.invoice.number,
                issue_date=a.invoice.issue_date,
                gross_total=a.invoice.gross_total,
                currency=a.invoice.currency,
                approved_by=a.approved_by,
                approved_at=a.approved_at,
            )
        )
    return CounterpartyDocumentList(items=items, total=total)
