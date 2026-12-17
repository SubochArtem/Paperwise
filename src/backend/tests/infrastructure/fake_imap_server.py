import re
import socketserver
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

_COMMAND = re.compile(rb"^(\S+) (?:UID )?(\S+)(.*)$", re.IGNORECASE)


@dataclass
class ScriptedMessage:
    body: bytes
    # What the server claims in RFC822.SIZE and in the literal header; defaults to the real size.
    declared_size: int | None = None
    announced_literal: int | None = None


@dataclass
class ImapScript:
    messages: dict[int, ScriptedMessage] = field(default_factory=dict)
    uid_validity: int = 7
    trickle_greeting: bool = False
    body_fetches: list[int] = field(default_factory=list)


class _Handler(socketserver.StreamRequestHandler):
    script: ImapScript

    def handle(self) -> None:
        script = self.server.script  # type: ignore[attr-defined]
        if script.trickle_greeting:
            self._trickle()
            return
        self._send(b"* OK [CAPABILITY IMAP4rev1] ready\r\n")
        while line := self.rfile.readline():
            match = _COMMAND.match(line.rstrip(b"\r\n"))
            if match is None:
                return
            tag, command, rest = match.group(1), match.group(2).upper(), match.group(3)
            if command == b"LOGOUT":
                self._send(b"* BYE\r\n" + tag + b" OK\r\n")
                return
            self._send(self._reply(script, command, rest) + tag + b" OK done\r\n")

    def _reply(self, script: ImapScript, command: bytes, rest: bytes) -> bytes:  # noqa: PLR0911
        if command == b"CAPABILITY":
            return b"* CAPABILITY IMAP4rev1\r\n"
        if command in (b"SELECT", b"EXAMINE"):
            return b"* %d EXISTS\r\n" % len(script.messages)
        if command == b"STATUS":
            uid_next = max(script.messages, default=0) + 1
            return b'* STATUS "INBOX" (UIDNEXT %d UIDVALIDITY %d)\r\n' % (
                uid_next,
                script.uid_validity,
            )
        if command == b"FETCH" and b"BODY" not in rest:
            first, last = (int(n) for n in rest.split()[0].split(b":"))
            return b"".join(
                b"* %d FETCH (UID %d RFC822.SIZE %d)\r\n"
                % (uid, uid, m.declared_size or len(m.body))
                for uid, m in sorted(script.messages.items())
                if first <= uid <= last
            )
        if command == b"FETCH":
            uid = int(rest.split()[0])
            script.body_fetches.append(uid)
            message = script.messages[uid]
            if message.announced_literal is not None:
                self._send(b"* 1 FETCH (UID %d BODY[] {%d}\r\n" % (uid, message.announced_literal))
                self._send(message.body)
                return b""
            return b"* 1 FETCH (UID %d FLAGS () RFC822.SIZE %d BODY[] {%d}\r\n%s)\r\n" % (
                uid,
                len(message.body),
                len(message.body),
                message.body,
            )
        return b""

    def _trickle(self) -> None:
        try:
            for _ in range(100):
                self._send(b"*")
                time.sleep(0.1)
        except OSError:
            pass

    def _send(self, data: bytes) -> None:
        self.wfile.write(data)
        self.wfile.flush()


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


@contextmanager
def imap_server(script: ImapScript) -> Iterator[int]:
    server = _Server(("127.0.0.1", 0), _Handler)
    server.script = script  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
