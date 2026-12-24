from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.features.receive_from_telegram import receive_from_telegram
from app.modules.notifications.models import TelegramLink
from app.modules.notifications.tests.factories import add_link, add_user
from app.modules.notifications.tests.fakes import InMemoryFileStorage
from app.shared.config import Settings

PDF = b"%PDF-1.7\n%%EOF\n"
BASE_URL = "http://paperwise.localhost:5173"
SETTINGS = Settings(app_env="test", app_base_url=BASE_URL, demo_document_quota=1)


async def receive(
    session: AsyncSession,
    link: TelegramLink,
    data: bytes,
    filename: str,
    message_id: int = 1,
    *,
    settings: Settings = SETTINGS,
) -> str:
    return await receive_from_telegram(
        session,
        STORAGE,
        link,
        data,
        filename=filename,
        message_id=message_id,
        settings=settings,
    )


STORAGE = InMemoryFileStorage()


def document_link(document_id: UUID, label: str) -> str:
    return f'\n<a href="{BASE_URL}/documents/{document_id}">{label}</a>'


@pytest.fixture
async def link(session: AsyncSession) -> TelegramLink:
    return await add_link(session, await add_user(session), chat_id=777, language="ru")


async def test_new_file_becomes_a_telegram_document(
    session: AsyncSession, link: TelegramLink
) -> None:
    data = PDF + uuid7().bytes

    reply = await receive(session, link, data, "счёт <1>.pdf", message_id=42)

    row = (
        await session.execute(
            text(
                "SELECT id, source, source_ref, status FROM documents.documents WHERE filename = :f"
            ),
            {"f": "счёт <1>.pdf"},
        )
    ).one()
    assert tuple(row)[1:] == ("telegram", "777:42", "received")
    assert reply == (
        "Получил <b>счёт &lt;1&gt;.pdf</b>, обрабатываю. Результат пришлю сюда."
        + document_link(row.id, "Открыть документ")
    )


async def test_duplicate_reports_current_status(session: AsyncSession, link: TelegramLink) -> None:
    data = PDF + uuid7().bytes
    await receive(session, link, data, "a.pdf")

    reply = await receive(session, link, data, "b.pdf")

    original = await session.scalar(
        text("SELECT id FROM documents.documents WHERE filename = 'a.pdf'")
    )
    assert reply == (
        "<b>a.pdf</b> уже был получен раньше. Текущий статус: получен."
        + document_link(original, "Открыть оригинал")
    )


@pytest.mark.parametrize(
    ("data", "expected"),
    [(b"", "Файл пустой."), (b"hello", "Поддерживаются только файлы PDF, PNG и JPEG.")],
)
async def test_rejects_bad_files(
    session: AsyncSession, link: TelegramLink, data: bytes, expected: str
) -> None:
    assert await receive(session, link, data, "x") == expected


async def test_demo_users_file_is_theirs_and_counts_against_the_quota(
    session: AsyncSession,
) -> None:
    user_id = await add_user(session, role="demo")
    link = await add_link(session, user_id, chat_id=778)

    await receive(session, link, PDF + uuid7().bytes, "first.pdf")
    reply = await receive(session, link, PDF + uuid7().bytes, "second.pdf")

    owner = await session.scalar(
        text("SELECT owner_id FROM documents.documents WHERE filename = 'first.pdf'")
    )
    used = await session.scalar(
        text("SELECT documents_uploaded FROM identity.users WHERE id = :id"), {"id": user_id}
    )
    assert (owner, used) == (user_id, 1)
    refusal = "All 1 demo documents are used, so this file was not taken in."
    assert reply == refusal

    selling = SETTINGS.model_copy(update={"payment_provider": "fake"})
    offer = await receive(session, link, PDF + uuid7().bytes, "third.pdf", settings=selling)
    assert offer == f'{refusal}\n<a href="{BASE_URL}/billing">Buy documents</a>'


async def test_deactivated_user_cannot_send_files(session: AsyncSession) -> None:
    link = await add_link(session, await add_user(session, active=False), chat_id=779)

    reply = await receive(session, link, PDF + uuid7().bytes, "a.pdf")

    assert reply.startswith("This chat is not linked")
