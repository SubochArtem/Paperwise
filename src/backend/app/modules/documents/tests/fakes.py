import asyncio

from app.shared.mail import MailboxBatch, MailboxError, MailboxLocation


class InMemoryFileStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    async def get(self, key: str) -> bytes:
        return self.objects[key][0]

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)


class FakeMailboxClient:
    def __init__(self) -> None:
        self.batch: MailboxBatch | None = None
        self.error: MailboxError | None = None
        self.calls: list[tuple[int | None, int | None]] = []
        self.locations: list[MailboxLocation] = []
        self.hold: asyncio.Event | None = None
        self.entered = asyncio.Event()

    async def fetch_new(
        self,
        location: MailboxLocation,
        *,
        after_uid: int | None,
        uid_validity: int | None,
        limit: int,
    ) -> MailboxBatch:
        self.calls.append((after_uid, uid_validity))
        self.locations.append(location)
        self.entered.set()
        if self.hold is not None:
            await self.hold.wait()
        if self.error is not None:
            raise self.error
        assert self.batch is not None
        return self.batch
