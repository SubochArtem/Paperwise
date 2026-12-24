from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain import DocumentStatus
from app.modules.documents.models import Document
from app.modules.validation.events import ValidationCompleted

_DECIDED = (DocumentStatus.APPROVED, DocumentStatus.EXPORTED)


async def on_validation_completed(session: AsyncSession, event: ValidationCompleted) -> None:
    # A late delivery must not overwrite the counterparty chosen at approval.
    await session.execute(
        update(Document)
        .where(Document.id == event.document_id, Document.status.not_in(_DECIDED))
        .values(counterparty_id=event.counterparty_id)
    )
