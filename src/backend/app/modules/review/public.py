from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import public as documents
from app.modules.extraction.public import Contract, DocType, Invoice
from app.modules.review.domain import SYSTEM_APPROVER, ReviewStatus
from app.modules.review.models import ApprovedDocument, FieldCorrection, ReviewTask

__all__ = [
    "SYSTEM_APPROVER",
    "ApprovedContract",
    "ApprovedInvoice",
    "approved_documents_between",
    "approved_documents_for_counterparty",
    "corrections_count",
    "get_approved_contract",
    "get_approved_document",
    "rejected_documents",
]


@dataclass(frozen=True)
class ApprovedInvoice:
    document_id: UUID
    invoice: Invoice
    counterparty_id: UUID | None
    approved_by: str
    approved_at: datetime

    @property
    def auto_approved(self) -> bool:
        return self.approved_by == SYSTEM_APPROVER


@dataclass(frozen=True)
class ApprovedContract:
    document_id: UUID
    contract: Contract
    approved_by: str
    approved_at: datetime


_INVOICE_SHAPED = ApprovedDocument.doc_type != DocType.CONTRACT.value


async def get_approved_document(session: AsyncSession, document_id: UUID) -> ApprovedInvoice | None:
    """An approved invoice-shaped document; None for contracts."""
    approved = await session.get(ApprovedDocument, document_id)
    if approved is None or approved.doc_type == DocType.CONTRACT:
        return None
    return _approved_invoice(approved)


async def get_approved_contract(
    session: AsyncSession, document_id: UUID
) -> ApprovedContract | None:
    approved = await session.get(ApprovedDocument, document_id)
    if approved is None or approved.doc_type != DocType.CONTRACT:
        return None
    return ApprovedContract(
        document_id=approved.document_id,
        contract=Contract.model_validate(approved.data),
        approved_by=approved.approved_by,
        approved_at=approved.approved_at,
    )


async def approved_documents_for_counterparty(
    session: AsyncSession, counterparty_id: UUID, owner_id: UUID | None, limit: int, offset: int
) -> tuple[list[ApprovedInvoice], int]:
    """Newest first, with the total count. Only documents of the registry's owner (None: the
    organization's): staff may link an entry of another registry, which must not leak there."""
    query = select(ApprovedDocument).where(
        ApprovedDocument.counterparty_id == counterparty_id,
        ApprovedDocument.document_id.in_(documents.document_ids_owned_by(owner_id)),
        _INVOICE_SHAPED,
    )
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = await session.scalars(
        query.order_by(ApprovedDocument.approved_at.desc(), ApprovedDocument.document_id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_approved_invoice(row) for row in rows], total or 0


async def approved_documents_between(
    session: AsyncSession,
    approved_from: datetime | None,
    approved_before: datetime | None,
    limit: int,
    owner_id: UUID | None = None,
) -> list[ApprovedInvoice]:
    """One owner's documents (None: the organization's), oldest first; `approved_from` is
    inclusive, `approved_before` exclusive."""
    query = select(ApprovedDocument).where(
        ApprovedDocument.document_id.in_(documents.document_ids_owned_by(owner_id)),
        _INVOICE_SHAPED,
    )
    if approved_from is not None:
        query = query.where(ApprovedDocument.approved_at >= approved_from)
    if approved_before is not None:
        query = query.where(ApprovedDocument.approved_at < approved_before)
    rows = await session.scalars(
        query.order_by(ApprovedDocument.approved_at, ApprovedDocument.document_id).limit(limit)
    )
    return [_approved_invoice(row) for row in rows]


def _approved_invoice(approved: ApprovedDocument) -> ApprovedInvoice:
    return ApprovedInvoice(
        document_id=approved.document_id,
        invoice=Invoice.model_validate(approved.data),
        counterparty_id=approved.counterparty_id,
        approved_by=approved.approved_by,
        approved_at=approved.approved_at,
    )


async def rejected_documents(session: AsyncSession, document_ids: Collection[UUID]) -> set[UUID]:
    if not document_ids:
        return set()
    rejected = await session.scalars(
        select(ReviewTask.document_id).where(
            ReviewTask.document_id.in_(document_ids), ReviewTask.status == ReviewStatus.REJECTED
        )
    )
    return set(rejected)


async def corrections_count(session: AsyncSession, document_id: UUID) -> int:
    """Fields changed by the reviewer in the document's latest task."""
    task_id = await session.scalar(
        select(ReviewTask.id)
        .where(ReviewTask.document_id == document_id)
        .order_by(ReviewTask.created_at.desc(), ReviewTask.id.desc())
        .limit(1)
    )
    if task_id is None:
        return 0
    count = await session.scalar(
        select(func.count()).select_from(FieldCorrection).where(FieldCorrection.task_id == task_id)
    )
    return count or 0
