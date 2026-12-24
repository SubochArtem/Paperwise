from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts.models import ContractAnalysis, ContractReminder, RegisteredContract
from app.modules.documents.events import DocumentDeleted


async def purge_document(session: AsyncSession, event: DocumentDeleted) -> None:
    # Issues go with their analyses (ON DELETE CASCADE).
    for model in (ContractAnalysis, RegisteredContract, ContractReminder):
        await session.execute(delete(model).where(model.document_id == event.document_id))
