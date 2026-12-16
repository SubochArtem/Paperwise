import asyncio
import imaplib
import socket
import ssl

from imap_tools import MailBox, MailBoxUnencrypted
from imap_tools.errors import ImapToolsError

from app.shared.mail import (
    MailAttachment,
    MailboxBatch,
    MailboxError,
    MailboxLocation,
    MailMessage,
)
from app.shared.network import is_public_ip

TIMEOUT_SECONDS = 30.0
MAX_ERROR_LENGTH = 500
MAX_UID_WINDOW = 1000


class ImapMailboxClient:
    async def fetch_new(
        self,
        location: MailboxLocation,
        *,
        after_uid: int | None,
        uid_validity: int | None,
        limit: int,
    ) -> MailboxBatch:
        try:
            return await asyncio.to_thread(_fetch_new, location, after_uid, uid_validity, limit)
        except (ImapToolsError, imaplib.IMAP4.error, OSError) as error:
            raise MailboxError(f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]) from error


def _connect(location: MailboxLocation) -> MailBox | MailBoxUnencrypted:
    if location.public_only:
        if location.use_ssl:
            return _PublicMailBox(location.host, location.port, timeout=TIMEOUT_SECONDS)
        return _PublicMailBoxUnencrypted(location.host, location.port, timeout=TIMEOUT_SECONDS)
    if location.use_ssl:
        return MailBox(location.host, location.port, timeout=TIMEOUT_SECONDS)
    return MailBoxUnencrypted(location.host, location.port, timeout=TIMEOUT_SECONDS)


class MailHostNotPublicError(OSError):
    pass


def connect_public(host: str, port: int, timeout: float | None) -> socket.socket:
    """Connects to the checked address itself, so DNS rebinding cannot swap it afterwards."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos or not all(is_public_ip(str(info[4][0])) for info in infos):
        raise MailHostNotPublicError(f"{host} does not resolve to a public address")
    address = infos[0][4]
    return socket.create_connection((str(address[0]), int(address[1])), timeout)


class _PublicIMAP4(imaplib.IMAP4):
    def _create_socket(self, timeout: float | None) -> socket.socket:
        return connect_public(self.host, self.port, timeout)


class _PublicIMAP4SSL(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout: float | None) -> socket.socket:
        sock = connect_public(self.host, self.port, timeout)
        wrapped: ssl.SSLSocket = self.ssl_context.wrap_socket(sock, server_hostname=self.host)
        return wrapped


class _PublicMailBox(MailBox):
    def _get_mailbox_client(self) -> imaplib.IMAP4:
        return _PublicIMAP4SSL(self._host, self._port, timeout=self._timeout)


class _PublicMailBoxUnencrypted(MailBoxUnencrypted):
    def _get_mailbox_client(self) -> imaplib.IMAP4:
        return _PublicIMAP4(self._host, self._port, timeout=self._timeout)


def _fetch_new(
    location: MailboxLocation, after_uid: int | None, uid_validity: int | None, limit: int
) -> MailboxBatch:
    socket.setdefaulttimeout(TIMEOUT_SECONDS)
    with _connect(location).login(location.username, location.password) as mailbox:
        mailbox.folder.set(location.folder, readonly=True)
        status = mailbox.folder.status(location.folder, ["UIDNEXT", "UIDVALIDITY"])
        current_validity = status["UIDVALIDITY"]
        last_existing = status["UIDNEXT"] - 1
        if after_uid is None or uid_validity != current_validity:
            return MailboxBatch(current_validity, last_existing, [])
        if last_existing <= after_uid:
            return MailboxBatch(current_validity, None, [])

        # Explicit UIDs instead of SEARCH "n:*", which always returns the last message even when it
        # is older than n; UIDs of deleted messages simply return nothing.
        window_end = min(last_existing, after_uid + MAX_UID_WINDOW)
        uids = [str(uid) for uid in range(after_uid + 1, window_end + 1)]
        messages = [
            MailMessage(
                uid=int(message.uid),
                sender=message.from_,
                subject=message.subject,
                attachments=[
                    MailAttachment(attachment.filename or None, attachment.payload)
                    for attachment in message.attachments
                    if attachment.content_disposition != "inline"
                ],
            )
            for message in mailbox.fetch(uid_list=uids, mark_seen=False, bulk=False, limit=limit)
            if message.uid is not None
        ]
        if not messages:
            return MailboxBatch(current_validity, window_end, [])
        return MailboxBatch(current_validity, None, messages)
