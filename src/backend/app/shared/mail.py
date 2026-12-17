from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class MailboxLocation:
    host: str
    port: int
    use_ssl: bool
    username: str
    password: str
    folder: str
    # Connect only if the host resolves to public addresses (mailboxes of untrusted users).
    public_only: bool = False


@dataclass(frozen=True)
class MailAttachment:
    filename: str | None
    data: bytes


@dataclass(frozen=True)
class MailMessage:
    uid: int
    sender: str
    subject: str
    attachments: Sequence[MailAttachment]
    # Set instead of attachments for a message too large to download.
    oversized_bytes: int | None = None


@dataclass(frozen=True)
class MailboxBatch:
    uid_validity: int
    # Set instead of messages when the stored position must move without importing anything:
    # first poll or renumbered folder (the highest UID that exists now), or an empty UID window.
    reset_to_uid: int | None
    messages: Sequence[MailMessage]


class MailboxError(Exception):
    pass
