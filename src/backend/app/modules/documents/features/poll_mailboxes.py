import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents import domain
from app.modules.documents.domain import DocumentSource
from app.modules.documents.features.upload_document import (
    DemoDailyLimitError,
    EmptyFileError,
    IntakeResult,
    UnsupportedFileTypeError,
    receive_document,
    receive_user_document,
)
from app.modules.documents.models import Mailbox
from app.modules.documents.ports import FileStorage, MailboxClient
from app.modules.identity.public import CurrentUser, DocumentQuotaExceededError, get_active_user
from app.shared.config import Settings
from app.shared.mail import MailAttachment, MailboxError, MailboxLocation, MailMessage

logger = structlog.get_logger(__name__)

MESSAGES_PER_POLL = 20
CONCURRENT_POLLS = 3
QUOTA_USED_UP = "Document quota is used up; new mail is not taken in"
DAILY_LIMIT_REACHED = "Demo daily limit is reached; mail will be taken in tomorrow"


class _IntakePausedError(Exception):
    """A demo limit stops the poll; the position stays before the message, which is read again."""

    def __init__(self, reason: str, received: int = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.received = received


class PollMailboxes:
    def __init__(
        self,
        session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
        client: MailboxClient,
        storage: FileStorage,
        settings: Settings,
        *,
        concurrency: int = CONCURRENT_POLLS,
    ) -> None:
        self._session_factory = session_factory
        self._client = client
        self._storage = storage
        self._settings = settings
        self._running = asyncio.Lock()
        self._slots = asyncio.Semaphore(concurrency)

    async def __call__(self) -> int:
        """Polls every enabled mailbox once; returns the number of new documents."""
        if self._running.locked():
            logger.info("mailbox_poll_still_running")
            return 0
        async with self._running:
            async with self._session_factory() as session:
                ids = list(await session.scalars(select(Mailbox.id).where(Mailbox.enabled)))
            # Concurrent, so one slow mail server holds up only its own mailbox.
            results = await asyncio.gather(
                *(self._poll_one(mailbox_id) for mailbox_id in ids), return_exceptions=True
            )
        received = 0
        for mailbox_id, result in zip(ids, results, strict=True):
            if isinstance(result, BaseException):
                logger.error(
                    "mailbox_poll_task_failed", mailbox_id=str(mailbox_id), exc_info=result
                )
            else:
                received += result
        return received

    async def _poll_one(self, mailbox_id: UUID) -> int:
        async with self._slots, self._session_factory() as session:
            mailbox = await session.get(Mailbox, mailbox_id)
            if mailbox is None or not mailbox.enabled:
                return 0
            return await self._poll(session, mailbox)

    async def _poll(self, session: AsyncSession, mailbox: Mailbox) -> int:
        log = logger.bind(mailbox_id=str(mailbox.id))
        received = 0
        owner: CurrentUser | None = None
        if mailbox.owner_id is not None:
            owner = await get_active_user(session, mailbox.owner_id)
            if owner is None:
                log.info("mailbox_owner_inactive")
                return 0
        try:
            received = await self._fetch_and_store(session, mailbox, owner)
        except _IntakePausedError as pause:
            await session.rollback()
            received = pause.received
            mailbox.last_error = pause.reason
            log.info("mailbox_intake_paused", reason=pause.reason)
        except MailboxError as error:
            mailbox.last_error = str(error)
            log.warning("mailbox_poll_failed", error=str(error))
        except Exception as error:
            # Storage or database trouble: keep the position, the messages are read again.
            await session.rollback()
            mailbox.last_error = f"{type(error).__name__}: {error}"[:1000]
            log.exception("mailbox_poll_crashed")
        else:
            mailbox.last_error = None
        mailbox.last_polled_at = datetime.now(UTC)
        await session.commit()
        return received

    async def _fetch_and_store(
        self, session: AsyncSession, mailbox: Mailbox, owner: CurrentUser | None
    ) -> int:
        location = MailboxLocation(
            host=mailbox.host,
            port=mailbox.port,
            use_ssl=mailbox.use_ssl,
            username=mailbox.username,
            password=mailbox.password,
            folder=mailbox.folder,
            public_only=owner is not None,
        )
        batch = await self._client.fetch_new(
            location,
            after_uid=mailbox.last_uid,
            uid_validity=mailbox.uid_validity,
            limit=MESSAGES_PER_POLL,
        )
        if batch.reset_to_uid is not None:
            mailbox.uid_validity = batch.uid_validity
            mailbox.last_uid = batch.reset_to_uid
            logger.info("mailbox_baseline_set", mailbox_id=str(mailbox.id), uid=batch.reset_to_uid)
            return 0

        received = 0
        for message in batch.messages:
            if message.oversized_bytes is not None:
                logger.warning(
                    "mailbox_message_too_large",
                    mailbox_id=str(mailbox.id),
                    uid=message.uid,
                    size=message.oversized_bytes,
                )
            for attachment in message.attachments:
                if len(attachment.data) > self._settings.max_upload_bytes:
                    continue
                try:
                    result = await self._receive(session, owner, message, attachment)
                except EmptyFileError, UnsupportedFileTypeError:
                    continue
                except _IntakePausedError as pause:
                    raise _IntakePausedError(pause.reason, received) from None
                received += not result.duplicate
            # receive_document commits, so the position moves together with the documents.
            mailbox.last_uid = message.uid
            await session.commit()
        return received

    async def _receive(
        self,
        session: AsyncSession,
        owner: CurrentUser | None,
        message: MailMessage,
        attachment: MailAttachment,
    ) -> IntakeResult:
        source_ref = domain.email_source_ref(message.sender, message.subject)
        if owner is None:
            return await receive_document(
                session,
                self._storage,
                attachment.data,
                filename=attachment.filename,
                source=DocumentSource.EMAIL,
                source_ref=source_ref,
            )
        try:
            return await receive_user_document(
                session,
                self._storage,
                self._settings,
                owner,
                attachment.data,
                filename=attachment.filename,
                source=DocumentSource.EMAIL,
                source_ref=source_ref,
            )
        except DocumentQuotaExceededError:
            raise _IntakePausedError(QUOTA_USED_UP) from None
        except DemoDailyLimitError:
            raise _IntakePausedError(DAILY_LIMIT_REACHED) from None
