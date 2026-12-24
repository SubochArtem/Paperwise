from typing import Protocol

from app.shared.mail import MailboxBatch, MailboxLocation


class FileStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


class MailboxClient(Protocol):
    async def fetch_new(
        self,
        location: MailboxLocation,
        *,
        after_uid: int | None,
        uid_validity: int | None,
        limit: int,
    ) -> MailboxBatch:
        """Reads the folder read-only: returns up to `limit` messages with UID > `after_uid`."""
        ...
