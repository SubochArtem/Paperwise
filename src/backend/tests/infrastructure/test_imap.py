import socket

import pytest

from app.infrastructure.imap import ImapMailboxClient, MailHostNotPublicError, connect_public
from app.shared.mail import MailboxError, MailboxLocation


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
