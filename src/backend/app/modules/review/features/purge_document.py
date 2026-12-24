from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.events import DocumentDeleted
from app.modules.review.models import ApprovedDocument, ReviewTask


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    # Corrections go with their tasks (ON DELETE CASCADE).
    await session.execute(delete(ReviewTask).where(ReviewTask.document_id == event.document_id))
    await session.execute(
        delete(ApprovedDocument).where(ApprovedDocument.document_id == event.document_id)
    )
