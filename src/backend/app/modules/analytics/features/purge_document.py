from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models import DocumentMetric
from app.modules.documents.events import DocumentDeleted


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    await session.execute(
        delete(DocumentMetric).where(DocumentMetric.document_id == event.document_id)
    )
