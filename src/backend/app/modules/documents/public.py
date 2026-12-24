from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.access import can_see, ids_owned_by
from app.modules.documents.domain import DocumentSource, DocumentStatus, uploaded_via_api_by
from app.modules.documents.features.change_status import change_status
from app.modules.documents.features.upload_document import (
    DemoDailyLimitError,
    EmptyFileError,
    IntakeResult,
    UnsupportedFileTypeError,
    demo_documents_accepted_today,
    receive_document,
    receive_user_document,
)
from app.modules.documents.models import Document
from app.modules.documents.ports import FileStorage
from app.modules.identity.public import CurrentUser, sees_all_data

__all__ = [
    "DemoDailyLimitError",
    "DocumentInfo",
    "DocumentSource",
    "DocumentStatus",
    "EmptyFileError",
    "FileStorage",
    "IntakeResult",
    "UnsupportedFileTypeError",
    "demo_documents_accepted_today",
    "document_ids_owned_by",
    "get_document",
    "get_documents",
    "get_visible_document",
    "lock_document",
    "receive_document",
    "receive_user_document",
    "start_rerun",
    "visible_document_ids",
]


@dataclass(frozen=True)
class DocumentInfo:
    id: UUID
    owner_id: UUID | None
    filename: str
    file_key: str
    mime_type: str
    source: DocumentSource
    status: DocumentStatus
    source_ref: str | None
    created_at: datetime
    # Set for documents sent with a personal API key.
    api_uploader_id: UUID | None


async def get_document(session: AsyncSession, document_id: UUID) -> DocumentInfo | None:
    document = await session.get(Document, document_id)
    return _info(document) if document is not None else None


async def get_documents(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, DocumentInfo]:
    if not ids:
        return {}
    documents = await session.scalars(select(Document).where(Document.id.in_(ids)))
    return {document.id: _info(document) for document in documents}


async def lock_document(session: AsyncSession, document_id: UUID) -> DocumentInfo | None:
    """For writes about a document that may already be deleted: None if it is gone.

    Keeps the document from being deleted until the transaction ends, so the purge that follows
    a deletion always sees what the caller wrote. Status changes are not blocked.
    """
    document = await session.scalar(
        select(Document)
        .where(Document.id == document_id)
        .with_for_update(read=True, key_share=True)
    )
    return _info(document) if document is not None else None


async def get_visible_document(
    session: AsyncSession, user: CurrentUser, document_id: UUID
) -> DocumentInfo | None:
    """None if the document does not exist or belongs to someone the user may not see."""
    document = await session.get(Document, document_id)
    return _info(document) if document is not None and can_see(user, document) else None


def visible_document_ids(user: CurrentUser) -> Select[UUID] | None:
    """Subquery of the ids the user may see, for `column.in_(...)`; None means all."""
    return None if sees_all_data(user) else ids_owned_by(user.id)


def document_ids_owned_by(owner_id: UUID | None) -> Select[UUID]:
    """Subquery of the ids of one owner's documents (None: the organization's)."""
    return ids_owned_by(owner_id)


def _info(document: Document) -> DocumentInfo:
    return DocumentInfo(
        id=document.id,
        owner_id=document.owner_id,
        filename=document.filename,
        file_key=document.file_key,
        mime_type=document.mime_type,
        source=DocumentSource(document.source),
        status=DocumentStatus(document.status),
        source_ref=document.source_ref,
        created_at=document.created_at,
        api_uploader_id=uploaded_via_api_by(document.source, document.source_ref),
    )


async def start_rerun(session: AsyncSession, document_id: UUID) -> bool:
    """Moves a failed document back to EXTRACTING; returns False if it is not failed.

    Does not commit: the caller publishes the rerun event in the same transaction, and the row
    lock makes a concurrent rerun of the same document wait and then see EXTRACTING.
    """
    status = await session.scalar(
        select(Document.status).where(Document.id == document_id).with_for_update()
    )
    if status != DocumentStatus.FAILED:
        return False
    return await change_status(session, document_id, DocumentStatus.EXTRACTING, reason="Rerun")
