from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any, ClassVar

import pytest
from arq import Retry, Worker
from arq.connections import RedisSettings, create_pool
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.contracts.events import ContractAnalyzed
from app.modules.documents.events import DocumentDeleted, DocumentReceived
from app.modules.documents.tests.fakes import InMemoryFileStorage
from app.modules.export.events import ExportCompleted, ExportFailed, ExportRequested
from app.modules.export.tests.fakes import FakeWebhookClient
from app.modules.extraction.events import ExtractionCompleted, ExtractionFailed, ExtractionStarted
from app.modules.extraction.tests.fakes import FakeLLMProvider
from app.modules.review.events import DocumentApproved, DocumentRejected, ReviewRequired
from app.modules.validation.events import ValidationCompleted
from app.shared.config import Settings
from app.shared.db import create_session_factory
from app.shared.events import Consumer, Event, EventRegistry
from app.shared.outbox import OutboxMessage, ProcessedEvent, publish
from app.worker import (
    HANDLE_EVENT,
    HANDLE_EVENT_MAX_TRIES,
    build_registry,
    dispatch_outbox,
    handle_event_job,
    retry_delay,
)


class Pinged(Event):
    event_type: ClassVar[str] = "test.Pinged"


@pytest.fixture
async def committing_session_factory(
    engine: AsyncEngine,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    session_factory = create_session_factory(engine)
    yield session_factory
    async with session_factory() as session:
        await session.execute(delete(ProcessedEvent))
        await session.execute(delete(OutboxMessage))
        await session.commit()


async def test_published_event_reaches_consumer_through_redis(
    committing_session_factory: async_sessionmaker[AsyncSession], redis_url: str
) -> None:
    received: list[Pinged] = []

    async def on_pinged(_: AsyncSession, event: Pinged) -> None:
        received.append(event)

    registry = EventRegistry([Consumer("test.on_pinged", Pinged, on_pinged)])
    event = Pinged()
    async with committing_session_factory() as session:
        publish(session, event)
        await session.commit()

    redis_settings = RedisSettings.from_dsn(redis_url)
    redis = await create_pool(redis_settings)
    dispatch_ctx: dict[str, Any] = {
        "redis": redis,
        "session_factory": committing_session_factory,
        "registry": registry,
    }

    async def startup(ctx: dict[Any, Any]) -> None:
        ctx.update(session_factory=committing_session_factory, registry=registry)

    worker = Worker(
        functions=[HANDLE_EVENT],
        redis_settings=redis_settings,
        on_startup=startup,
        burst=True,
        poll_delay=0.05,
        handle_signals=False,
    )
    try:
        assert await dispatch_outbox(dispatch_ctx) == 1
        assert await dispatch_outbox(dispatch_ctx) == 0
        await worker.main()
    finally:
        await worker.close()
        await redis.aclose()

    assert received == [event]
    assert worker.jobs_complete == 1


def test_retry_delay_grows_and_is_capped() -> None:
    assert retry_delay(1) == timedelta(seconds=2)
    assert retry_delay(3) == timedelta(seconds=8)
    assert retry_delay(20) == timedelta(minutes=5)


async def test_failing_consumer_is_retried_then_gives_up(
    committing_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    gave_up: list[Exception] = []

    async def on_pinged(_: AsyncSession, __: Pinged) -> None:
        raise RuntimeError("boom")

    async def on_give_up(_: AsyncSession, __: Pinged, error: Exception) -> None:
        gave_up.append(error)

    registry = EventRegistry([Consumer("test.on_pinged", Pinged, on_pinged, on_give_up=on_give_up)])
    event = Pinged()
    async with committing_session_factory() as session:
        publish(session, event)
        await session.commit()

    def ctx(job_try: int) -> dict[str, Any]:
        return {
            "session_factory": committing_session_factory,
            "registry": registry,
            "job_try": job_try,
        }

    with pytest.raises(Retry):
        await handle_event_job(ctx(1), "test.on_pinged", str(event.event_id))
    assert gave_up == []
    with pytest.raises(RuntimeError, match="boom"):
        await handle_event_job(ctx(HANDLE_EVENT_MAX_TRIES), "test.on_pinged", str(event.event_id))
    assert [str(e) for e in gave_up] == ["boom"]


def test_registry_wires_pipeline() -> None:
    registry = build_registry(
        FakeLLMProvider(), InMemoryFileStorage(), FakeWebhookClient(), Settings(app_env="test")
    )

    def consumers(event: type[Event]) -> set[str]:
        return {c.name for c in registry.consumers_for(event.event_type)}

    assert consumers(DocumentReceived) == {"extraction.start_extraction"}
    assert consumers(ExtractionStarted) == {
        "extraction.extract_document",
        "documents.on_extraction_started",
    }
    assert consumers(ExtractionCompleted) == {
        "documents.on_extraction_completed",
        "validation.validate_document",
        "contracts.analyze_contract",
    }
    assert consumers(ExtractionFailed) == {
        "documents.on_extraction_failed",
        "notifications.on_extraction_failed",
    }
    assert consumers(ValidationCompleted) == {
        "review.route_document",
        "documents.on_validation_completed",
    }
    assert consumers(ContractAnalyzed) == {"review.route_contract"}
    assert consumers(ReviewRequired) == {
        "documents.on_review_required",
        "notifications.on_review_required",
    }
    assert consumers(DocumentApproved) == {
        "documents.on_document_approved",
        "counterparties.learn_from_approval",
        "export.queue_exports",
        "contracts.register_contract",
        "notifications.on_document_approved",
        "analytics.on_document_approved",
    }
    assert consumers(DocumentRejected) == {
        "documents.on_document_rejected",
        "notifications.on_document_rejected",
        "analytics.on_document_rejected",
    }
    assert consumers(ExportRequested) == {"export.run_export"}
    assert consumers(ExportCompleted) == {"documents.on_export_completed"}
    assert consumers(ExportFailed) == {"notifications.on_export_failed"}
    assert consumers(DocumentDeleted) == {
        "documents.delete_file",
        "extraction.purge_document",
        "validation.purge_document",
        "review.purge_document",
        "contracts.purge_document",
        "export.purge_document",
        "analytics.purge_document",
    }
    assert registry.get("export.run_export").on_give_up is not None


def test_extraction_gives_up_with_a_failure() -> None:
    registry = build_registry(
        FakeLLMProvider(), InMemoryFileStorage(), FakeWebhookClient(), Settings(app_env="test")
    )

    assert registry.get("extraction.extract_document").on_give_up is not None
