from datetime import date
from uuid import UUID, uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.contracts.events import ContractExpiring
from app.modules.export.events import ExportFailed
from app.modules.extraction.events import ExtractionFailed
from app.modules.notifications.features.notify import Notify
from app.modules.notifications.tests.factories import add_document, add_link, add_user
from app.modules.notifications.tests.fakes import FakeTelegramSender, SentMessage
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired
from app.shared.telegram import TelegramChatUnavailableError, TelegramError

BASE_URL = "https://paperwise.example.com/"


@pytest.fixture
def sender() -> FakeTelegramSender:
    return FakeTelegramSender()


@pytest.fixture
def notify(sender: FakeTelegramSender) -> Notify:
    return Notify(sender, BASE_URL)


def review_required(document_id: UUID, task_id: UUID | None = None) -> ReviewRequired:
    return ReviewRequired(document_id=document_id, review_task_id=task_id or uuid7())


def approved(document_id: UUID, by: str) -> DocumentApproved:
    return DocumentApproved(document_id=document_id, extraction_id=uuid7(), approved_by=by)


async def test_broadcast_goes_to_active_linked_users(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, await add_user(session), chat_id=2, language="ru")
    await add_link(session, await add_user(session, active=False), chat_id=3)
    document_id = await add_document(session, filename="a&b.pdf")
    task_id = uuid7()

    await notify.on_review_required(session, review_required(document_id, task_id))

    url = f"https://paperwise.example.com/review/{task_id}"
    assert sender.sent == [
        SentMessage(
            1, f'📝 <b>a&amp;b.pdf</b> needs review.\n<a href="{url}">Open review</a>', None
        ),
        SentMessage(
            2,
            f'📝 <b>a&amp;b.pdf</b> нужно проверить.\n<a href="{url}">Открыть проверку</a>',
            None,
        ),
    ]


async def test_organization_documents_are_not_sent_to_demo_users(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, await add_user(session, role="demo"), chat_id=2)
    document_id = await add_document(session)

    await notify.on_review_required(session, review_required(document_id))

    assert [m.chat_id for m in sender.sent] == [1]


async def test_demo_documents_go_only_to_their_owner(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    owner = await add_user(session, role="demo")
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, owner, chat_id=2)
    await add_link(session, await add_user(session, role="demo"), chat_id=3)
    document_id = await add_document(session, owner_id=owner)

    await notify.on_review_required(session, review_required(document_id))
    await notify.on_extraction_failed(
        session, ExtractionFailed(document_id=document_id, extraction_id=uuid7(), reason="x")
    )

    assert [m.chat_id for m in sender.sent] == [2, 2]


async def test_demo_owner_gets_outcomes_of_their_telegram_documents(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    owner = await add_user(session, role="demo")
    await add_link(session, owner, chat_id=2)
    document_id = await add_document(session, owner_id=owner, source="telegram", source_ref="2:42")

    await notify.on_document_approved(session, approved(document_id, "system"))

    assert [(m.chat_id, m.reply_to_message_id) for m in sender.sent] == [(2, 42)]


async def test_telegram_sender_gets_a_reply_to_their_message(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, await add_user(session), chat_id=2)
    document_id = await add_document(session, source="telegram", source_ref="2:42")

    await notify.on_extraction_failed(
        session,
        ExtractionFailed(document_id=document_id, extraction_id=uuid7(), reason="Not readable"),
    )

    assert [(m.chat_id, m.reply_to_message_id) for m in sender.sent] == [(1, None), (2, 42)]
    assert "Could not process <b>invoice.pdf</b>: Not readable" in sender.sent[0].text
    assert (
        f'<a href="https://paperwise.example.com/documents/{document_id}">' in sender.sent[0].text
    )


async def test_export_failure_links_to_failed_exports(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    document_id = await add_document(session)

    await notify.on_export_failed(
        session,
        ExportFailed(document_id=document_id, job_id=uuid7(), target_id=uuid7(), error="HTTP 500"),
    )

    assert sender.sent[0].text == (
        "⚠️ Export of <b>invoice.pdf</b> failed: HTTP 500\n"
        '<a href="https://paperwise.example.com/exports?status=failed">Open failed exports</a>'
    )


async def test_outcomes_go_only_to_the_telegram_sender(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, await add_user(session), chat_id=2, language="ru")
    from_telegram = await add_document(session, source="telegram", source_ref="2:7")
    uploaded = await add_document(session)

    await notify.on_document_approved(session, approved(from_telegram, "system"))
    await notify.on_document_approved(session, approved(from_telegram, str(uuid7())))
    await notify.on_document_rejected(
        session,
        DocumentRejected(
            document_id=from_telegram, review_task_id=uuid7(), rejected_by="u", reason="Дубль"
        ),
    )
    await notify.on_document_approved(session, approved(uploaded, "system"))

    link = (
        f'\n<a href="https://paperwise.example.com/documents/{from_telegram}">Открыть документ</a>'
    )
    assert sender.sent == [
        SentMessage(2, "✅ <b>invoice.pdf</b> одобрен автоматически." + link, 7),
        SentMessage(2, "✅ <b>invoice.pdf</b> одобрен после проверки." + link, 7),
        SentMessage(2, "❌ <b>invoice.pdf</b> отклонён: Дубль" + link, 7),
    ]


async def test_outcomes_of_api_documents_go_to_the_key_owner(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    uploader = await add_user(session)
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, uploader, chat_id=2)
    document_id = await add_document(session, source="api", source_ref=str(uploader))

    await notify.on_document_approved(session, approved(document_id, "system"))
    await notify.on_review_required(session, review_required(document_id))

    assert [(m.chat_id, m.reply_to_message_id) for m in sender.sent] == [
        (2, None),
        (1, None),
        (2, None),
    ]
    assert "approved automatically" in sender.sent[0].text


async def test_muted_kinds_are_not_sent(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    quiet = await add_link(session, await add_user(session), chat_id=1)
    quiet.muted = ["review_required"]
    await add_link(session, await add_user(session), chat_id=2)
    await session.flush()
    document_id = await add_document(session)

    await notify.on_review_required(session, review_required(document_id))
    await notify.on_extraction_failed(
        session, ExtractionFailed(document_id=document_id, extraction_id=uuid7(), reason="x")
    )

    assert [m.chat_id for m in sender.sent] == [2, 1, 2]


async def test_unlinked_sender_gets_no_outcome(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    document_id = await add_document(session, source="telegram", source_ref="2:7")

    await notify.on_document_approved(session, approved(document_id, "system"))

    assert sender.sent == []


async def test_unavailable_chat_is_skipped(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    await add_link(session, await add_user(session), chat_id=2)
    sender.errors[1] = TelegramChatUnavailableError("Forbidden: bot was blocked by the user")
    document_id = await add_document(session)

    await notify.on_review_required(session, review_required(document_id))

    assert [m.chat_id for m in sender.sent] == [2]


async def test_other_send_errors_are_retried(
    session: AsyncSession, notify: Notify, sender: FakeTelegramSender
) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    sender.errors[1] = TelegramError("Network")
    document_id = await add_document(session)

    with pytest.raises(TelegramError):
        await notify.on_review_required(session, review_required(document_id))


async def test_without_bot_nothing_is_sent(session: AsyncSession) -> None:
    await add_link(session, await add_user(session), chat_id=1)
    document_id = await add_document(session)

    await Notify(None, BASE_URL).on_review_required(session, review_required(document_id))


@pytest.mark.parametrize(
    ("language", "number", "supplier", "days_left", "expected"),
    [
        (
            "en",
            "17/2026",
            "A&B",
            7,
            "⏳ Contract No. 17/2026 with <b>A&amp;B</b> ends on 2026-06-30, in 7 days.",
        ),
        ("en", None, None, 1, "⏳ Contract ends on 2026-06-30, tomorrow."),
        (
            "ru",
            "17",
            "ООО «Вектор»",
            22,
            "⏳ Договор № 17 с <b>ООО «Вектор»</b> заканчивается 30.06.2026, через 22 дня.",
        ),
        ("ru", "17", None, 0, "⏳ Договор № 17 заканчивается 30.06.2026, сегодня."),
        ("ru", None, None, 11, "⏳ Договор заканчивается 30.06.2026, через 11 дней."),
    ],
)
async def test_contract_expiring_is_broadcast(
    session: AsyncSession,
    notify: Notify,
    sender: FakeTelegramSender,
    *,
    language: str,
    number: str | None,
    supplier: str | None,
    days_left: int,
    expected: str,
) -> None:
    await add_link(session, await add_user(session), chat_id=1, language=language)
    document_id = await add_document(session, filename="contract.pdf")

    await notify.on_contract_expiring(
        session,
        ContractExpiring(
            document_id=document_id,
            number=number,
            supplier_name=supplier,
            end_date=date(2026, 6, 30),
            days_left=days_left,
        ),
    )

    [message] = sender.sent
    url = f"https://paperwise.example.com/contracts/{document_id}"
    label = "Open contract" if language == "en" else "Открыть договор"
    assert message.text == f'{expected}\n<a href="{url}">{label}</a>'
