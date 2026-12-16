from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import TelegramLink, TelegramLinkCode


async def add_user(session: AsyncSession, *, active: bool = True, role: str = "reviewer") -> UUID:
    user_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO identity.users (id, email, password_hash, role, is_active) "
            "VALUES (:id, :email, 'x', :role, :active)"
        ),
        {"id": user_id, "email": f"{user_id}@example.com", "role": role, "active": active},
    )
    return user_id


async def add_link(
    session: AsyncSession, user_id: UUID, chat_id: int, *, language: str = "en"
) -> TelegramLink:
    link = TelegramLink(user_id=user_id, chat_id=chat_id, username=None, language=language)
    session.add(link)
    await session.flush()
    await session.refresh(link)
    return link


async def add_code(
    session: AsyncSession, user_id: UUID, code: str, *, expires_in: timedelta = timedelta(minutes=5)
) -> None:
    session.add(
        TelegramLinkCode(code=code, user_id=user_id, expires_at=datetime.now(UTC) + expires_in)
    )
    await session.flush()


async def add_document(
    session: AsyncSession,
    *,
    filename: str = "invoice.pdf",
    source: str = "upload",
    source_ref: str | None = None,
    owner_id: UUID | None = None,
) -> UUID:
    document_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents (id, owner_id, file_key, file_hash, filename, "
            "mime_type, size_bytes, source, source_ref, status) VALUES (:id, :owner_id, :key, "
            ":hash, :filename, 'application/pdf', 1, :source, :source_ref, 'received')"
        ),
        {
            "id": document_id,
            "owner_id": owner_id,
            "key": f"files/{document_id}",
            "hash": document_id.hex + document_id.hex,
            "filename": filename,
            "source": source,
            "source_ref": source_ref,
        },
    )
    return document_id
