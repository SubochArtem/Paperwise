import asyncio
import contextlib
import imaplib
import re
import socket
import ssl
import threading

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
# Below the one-minute polling interval, so a stalling server cannot make runs overlap.
DEADLINE_SECONDS = 45.0
# A 20 MB attachment is ~27 MB in base64.
MAX_MESSAGE_BYTES = 30 * 1024 * 1024
MAX_BYTES_PER_POLL = 40 * 1024 * 1024
PROTOCOL_OVERHEAD_BYTES = 1024 * 1024
MAX_ERROR_LENGTH = 500
MAX_UID_WINDOW = 1000

_SIZE_ITEM = re.compile(rb"UID (\d+)|RFC822\.SIZE (\d+)")


class ImapMailboxClient:
    def __init__(
        self,
        *,
        deadline_seconds: float = DEADLINE_SECONDS,
        max_message_bytes: int = MAX_MESSAGE_BYTES,
        max_bytes_per_poll: int = MAX_BYTES_PER_POLL,
    ) -> None:
        self._limits = _Limits(deadline_seconds, max_message_bytes, max_bytes_per_poll)

    async def fetch_new(
        self,
        location: MailboxLocation,
        *,
        after_uid: int | None,
        uid_validity: int | None,
        limit: int,
    ) -> MailboxBatch:
        fetch = asyncio.to_thread(
            _fetch_new, location, after_uid, uid_validity, limit, self._limits
        )
        try:
            # The thread stops by itself at the deadline; this only bounds a thread that hangs
            # outside the socket.
            return await asyncio.wait_for(fetch, self._limits.deadline_seconds + 5)
        except TimeoutError as error:
            raise MailboxError(_deadline_message(self._limits)) from error
        except (ImapToolsError, imaplib.IMAP4.error, OSError) as error:
            raise MailboxError(f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]) from error


class _Limits:
    def __init__(
        self, deadline_seconds: float, max_message_bytes: int, max_bytes_per_poll: int
    ) -> None:
        self.deadline_seconds = deadline_seconds
        self.max_message_bytes = max_message_bytes
        self.max_bytes_per_poll = max_bytes_per_poll


def _deadline_message(limits: _Limits) -> str:
    return f"The mail server did not finish within {limits.deadline_seconds:g} s"


class MailHostNotPublicError(OSError):
    pass


class MailboxDeadlineError(OSError):
    pass


class MailboxResponseTooLargeError(imaplib.IMAP4.abort):
    pass


class _Guard:
    """Ends a connection at the deadline and stops reading once the server sent too much.

    A thread cannot be cancelled, and a server that trickles bytes under the socket timeout keeps
    every read alive; shutting the socket down from a timer makes the blocked read return.
    """

    def __init__(self, deadline_seconds: float, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self.received = 0
        self.expired = False
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._timer = threading.Timer(deadline_seconds, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def watch(self, sock: socket.socket) -> None:
        with self._lock:
            self._sock = sock
            if self.expired:
                _shutdown(sock)

    def count(self, size: int) -> None:
        self.received += size
        if self.received > self.max_bytes:
            raise MailboxResponseTooLargeError(
                f"The mail server sent more than {self.max_bytes} bytes in one poll"
            )

    def cancel(self) -> None:
        self._timer.cancel()

    def _expire(self) -> None:
        with self._lock:
            self.expired = True
            if self._sock is not None:
                _shutdown(self._sock)


def _shutdown(sock: socket.socket) -> None:
    # The plain socket method: SSLSocket.shutdown would drop the TLS state under a reader.
    with contextlib.suppress(OSError):
        socket.socket.shutdown(sock, socket.SHUT_RDWR)


def connect_public(host: str, port: int, timeout: float | None) -> socket.socket:
    """Connects to the checked address itself, so DNS rebinding cannot swap it afterwards."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos or not all(is_public_ip(str(info[4][0])) for info in infos):
        raise MailHostNotPublicError(f"{host} does not resolve to a public address")
    address = infos[0][4]
    return socket.create_connection((str(address[0]), int(address[1])), timeout)


class _GuardedIMAP4(imaplib.IMAP4):
    def __init__(
        self,
        host: str,
        port: int,
        *,
        timeout: float,
        guard: _Guard,
        public_only: bool,
        ssl_context: ssl.SSLContext | None,
    ) -> None:
        self._guard = guard
        self._public_only = public_only
        self._tls = ssl_context
        super().__init__(host, port, timeout)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        if self._public_only:
            sock = connect_public(self.host, self.port, timeout)
        else:
            sock = socket.create_connection((self.host, self.port), timeout)
        if self._tls is None:
            self._guard.watch(sock)
            return sock
        wrapped = self._tls.wrap_socket(
            sock, server_hostname=self.host, do_handshake_on_connect=False
        )
        self._guard.watch(wrapped)
        wrapped.do_handshake()
        return wrapped

    def read(self, size: int) -> bytes:
        # Counted before reading: a literal's announced size alone must not make us buffer it.
        self._guard.count(size)
        return super().read(size)

    def readline(self) -> bytes:
        line = super().readline()
        self._guard.count(len(line))
        return line


class _GuardedMailBox(MailBox):
    def __init__(self, location: MailboxLocation, guard: _Guard) -> None:
        self._location = location
        self._guard = guard
        super().__init__(location.host, location.port, timeout=TIMEOUT_SECONDS)

    def _get_mailbox_client(self) -> imaplib.IMAP4:
        return _GuardedIMAP4(
            self._location.host,
            self._location.port,
            timeout=TIMEOUT_SECONDS,
            guard=self._guard,
            public_only=self._location.public_only,
            ssl_context=ssl.create_default_context(),
        )


class _GuardedMailBoxUnencrypted(MailBoxUnencrypted):
    def __init__(self, location: MailboxLocation, guard: _Guard) -> None:
        self._location = location
        self._guard = guard
        super().__init__(location.host, location.port, timeout=TIMEOUT_SECONDS)

    def _get_mailbox_client(self) -> imaplib.IMAP4:
        return _GuardedIMAP4(
            self._location.host,
            self._location.port,
            timeout=TIMEOUT_SECONDS,
            guard=self._guard,
            public_only=self._location.public_only,
            ssl_context=None,
        )


def _fetch_new(
    location: MailboxLocation,
    after_uid: int | None,
    uid_validity: int | None,
    limit: int,
    limits: _Limits,
) -> MailboxBatch:
    guard = _Guard(limits.deadline_seconds, limits.max_bytes_per_poll + PROTOCOL_OVERHEAD_BYTES)
    mailbox: MailBox | MailBoxUnencrypted
    try:
        if location.use_ssl:
            mailbox = _GuardedMailBox(location, guard)
        else:
            mailbox = _GuardedMailBoxUnencrypted(location, guard)
        with mailbox.login(location.username, location.password) as logged_in:
            return _read_folder(
                logged_in, location, after_uid, uid_validity, limit=limit, limits=limits
            )
    except Exception as error:
        if guard.expired:
            raise MailboxDeadlineError(_deadline_message(limits)) from error
        raise
    finally:
        guard.cancel()


def _read_folder(
    mailbox: MailBox | MailBoxUnencrypted,
    location: MailboxLocation,
    after_uid: int | None,
    uid_validity: int | None,
    *,
    limit: int,
    limits: _Limits,
) -> MailboxBatch:
    mailbox.folder.set(location.folder, readonly=True)
    status = mailbox.folder.status(location.folder, ["UIDNEXT", "UIDVALIDITY"])
    current_validity = status["UIDVALIDITY"]
    last_existing = status["UIDNEXT"] - 1
    if after_uid is None or uid_validity != current_validity:
        return MailboxBatch(current_validity, last_existing, [])
    if last_existing <= after_uid:
        return MailboxBatch(current_validity, None, [])

    # An explicit range instead of SEARCH "n:*", which always returns the last message even when
    # it is older than n.
    window_end = min(last_existing, after_uid + MAX_UID_WINDOW)
    sizes = _message_sizes(mailbox, after_uid + 1, window_end)
    if not sizes:
        return MailboxBatch(current_validity, window_end, [])

    messages: list[MailMessage] = []
    spent = 0
    for uid, size in sizes:
        if len(messages) >= limit:
            break
        if size > limits.max_message_bytes:
            messages.append(
                MailMessage(uid=uid, sender="", subject="", attachments=[], oversized_bytes=size)
            )
            continue
        if spent + size > limits.max_bytes_per_poll and spent > 0:
            break
        spent += size
        messages.extend(_fetch_message(mailbox, uid))
    if not messages:
        return MailboxBatch(current_validity, sizes[-1][0], [])
    return MailboxBatch(current_validity, None, messages)


def _message_sizes(
    mailbox: MailBox | MailBoxUnencrypted, first_uid: int, last_uid: int
) -> list[tuple[int, int]]:
    status, data = mailbox.client.uid("FETCH", f"{first_uid}:{last_uid}", "(UID RFC822.SIZE)")
    if status != "OK":
        raise imaplib.IMAP4.error(f"FETCH sizes failed: {data!r}"[:MAX_ERROR_LENGTH])
    sizes: dict[int, int] = {}
    for item in data:
        line = item[0] if isinstance(item, tuple) else item
        if not isinstance(line, bytes):
            continue
        uid = size = None
        for match in _SIZE_ITEM.finditer(line):
            if match.group(1) is not None:
                uid = int(match.group(1))
            else:
                size = int(match.group(2))
        if uid is not None and size is not None and first_uid <= uid <= last_uid:
            sizes[uid] = size
    return sorted(sizes.items())


def _fetch_message(mailbox: MailBox | MailBoxUnencrypted, uid: int) -> list[MailMessage]:
    return [
        MailMessage(
            uid=uid,
            sender=message.from_,
            subject=message.subject,
            attachments=[
                MailAttachment(attachment.filename or None, attachment.payload)
                for attachment in message.attachments
                if attachment.content_disposition != "inline"
            ],
        )
        for message in mailbox.fetch(uid_list=[str(uid)], mark_seen=False, bulk=False)
        if message.uid is not None
    ]
