from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.events import DocumentDeleted
from app.modules.validation.models import ValidationRun


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    # Issues go with their runs (ON DELETE CASCADE). Runs of other invoices matched to a deleted
    # contract keep its id: they record what the check saw at the time.
    await session.execute(
        delete(ValidationRun).where(ValidationRun.document_id == event.document_id)
    )
