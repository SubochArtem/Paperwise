"""Telegram bot process: links chats to users and takes in documents (long polling)."""

import asyncio
from contextlib import AsyncExitStack
from datetime import UTC, datetime

import structlog
from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Document, Message, PhotoSize
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.s3 import open_s3_storage
from app.infrastructure.telegram import create_bot
from app.modules.documents.public import FileStorage
from app.modules.notifications.domain import language_from_code
from app.modules.notifications.features.link_chat import find_active_link, link_chat
from app.modules.notifications.features.receive_from_telegram import receive_from_telegram
from app.modules.notifications.messages import Texts, render, texts
from app.shared.config import Settings, get_settings
from app.shared.db import create_engine, create_session_factory
from app.shared.logging import configure_logging
from app.shared.monitoring import init_error_tracking

logger = structlog.get_logger(__name__)

PHOTO_FILENAME = "photo.jpg"


def build_router(
    session_factory: async_sessionmaker[AsyncSession], storage: FileStorage, settings: Settings
) -> Router:
    router = Router()
    router.message.filter(F.chat.type == "private")

    @router.message(CommandStart(deep_link=True))
    async def start_with_code(message: Message, command: CommandObject) -> None:
        user = message.from_user
        t = texts(language_from_code(user.language_code if user else None))
        async with session_factory() as session:
            linked = await link_chat(
                session,
                command.args or "",
                chat_id=message.chat.id,
                username=user.username if user else None,
                language_code=user.language_code if user else None,
                now=datetime.now(UTC),
            )
        await message.answer(t.linked if linked else t.link_invalid)

    @router.message(F.document | F.photo)
    async def receive_file(message: Message, bot: Bot) -> None:
        async with session_factory() as session:
            link = await find_active_link(session, message.chat.id)
            if link is None:
                await message.answer(_texts_for(message).not_linked)
                return
            t = texts(link.language)
            file: Document | PhotoSize = message.document or max(
                message.photo or [], key=lambda photo: photo.width * photo.height
            )
            filename = message.document.file_name if message.document else PHOTO_FILENAME
            if file.file_size is not None and file.file_size > settings.max_upload_bytes:
                limit_mb = settings.max_upload_bytes // (1024 * 1024)
                await message.reply(render(t.too_large, limit_mb=limit_mb))
                return
            try:
                downloaded = await bot.download(file)
            except (TelegramAPIError, TelegramNetworkError) as error:
                logger.warning("telegram_download_failed", error=repr(error))
                await message.reply(t.download_failed)
                return
            if downloaded is None:
                await message.reply(t.download_failed)
                return
            reply = await receive_from_telegram(
                session,
                storage,
                link,
                downloaded.read(),
                filename=filename,
                message_id=message.message_id,
                settings=settings,
            )
        await message.reply(reply)

    @router.message()
    async def help_message(message: Message) -> None:
        async with session_factory() as session:
            link = await find_active_link(session, message.chat.id)
        t = texts(link.language) if link else _texts_for(message)
        await message.answer(t.help if link else t.not_linked)

    return router


def _texts_for(message: Message) -> Texts:
    user = message.from_user
    return texts(language_from_code(user.language_code if user else None))


async def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    init_error_tracking(settings, "bot")
    if settings.telegram_bot_token is None:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    async with AsyncExitStack() as stack:
        storage = await stack.enter_async_context(open_s3_storage(settings))
        engine = create_engine(settings.database_url)
        stack.push_async_callback(engine.dispose)
        bot = create_bot(settings.telegram_bot_token.get_secret_value())
        stack.push_async_callback(bot.session.close)
        dispatcher = Dispatcher()
        dispatcher.include_router(build_router(create_session_factory(engine), storage, settings))
        logger.info("telegram_bot_started")
        await dispatcher.start_polling(bot, handle_signals=True)


if __name__ == "__main__":
    asyncio.run(main())
