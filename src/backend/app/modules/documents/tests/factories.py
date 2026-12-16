from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain
from app.modules.documents.domain import DocumentSource, DocumentStatus
from app.modules.documents.models import Document

PDF = b"%PDF-1.7\n%%EOF\n"


async def add_document(
    session: AsyncSession,
    *,
    filename: str = "invoice.pdf",
    status: DocumentStatus = DocumentStatus.RECEIVED,
    data: bytes | None = None,
    owner_id: UUID | None = None,
    source: DocumentSource = DocumentSource.UPLOAD,
) -> Document:
    data = data if data is not None else PDF + uuid7().bytes
    sha256 = domain.file_hash(data)
    document = Document(
        owner_id=owner_id,
        file_key=domain.file_key(sha256),
        file_hash=sha256,
        filename=filename,
        mime_type="application/pdf",
        size_bytes=len(data),
        source=source,
        status=status,
    )
    session.add(document)
    await session.flush()
    await session.refresh(document)
    return document
