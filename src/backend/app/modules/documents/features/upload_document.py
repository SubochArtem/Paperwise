from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated
from uuid import UUID, uuid7

import structlog
from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from sqlalchemy import ColumnElement, Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.public import spend_purchased_document
from app.modules.documents import domain
from app.modules.documents.dependencies import FileStorageDep
from app.modules.documents.domain import DocumentSource, DocumentStatus
from app.modules.documents.events import DocumentReceived
from app.modules.documents.models import DemoDailyIntake, Document, StatusHistory
from app.modules.documents.notifications import notify_status_changed
from app.modules.documents.ports import FileStorage
from app.modules.documents.schemas import DocumentSummary
from app.modules.identity.public import (
    ApiKeyRequestDep,
    CurrentUser,
    CurrentUserDep,
    DocumentQuotaExceededError,
    owner_scope,
    use_document_quota,
)
from app.shared.config import Settings, SettingsDep
from app.shared.db import SessionDep
from app.shared.outbox import publish

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["documents"])


class EmptyFileError(ValueError):
    pass


class UnsupportedFileTypeError(ValueError):
    pass


@dataclass(frozen=True)
class IntakeResult:
    document: Document
    duplicate: bool


async def receive_document(
    session: AsyncSession,
    storage: FileStorage,
    data: bytes,
    *,
    filename: str | None,
    source: DocumentSource,
    source_ref: str | None = None,
    owner_id: UUID | None = None,
    before_store: Callable[[UUID], Awaitable[None]] | None = None,
) -> IntakeResult:
    """Stores a new document, or returns the existing one if the same file was received before.

    `before_store` gets the new document's id and runs in the same transaction, only for a new
    file (e.g. to count a quota).
    """
    if not data:
        raise EmptyFileError
    mime_type = domain.detect_mime_type(data)
    if mime_type is None:
        raise UnsupportedFileTypeError

    sha256 = domain.file_hash(data)
    existing = await _find_by_hash(session, owner_id, sha256)
    if existing is not None:
        return IntakeResult(existing, duplicate=True)
    document_id = uuid7()
    if before_store is not None:
        await before_store(document_id)

    # Keys are content-addressed, so a retry or a concurrent duplicate rewrites the same object.
    key = domain.file_key(sha256)
    await lock_file_key(session, key)
    await storage.put(key, data, mime_type)

    document = Document(
        id=document_id,
        owner_id=owner_id,
        file_key=key,
        file_hash=sha256,
        filename=domain.clean_filename(filename),
        mime_type=mime_type,
        size_bytes=len(data),
        source=source,
        source_ref=source_ref,
        status=DocumentStatus.RECEIVED,
    )
    session.add(document)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await _find_by_hash(session, owner_id, sha256)
        if existing is None:
            raise
        return IntakeResult(existing, duplicate=True)

    session.add(StatusHistory(document_id=document.id, to_status=DocumentStatus.RECEIVED))
    await notify_status_changed(
        session, document.id, DocumentStatus.RECEIVED, None, owner_id=owner_id
    )
    publish(
        session,
        DocumentReceived(document_id=document.id, file_key=key, mime_type=mime_type, source=source),
    )
    await session.commit()
    await session.refresh(document)
    logger.info("document_received", document_id=str(document.id), source=source)
    return IntakeResult(document, duplicate=False)


async def _find_by_hash(
    session: AsyncSession, owner_id: UUID | None, sha256: str
) -> Document | None:
    return await session.scalar(
        select(Document).where(
            Document.owner_id.is_not_distinct_from(owner_id), Document.file_hash == sha256
        )
    )


# The two-key lock form takes int4 keys.
_FILE_KEY_LOCK_NAMESPACE = 7302


async def lock_file_key(session: AsyncSession, key: str) -> None:
    """Serializes storing a file with removing it after a deletion: owners share content-addressed
    keys, so a file is removed only when no document uses it."""
    await session.execute(
        select(func.pg_advisory_xact_lock(_FILE_KEY_LOCK_NAMESPACE, func.hashtext(key)))
    )


class DemoDailyLimitError(Exception):
    pass


# Serializes demo uploads while counting, so parallel uploads cannot overshoot the limit.
_DEMO_DAILY_LIMIT_LOCK = 7_301_202_601


def _utc_today() -> ColumnElement[date]:
    return cast(func.timezone("UTC", func.now()), Date)


async def demo_documents_accepted_today(session: AsyncSession) -> int:
    """New demo documents (all demo users together) since UTC midnight, deleted ones included."""
    accepted = await session.scalar(
        select(DemoDailyIntake.accepted).where(DemoDailyIntake.day == _utc_today())
    )
    return accepted or 0


async def _count_demo_daily_intake(session: AsyncSession, limit: int) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(_DEMO_DAILY_LIMIT_LOCK)))
    if await demo_documents_accepted_today(session) >= limit:
        raise DemoDailyLimitError
    statement = insert(DemoDailyIntake).values(day=_utc_today(), accepted=1)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[DemoDailyIntake.day],
            set_={"accepted": DemoDailyIntake.accepted + 1},
        )
    )


async def receive_user_document(
    session: AsyncSession,
    storage: FileStorage,
    settings: Settings,
    user: CurrentUser,
    data: bytes,
    *,
    filename: str | None,
    source: DocumentSource,
    source_ref: str | None = None,
) -> IntakeResult:
    """Takes in a file on behalf of a user: owned by them and counted against the demo limits.

    Over the limits a new file is charged to the user's purchased documents; with none left,
    raises DocumentQuotaExceededError or DemoDailyLimitError.
    """
    owner_id = owner_scope(user)

    async def count_quota(document_id: UUID) -> None:
        if owner_id is None:
            return
        try:
            # The savepoint undoes the daily count when the user's own quota is used up.
            async with session.begin_nested():
                await _count_demo_daily_intake(session, settings.demo_daily_document_limit)
                await use_document_quota(session, user, settings.demo_document_quota)
        except DocumentQuotaExceededError, DemoDailyLimitError:
            if not await spend_purchased_document(session, owner_id, document_id):
                raise

    return await receive_document(
        session,
        storage,
        data,
        filename=filename,
        source=source,
        source_ref=source_ref,
        owner_id=owner_id,
        before_store=count_quota,
    )


class UploadDocumentResponse(DocumentSummary):
    duplicate: bool


@router.post(
    "/documents",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {
            "model": UploadDocumentResponse,
            "description": "The same file was uploaded before; the existing document is returned",
        },
        status.HTTP_403_FORBIDDEN: {"description": "Free and purchased documents are used up"},
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "File is too large"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Demo daily limit is reached"},
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"description": "Not a PDF, PNG or JPEG"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "File is empty"},
    },
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    *,
    response: Response,
    session: SessionDep,
    storage: FileStorageDep,
    settings: SettingsDep,
    user: CurrentUserDep,
    via_api_key: ApiKeyRequestDep,
) -> UploadDocumentResponse:
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is too large")

    try:
        result = await receive_user_document(
            session,
            storage,
            settings,
            user,
            data,
            filename=file.filename,
            source=DocumentSource.API if via_api_key else DocumentSource.UPLOAD,
            source_ref=str(user.id) if via_api_key else None,
        )
    except DocumentQuotaExceededError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Document quota is used up") from None
    except DemoDailyLimitError:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Demo daily limit is reached, try tomorrow"
        ) from None
    except EmptyFileError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File is empty") from None
    except UnsupportedFileTypeError:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF, PNG and JPEG files are supported"
        ) from None

    if result.duplicate:
        response.status_code = status.HTTP_200_OK
    return UploadDocumentResponse(
        **DocumentSummary.from_model(result.document).model_dump(), duplicate=result.duplicate
    )
