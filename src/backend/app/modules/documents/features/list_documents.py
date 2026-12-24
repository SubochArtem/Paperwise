from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.modules.documents.access import visible_to
from app.modules.documents.domain import DocumentSource, DocumentStatus
from app.modules.documents.models import Document
from app.modules.documents.schemas import DocumentSummary
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep

router = APIRouter(tags=["documents"])

MAX_LIMIT = 200


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int


@router.get("/documents")
async def list_documents(
    *,
    session: SessionDep,
    user: CurrentUserDep,
    status: Annotated[list[DocumentStatus] | None, Query()] = None,
    source: Annotated[list[DocumentSource] | None, Query()] = None,
    q: Annotated[
        str | None, Query(max_length=200, description="Part of the file name, case-insensitive")
    ] = None,
    doc_type: Annotated[list[str] | None, Query()] = None,
    counterparty_id: UUID | None = None,
    received_from: Annotated[
        datetime | None, Query(description="Only documents received at or after this time")
    ] = None,
    received_before: Annotated[
        datetime | None, Query(description="Only documents received before this time")
    ] = None,
    updated_since: Annotated[
        datetime | None,
        Query(description="Only documents changed at or after this time (ISO 8601)"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    query = select(Document).where(visible_to(user))
    if status:
        query = query.where(Document.status.in_(status))
    if source:
        query = query.where(Document.source.in_(source))
    if q and (term := q.strip()):
        query = query.where(Document.filename.icontains(term, autoescape=True))
    if doc_type:
        query = query.where(Document.doc_type.in_(doc_type))
    if counterparty_id is not None:
        query = query.where(Document.counterparty_id == counterparty_id)
    if received_from is not None:
        query = query.where(Document.created_at >= received_from)
    if received_before is not None:
        query = query.where(Document.created_at < received_before)
    if updated_since is not None:
        query = query.where(Document.updated_at >= updated_since)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    documents = await session.scalars(
        query.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit).offset(offset)
    )
    return DocumentList(items=[DocumentSummary.from_model(d) for d in documents], total=total or 0)
