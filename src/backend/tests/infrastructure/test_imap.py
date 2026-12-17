import socket
import time

import pytest

from app.infrastructure.imap import ImapMailboxClient, MailHostNotPublicError, connect_public
from app.shared.mail import MailboxBatch, MailboxError, MailboxLocation
from tests.infrastructure.fake_imap_server import ImapScript, ScriptedMessage, imap_server


def location(host: str, *, use_ssl: bool) -> MailboxLocation:
    return MailboxLocation(
        host=host,
        port=993 if use_ssl else 143,
        use_ssl=use_ssl,
        username="u",
        password="p",
        folder="INBOX",
        public_only=True,
    )


@pytest.mark.parametrize("use_ssl", [True, False])
async def test_public_only_mailbox_refuses_private_hosts(use_ssl: bool) -> None:
    with pytest.raises(MailboxError, match="does not resolve to a public address"):
        await ImapMailboxClient().fetch_new(
            location("127.0.0.1", use_ssl=use_ssl), after_uid=None, uid_validity=None, limit=1
        )


def test_a_name_with_any_private_address_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 993)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 993)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)

    with pytest.raises(MailHostNotPublicError):
        connect_public("mail.example.com", 993, 1.0)


def mime_with_pdf(filler: int = 0) -> bytes:
    return (
        b"From: boss@example.com\r\nSubject: Invoice\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="b"\r\n\r\n'
        b"--b\r\nContent-Type: text/plain\r\n\r\nhello" + b"x" * filler + b"\r\n"
        b"--b\r\nContent-Type: application/pdf\r\n"
        b'Content-Disposition: attachment; filename="invoice.pdf"\r\n\r\n'
        b"%PDF-1.7\r\n--b--\r\n"
    )


def local(port: int) -> MailboxLocation:
    return MailboxLocation(
        host="127.0.0.1",
        port=port,
        use_ssl=False,
        username="u",
        password="p",
        folder="INBOX",
    )


async def fetch(client: ImapMailboxClient, port: int, *, limit: int = 20) -> MailboxBatch:
    return await client.fetch_new(local(port), after_uid=10, uid_validity=7, limit=limit)


async def test_reads_new_messages_and_skips_oversized_ones_without_downloading() -> None:
    script = ImapScript(
        messages={
            11: ScriptedMessage(mime_with_pdf()),
            12: ScriptedMessage(b"never sent", declared_size=10**9),
            13: ScriptedMessage(mime_with_pdf()),
        }
    )
    with imap_server(script) as port:
        batch = await fetch(ImapMailboxClient(), port)

    assert batch.reset_to_uid is None
    assert [(m.uid, m.oversized_bytes) for m in batch.messages] == [
        (11, None),
        (12, 10**9),
        (13, None),
    ]
    assert [a.filename for a in batch.messages[0].attachments] == ["invoice.pdf"]
    assert script.body_fetches == [11, 13]


async def test_stops_at_the_byte_budget_and_keeps_the_rest_for_the_next_poll() -> None:
    body = mime_with_pdf(filler=3000)
    script = ImapScript(messages={uid: ScriptedMessage(body) for uid in (11, 12, 13)})
    client = ImapMailboxClient(max_bytes_per_poll=len(body) * 2 + 10)
    with imap_server(script) as port:
        batch = await fetch(client, port)

    assert [m.uid for m in batch.messages] == [11, 12]


async def test_a_literal_larger_than_announced_is_refused_before_reading() -> None:
    script = ImapScript(
        messages={11: ScriptedMessage(b"x" * 100, declared_size=100, announced_literal=10**9)}
    )
    with imap_server(script) as port, pytest.raises(MailboxError, match="sent more than"):
        await fetch(ImapMailboxClient(max_bytes_per_poll=10_000), port)


async def test_a_server_that_trickles_bytes_is_cut_off_at_the_deadline() -> None:
    started = time.monotonic()
    with (
        imap_server(ImapScript(trickle_greeting=True)) as port,
        pytest.raises(MailboxError, match=r"did not finish within 0\.5 s"),
    ):
        await fetch(ImapMailboxClient(deadline_seconds=0.5), port)

    assert time.monotonic() - started < 3
