from contextlib import AsyncExitStack
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from arq import Retry, cron, func
from arq.connections import ArqRedis, RedisSettings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.deepseek import open_deepseek_provider
from app.infrastructure.google_sheets import open_google_sheets_client
from app.infrastructure.imap import ImapMailboxClient
from app.infrastructure.s3 import open_s3_storage
from app.infrastructure.telegram import open_telegram_sender
from app.infrastructure.webhook import open_webhook_client
from app.modules.analytics.features import purge_document as analytics_purge
from app.modules.analytics.features import record_metrics as analytics
from app.modules.contracts.events import ContractAnalyzed, ContractExpiring
from app.modules.contracts.features import purge_document as contracts_purge
from app.modules.contracts.features.analyze_contract import analyze_contract
from app.modules.contracts.features.register_contract import register_contract
from app.modules.contracts.features.remind_expiring import remind_expiring
from app.modules.counterparties.features.learn_from_approval import learn_from_approval
from app.modules.documents.events import DocumentDeleted, DocumentReceived
from app.modules.documents.features.delete_document import DeleteFile
from app.modules.documents.features.poll_mailboxes import PollMailboxes
from app.modules.documents.features.track_export import on_export_completed
from app.modules.documents.features.track_extraction import (
    on_extraction_completed,
    on_extraction_failed,
    on_extraction_started,
)
from app.modules.documents.features.track_review import (
    on_document_approved,
    on_document_rejected,
    on_review_required,
)
from app.modules.documents.features.track_validation import on_validation_completed
from app.modules.documents.ports import FileStorage
from app.modules.export.events import ExportCompleted, ExportFailed, ExportRequested
from app.modules.export.features import purge_document as export_purge
from app.modules.export.features.queue_exports import queue_exports
from app.modules.export.features.run_export import RunExport
from app.modules.export.ports import SheetsClient, WebhookClient
from app.modules.extraction.events import ExtractionCompleted, ExtractionFailed, ExtractionStarted
from app.modules.extraction.features import purge_document as extraction_purge
from app.modules.extraction.features.extract_document import ExtractDocument
from app.modules.extraction.features.start_extraction import start_extraction
from app.modules.extraction.ports import LLMProvider
from app.modules.notifications.features.notify import Notify
from app.modules.notifications.ports import TelegramSender
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired
from app.modules.review.features import purge_document as review_purge
from app.modules.review.features.route_document import route_contract, route_document
from app.modules.validation.events import ValidationCompleted
from app.modules.validation.features import purge_document as validation_purge
from app.modules.validation.features.validate_document import ValidateDocument
from app.shared.config import Settings, get_settings
from app.shared.db import create_engine, create_session_factory
from app.shared.events import Consumer, EventRegistry
from app.shared.logging import configure_logging
from app.shared.monitoring import init_error_tracking
from app.shared.outbox import dispatch_pending, give_up_event, handle_event, purge_processed
from app.supplier_examples import ApprovedSupplierExamples

logger = structlog.get_logger(__name__)

HANDLE_EVENT_MAX_TRIES = 8
MAX_RETRY_DELAY = timedelta(minutes=5)


def build_registry(
    llm: LLMProvider,
    storage: FileStorage,
    webhook: WebhookClient,
    settings: Settings,
    *,
    sheets: SheetsClient | None = None,
    telegram: TelegramSender | None = None,
) -> EventRegistry:
    extract_document = ExtractDocument(llm, storage, settings, ApprovedSupplierExamples())
    run_export = RunExport(webhook, sheets)
    notify = Notify(telegram, settings.app_base_url)
    return EventRegistry(
        [
            Consumer("extraction.start_extraction", DocumentReceived, start_extraction),
            Consumer(
                "extraction.extract_document",
                ExtractionStarted,
                extract_document,
                on_give_up=extract_document.give_up,
            ),
            Consumer("documents.on_extraction_started", ExtractionStarted, on_extraction_started),
            Consumer(
                "documents.on_extraction_completed", ExtractionCompleted, on_extraction_completed
            ),
            Consumer("documents.on_extraction_failed", ExtractionFailed, on_extraction_failed),
            Consumer(
                "validation.validate_document",
                ExtractionCompleted,
                ValidateDocument(settings.auto_approve_max_amount),
            ),
            Consumer("review.route_document", ValidationCompleted, route_document),
            Consumer(
                "documents.on_validation_completed", ValidationCompleted, on_validation_completed
            ),
            Consumer("contracts.analyze_contract", ExtractionCompleted, analyze_contract),
            Consumer("review.route_contract", ContractAnalyzed, route_contract),
            Consumer("contracts.register_contract", DocumentApproved, register_contract),
            Consumer("documents.on_review_required", ReviewRequired, on_review_required),
            Consumer("documents.on_document_approved", DocumentApproved, on_document_approved),
            Consumer("documents.on_document_rejected", DocumentRejected, on_document_rejected),
            Consumer("counterparties.learn_from_approval", DocumentApproved, learn_from_approval),
            Consumer("export.queue_exports", DocumentApproved, queue_exports),
            Consumer(
                "export.run_export", ExportRequested, run_export, on_give_up=run_export.give_up
            ),
            Consumer("documents.on_export_completed", ExportCompleted, on_export_completed),
            Consumer("notifications.on_review_required", ReviewRequired, notify.on_review_required),
            Consumer(
                "notifications.on_extraction_failed", ExtractionFailed, notify.on_extraction_failed
            ),
            Consumer("notifications.on_export_failed", ExportFailed, notify.on_export_failed),
            Consumer(
                "notifications.on_document_approved", DocumentApproved, notify.on_document_approved
            ),
            Consumer(
                "analytics.on_document_approved", DocumentApproved, analytics.on_document_approved
            ),
            Consumer(
                "analytics.on_document_rejected", DocumentRejected, analytics.on_document_rejected
            ),
            Consumer(
                "notifications.on_document_rejected", DocumentRejected, notify.on_document_rejected
            ),
            Consumer(
                "notifications.on_contract_expiring", ContractExpiring, notify.on_contract_expiring
            ),
            Consumer("documents.delete_file", DocumentDeleted, DeleteFile(storage)),
            Consumer("extraction.purge_document", DocumentDeleted, extraction_purge.purge_document),
            Consumer("validation.purge_document", DocumentDeleted, validation_purge.purge_document),
            Consumer("review.purge_document", DocumentDeleted, review_purge.purge_document),
            Consumer("contracts.purge_document", DocumentDeleted, contracts_purge.purge_document),
            Consumer("export.purge_document", DocumentDeleted, export_purge.purge_document),
            Consumer("analytics.purge_document", DocumentDeleted, analytics_purge.purge_document),
        ]
    )


def retry_delay(job_try: int) -> timedelta:
    return min(timedelta(seconds=2**job_try), MAX_RETRY_DELAY)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings)
    init_error_tracking(settings, "worker")
    stack = AsyncExitStack()
    ctx["resources"] = stack
    llm = await stack.enter_async_context(open_deepseek_provider(settings))
    storage = await stack.enter_async_context(open_s3_storage(settings))
    webhook = await stack.enter_async_context(
        open_webhook_client(allow_private=settings.webhook_allow_private_networks)
    )
    sheets = None
    if settings.google_service_account_file is not None:
        key_file = settings.google_service_account_file
        sheets = await stack.enter_async_context(open_google_sheets_client(key_file))
    telegram = None
    if settings.telegram_bot_token is not None:
        token = settings.telegram_bot_token.get_secret_value()
        telegram = await stack.enter_async_context(open_telegram_sender(token))
    engine = create_engine(settings.database_url)
    stack.push_async_callback(engine.dispose)
    ctx["session_factory"] = create_session_factory(engine)
    ctx["poll_mailboxes"] = PollMailboxes(
        ctx["session_factory"], ImapMailboxClient(), storage, settings
    )
    ctx["registry"] = build_registry(
        llm, storage, webhook, settings, sheets=sheets, telegram=telegram
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["resources"].aclose()


async def dispatch_outbox(ctx: dict[str, Any]) -> int:
    redis: ArqRedis = ctx["redis"]
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]

    async def enqueue(consumer: str, event_id: UUID) -> None:
        # A deterministic job id makes arq drop duplicates if a dispatch is repeated.
        await redis.enqueue_job(
            "handle_event", consumer, str(event_id), _job_id=f"event:{event_id}:{consumer}"
        )

    async with session_factory() as session:
        return await dispatch_pending(session, ctx["registry"], enqueue)


async def purge_outbox(ctx: dict[str, Any]) -> int:
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    retention = timedelta(days=get_settings().outbox_retention_days)
    async with session_factory() as session:
        purged = await purge_processed(session, retention)
    logger.info("outbox_purged", messages=purged)
    return purged


async def remind_contracts_job(ctx: dict[str, Any]) -> int:
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    async with session_factory() as session:
        return await remind_expiring(session, datetime.now(UTC).date())


async def poll_mailboxes_job(ctx: dict[str, Any]) -> int:
    return int(await ctx["poll_mailboxes"]())


async def handle_event_job(ctx: dict[str, Any], consumer: str, event_id: str) -> bool:
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    job_try: int = ctx["job_try"]
    log = logger.bind(consumer=consumer, event_id=event_id, job_try=job_try)
    try:
        async with session_factory() as session:
            return await handle_event(session, ctx["registry"], consumer, UUID(event_id))
    except Exception as exc:
        if job_try >= HANDLE_EVENT_MAX_TRIES:
            log.exception("event_consumer_gave_up")
            await _give_up(session_factory, ctx["registry"], consumer, UUID(event_id), exc)
            raise
        log.warning("event_consumer_failed", error=repr(exc))
        raise Retry(defer=retry_delay(job_try)) from exc


async def _give_up(
    session_factory: async_sessionmaker[AsyncSession],
    registry: EventRegistry,
    consumer: str,
    event_id: UUID,
    error: Exception,
) -> None:
    try:
        async with session_factory() as session:
            await give_up_event(session, registry, consumer, event_id, error)
    except Exception:
        logger.exception("event_give_up_failed", consumer=consumer, event_id=str(event_id))


HANDLE_EVENT = func(handle_event_job, name="handle_event", max_tries=HANDLE_EVENT_MAX_TRIES)


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    functions = (HANDLE_EVENT,)
    cron_jobs = (
        cron(dispatch_outbox, second=set(range(60)), run_at_startup=True),
        cron(poll_mailboxes_job, second=0, run_at_startup=False),
        cron(purge_outbox, hour=3, minute=0, second=0, run_at_startup=False),
        # 06:00 UTC is morning in Europe; reminders are idempotent, so restarts may run it too.
        cron(remind_contracts_job, hour=6, minute=0, second=0, run_at_startup=True),
    )
    on_startup = startup
    on_shutdown = shutdown
