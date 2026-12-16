from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties import public as counterparties
from app.modules.documents import public as documents
from app.modules.extraction.public import (
    SUPPLIER_MEMORY_EXAMPLE_COUNT,
    SUPPLIER_MEMORY_MIN_APPROVED,
    Invoice,
    Party,
)
from app.modules.review import public as review


class ApprovedSupplierExamples:
    """Composes counterparties and review for extraction (they cannot call each other directly)."""

    async def __call__(
        self, session: AsyncSession, document_id: UUID, supplier: Party
    ) -> Sequence[Invoice]:
        document = await documents.get_document(session, document_id)
        if document is None:
            return []
        match = await counterparties.match(
            session, document.owner_id, supplier.name, supplier.tax_id
        )
        if match is None or match.tax_id_conflict:
            return []
        approved, total = await review.approved_documents_for_counterparty(
            session,
            match.counterparty_id,
            document.owner_id,
            limit=SUPPLIER_MEMORY_EXAMPLE_COUNT,
            offset=0,
        )
        if total < SUPPLIER_MEMORY_MIN_APPROVED:
            return []
        return [a.invoice for a in approved]
