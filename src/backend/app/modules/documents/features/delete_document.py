from dataclasses import dataclass
from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain
from app.modules.documents.access import can_see
from app.modules.documents.domain import DocumentStatus
from app.modules.documents.events import DocumentDeleted
from app.modules.documents.features.upload_document import lock_file_key
from app.modules.documents.models import Document
from app.modules.documents.ports import FileStorage
from app.modules.identity.public import CurrentUserDep
from app.shared.db import SessionDep
from app.shared.outbox import publish

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["documents"])


@router.delete(
    "/documents/{document_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Document not found"},
        status.HTTP_409_CONFLICT: {"description": "Document is still being processed"},
    },
)
async def delete_document(document_id: UUID, session: SessionDep, user: CurrentUserDep) -> Response:
    # The row lock makes a concurrent rerun or a consumer holding the document wait.
    document = await session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None or not can_see(user, document):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if not domain.can_delete(DocumentStatus(document.status)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is still being processed")

    await session.delete(document)
    publish(session, DocumentDeleted(document_id=document.id, file_key=document.file_key))
    await session.commit()
    logger.info("document_deleted", document_id=str(document_id), status=document.status)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@dataclass(frozen=True)
class DeleteFile:
    storage: FileStorage

    async def __call__(self, session: AsyncSession, event: DocumentDeleted) -> None:
        await lock_file_key(session, event.file_key)
        if await session.scalar(select(exists().where(Document.file_key == event.file_key))):
            logger.info("document_file_kept", file_key=event.file_key)
            return
        await self.storage.delete(event.file_key)
        logger.info("document_file_deleted", file_key=event.file_key)
