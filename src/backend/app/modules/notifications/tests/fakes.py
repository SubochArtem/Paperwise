from dataclasses import dataclass

from app.shared.telegram import TelegramError


class InMemoryFileStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    async def get(self, key: str) -> bytes:
        return self.objects[key][0]

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)


@dataclass(frozen=True)
class SentMessage:
    chat_id: int
    text: str
    reply_to_message_id: int | None


class FakeTelegramSender:
    def __init__(self) -> None:
        self.sent: list[SentMessage] = []
        # chat id -> error raised when sending to it
        self.errors: dict[int, TelegramError] = {}

    async def send_message(
        self, chat_id: int, text: str, *, reply_to_message_id: int | None = None
    ) -> None:
        if chat_id in self.errors:
            raise self.errors[chat_id]
        self.sent.append(SentMessage(chat_id, text, reply_to_message_id))
