from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.events import DocumentDeleted
from app.modules.export.models import ExportJob


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    # A delivery in progress holds its jobs locked; this waits for it to finish.
    await session.execute(delete(ExportJob).where(ExportJob.document_id == event.document_id))
