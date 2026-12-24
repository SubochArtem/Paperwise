from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.events import DocumentDeleted
from app.modules.extraction.models import Extraction


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    await session.execute(delete(Extraction).where(Extraction.document_id == event.document_id))
