from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.domain import EntryReason
from app.modules.billing.models import Balance, LedgerEntry

__all__ = ["purchased_documents", "spend_purchased_document"]


async def purchased_documents(session: AsyncSession, user_id: UUID) -> int:
    left = await session.scalar(select(Balance.documents).where(Balance.user_id == user_id))
    return left or 0


async def spend_purchased_document(session: AsyncSession, user_id: UUID, document_id: UUID) -> bool:
    """Charges one document to the user's balance; False if nothing is left.

    Does not commit: the charge is kept only if the caller commits the new document with it.
    """
    charged = await session.scalar(
        update(Balance)
        .where(Balance.user_id == user_id, Balance.documents > 0)
        .values(documents=Balance.documents - 1)
        .returning(Balance.user_id)
    )
    if charged is None:
        return False
    session.add(
        LedgerEntry(
            user_id=user_id, documents=-1, reason=EntryReason.DOCUMENT, document_id=document_id
        )
    )
    return True
