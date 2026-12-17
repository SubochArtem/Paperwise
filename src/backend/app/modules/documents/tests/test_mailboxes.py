import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid7

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain import DocumentSource
from app.modules.documents.features.poll_mailboxes import QUOTA_USED_UP, PollMailboxes
from app.modules.documents.models import Document, Mailbox
from app.modules.documents.tests.fakes import FakeMailboxClient, InMemoryFileStorage
from app.modules.identity.public import CurrentUser, Role
from app.shared.config import Settings
from app.shared.mail import (
    MailAttachment,
    MailboxBatch,
    MailboxError,
    MailMessage,
)

PDF = b"%PDF-1.7\n%%EOF\n"
MAX_BYTES = 1024

BODY = {
    "name": "Invoices",
    "host": "imap.example.com",
    "username": "ap@example.com",
    "password": "secret",
}


@pytest.fixture
def mail() -> FakeMailboxClient:
    return FakeMailboxClient()


@pytest.fixture
def poll(
    session: AsyncSession, mail: FakeMailboxClient, storage: InMemoryFileStorage
) -> PollMailboxes:
    @asynccontextmanager
    async def same_session() -> AsyncIterator[AsyncSession]:
        yield session

    settings = Settings(app_env="test", max_upload_bytes=MAX_BYTES, demo_document_quota=1)
    # One shared test session cannot serve concurrent polls.
    return PollMailboxes(same_session, mail, storage, settings, concurrency=1)


async def add_demo_user(session: AsyncSession, *, active: bool = True) -> UUID:
    user_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO identity.users (id, email, role, is_active) "
            "VALUES (:id, :email, 'demo', :active)"
        ),
        {"id": user_id, "email": f"{user_id}@example.com", "active": active},
    )
    return user_id


async def add_mailbox(
    session: AsyncSession,
    *,
    last_uid: int | None = None,
    uid_validity: int | None = None,
    owner_id: UUID | None = None,
) -> Mailbox:
    mailbox = Mailbox(
        owner_id=owner_id,
        name="Invoices",
        host="imap.example.com",
        port=993,
        use_ssl=True,
        username="ap@example.com",
        password="secret",
        folder="INBOX",
        last_uid=last_uid,
        uid_validity=uid_validity,
    )
    session.add(mailbox)
    await session.commit()
    return mailbox


def message(uid: int, *attachments: MailAttachment) -> MailMessage:
    return MailMessage(
        uid=uid, sender="boss@example.com", subject=f"Mail {uid}", attachments=attachments
    )


async def test_first_poll_only_records_position(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session)
    mail.batch = MailboxBatch(uid_validity=7, reset_to_uid=120, messages=[])

    assert await poll() == 0

    assert (mailbox.last_uid, mailbox.uid_validity) == (120, 7)
    assert mailbox.last_polled_at is not None
    assert mailbox.last_error is None
    assert mail.calls == [(None, None)]
    assert (await session.scalars(select(Document))).all() == []


async def test_poll_imports_supported_attachments_and_moves_position(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session, last_uid=10, uid_validity=7)
    mail.batch = MailboxBatch(
        uid_validity=7,
        reset_to_uid=None,
        messages=[
            message(
                11,
                MailAttachment("invoice.pdf", PDF),
                MailAttachment("notes.txt", b"hello"),
                MailAttachment("huge.pdf", PDF + b"x" * MAX_BYTES),
            ),
            message(12),
        ],
    )

    assert await poll() == 1

    documents = (await session.scalars(select(Document))).all()
    assert [(d.filename, d.source, d.source_ref) for d in documents] == [
        ("invoice.pdf", DocumentSource.EMAIL, "boss@example.com: Mail 11")
    ]
    assert mailbox.last_uid == 12
    assert mail.calls == [(10, 7)]


async def test_oversized_message_is_skipped_and_passed(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session, last_uid=10, uid_validity=7)
    oversized = MailMessage(uid=11, sender="", subject="", attachments=[], oversized_bytes=10**9)
    mail.batch = MailboxBatch(uid_validity=7, reset_to_uid=None, messages=[oversized])

    assert await poll() == 0

    assert mailbox.last_uid == 11
    assert mailbox.last_error is None


async def test_poll_does_not_start_while_the_previous_one_runs(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session, last_uid=10, uid_validity=7)
    mail.batch = MailboxBatch(uid_validity=7, reset_to_uid=None, messages=[message(11)])
    mail.hold = asyncio.Event()
    first = asyncio.create_task(poll())
    await mail.entered.wait()

    assert await poll() == 0

    mail.hold.set()
    assert await first == 0
    assert mail.calls == [(10, 7)]
    assert mailbox.last_uid == 11


async def test_same_attachment_twice_makes_one_document(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    await add_mailbox(session, last_uid=1, uid_validity=7)
    attachment = MailAttachment("a.pdf", PDF)
    mail.batch = MailboxBatch(7, None, [message(2, attachment), message(3, attachment)])

    assert await poll() == 1


async def test_server_error_is_recorded_and_position_kept(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session, last_uid=5, uid_validity=7)
    mail.error = MailboxError("AUTHENTICATIONFAILED")

    assert await poll() == 0

    assert mailbox.last_error == "AUTHENTICATIONFAILED"
    assert mailbox.last_uid == 5

    mail.error = None
    mail.batch = MailboxBatch(7, None, [])
    await poll()
    assert mailbox.last_error is None


async def test_disabled_mailbox_is_not_polled(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    mailbox = await add_mailbox(session)
    mailbox.enabled = False
    await session.commit()

    await poll()

    assert mail.calls == []


async def test_create_hides_password_and_requires_it(client: AsyncClient) -> None:
    created = await client.post("/api/mailboxes", json=BODY)

    assert created.status_code == 201
    assert "password" not in created.json()
    assert created.json()["port"] == 993
    assert created.json()["folder"] == "INBOX"

    missing = await client.post(
        "/api/mailboxes", json={k: v for k, v in BODY.items() if k != "password"}
    )
    assert missing.status_code == 422


async def test_update_keeps_password_and_resets_position_when_folder_changes(
    client: AsyncClient, session: AsyncSession
) -> None:
    mailbox_id = (await client.post("/api/mailboxes", json=BODY)).json()["id"]
    mailbox = await session.get(Mailbox, mailbox_id)
    assert mailbox is not None
    mailbox.last_uid, mailbox.uid_validity = 50, 7
    await session.commit()

    same = {k: v for k, v in BODY.items() if k != "password"}
    assert (
        await client.put(f"/api/mailboxes/{mailbox_id}", json={**same, "name": "AP"})
    ).status_code == 200
    assert mailbox.password == "secret"
    stored = await session.scalar(
        text("SELECT password FROM documents.mailboxes WHERE id = :id"), {"id": mailbox_id}
    )
    assert stored is not None
    assert stored != "secret"
    assert mailbox.last_uid == 50

    moved = await client.put(f"/api/mailboxes/{mailbox_id}", json={**same, "folder": "Invoices"})
    assert moved.status_code == 200
    assert mailbox.password == "secret"
    assert mailbox.last_uid is None
    assert mailbox.uid_validity is None


async def test_list_and_delete(client: AsyncClient) -> None:
    mailbox_id = (await client.post("/api/mailboxes", json=BODY)).json()["id"]

    assert [m["id"] for m in (await client.get("/api/mailboxes")).json()] == [mailbox_id]
    assert (await client.delete(f"/api/mailboxes/{mailbox_id}")).status_code == 204
    assert (await client.delete(f"/api/mailboxes/{mailbox_id}")).status_code == 404
    assert (await client.get("/api/mailboxes")).json() == []


async def test_demo_mailbox_documents_are_owned_and_limited_by_the_quota(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    owner = await add_demo_user(session)
    mailbox = await add_mailbox(session, last_uid=1, uid_validity=7, owner_id=owner)
    mail.batch = MailboxBatch(
        7,
        None,
        [
            message(2, MailAttachment("a.pdf", PDF + b"a")),
            message(3, MailAttachment("b.pdf", PDF + b"b")),
        ],
    )

    assert await poll() == 1

    documents = (await session.scalars(select(Document))).all()
    assert [(d.filename, d.owner_id) for d in documents] == [("a.pdf", owner)]
    assert mailbox.last_uid == 2
    assert mailbox.last_error == QUOTA_USED_UP
    assert mail.locations[0].public_only


async def test_mailbox_of_a_deactivated_owner_is_not_polled(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    await add_mailbox(session, owner_id=await add_demo_user(session, active=False))

    await poll()

    assert mail.calls == []


async def test_organization_mailbox_may_use_private_hosts(
    poll: PollMailboxes, mail: FakeMailboxClient, session: AsyncSession
) -> None:
    await add_mailbox(session)
    mail.batch = MailboxBatch(7, 1, [])

    await poll()

    assert not mail.locations[0].public_only


class TestDemoUser:
    @pytest.fixture
    async def current(self, session: AsyncSession) -> CurrentUser:
        user_id = await add_demo_user(session)
        return CurrentUser(id=user_id, email="demo@example.com", role=Role.DEMO)

    async def test_has_one_own_mailbox(
        self, client: AsyncClient, session: AsyncSession, current: CurrentUser
    ) -> None:
        await add_mailbox(session)

        created = await client.post("/api/mailboxes", json=BODY)
        second = await client.post("/api/mailboxes", json={**BODY, "name": "Other"})

        assert created.status_code == 201
        assert second.status_code == 409
        assert [m["id"] for m in (await client.get("/api/mailboxes")).json()] == [
            created.json()["id"]
        ]
        mailbox = await session.get(Mailbox, created.json()["id"])
        assert mailbox is not None
        assert mailbox.owner_id == current.id

    async def test_cannot_touch_the_organizations_mailbox(
        self, client: AsyncClient, session: AsyncSession
    ) -> None:
        mailbox = await add_mailbox(session)
        same = {k: v for k, v in BODY.items() if k != "password"}

        assert (await client.put(f"/api/mailboxes/{mailbox.id}", json=same)).status_code == 404
        assert (await client.delete(f"/api/mailboxes/{mailbox.id}")).status_code == 404

    @pytest.mark.parametrize(
        ("change", "detail"),
        [
            ({"host": "127.0.0.1"}, "mailbox_host_not_public"),
            ({"host": "mail.internal"}, "mailbox_host_not_public"),
            ({"port": 25}, "mailbox_port_not_allowed"),
        ],
    )
    async def test_only_public_imap_servers(
        self, client: AsyncClient, change: dict[str, object], detail: str
    ) -> None:
        response = await client.post("/api/mailboxes", json={**BODY, **change})

        assert response.status_code == 422
        assert response.json()["detail"] == detail


async def test_staff_do_not_see_demo_mailboxes(client: AsyncClient, session: AsyncSession) -> None:
    await add_mailbox(session, owner_id=await add_demo_user(session))

    assert (await client.get("/api/mailboxes")).json() == []


async def test_api_key_cannot_create_or_change_mailboxes(client: AsyncClient) -> None:
    mailbox_id = (await client.post("/api/mailboxes", json=BODY)).json()["id"]
    key = {"Authorization": "Bearer pw_key"}

    created = await client.post("/api/mailboxes", json=BODY, headers=key)
    updated = await client.put(f"/api/mailboxes/{mailbox_id}", json=BODY, headers=key)

    assert created.status_code == updated.status_code == 403
    assert created.json() == {"detail": "browser_session_required"}
    assert len((await client.get("/api/mailboxes")).json()) == 1
