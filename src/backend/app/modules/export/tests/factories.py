import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.export.domain import JobStatus, TargetKind
from app.modules.export.models import ExportJob, ExportTarget
from app.shared.crypto import get_cipher

INVOICE: dict[str, Any] = {"number": "INV-7", "currency": "RUB", "gross_total": "1200.50"}


async def add_target(
    session: AsyncSession,
    *,
    name: str = "ERP",
    url: str = "https://erp.example.com/hook",
    secret: str | None = "s3cret",
    enabled: bool = True,
) -> ExportTarget:
    target = ExportTarget(
        name=name,
        kind=TargetKind.WEBHOOK,
        config={"url": url, "secret": get_cipher().encrypt(secret) if secret else None},
        enabled=enabled,
    )
    session.add(target)
    await session.flush()
    return target


SPREADSHEET_ID = "1O39q-pTf5B1V_PpIRw96kodz6MA17-Xz0000000000"


async def add_sheets_target(
    session: AsyncSession,
    *,
    lines_sheet: str | None = None,
    name: str = "Sheets",
    owner_id: UUID | None = None,
    spreadsheet_id: str = SPREADSHEET_ID,
) -> ExportTarget:
    target = ExportTarget(
        owner_id=owner_id,
        name=name,
        kind=TargetKind.GOOGLE_SHEETS,
        config={
            "spreadsheet_id": spreadsheet_id,
            "invoices_sheet": "Invoices",
            "lines_sheet": lines_sheet,
        },
    )
    session.add(target)
    await session.flush()
    return target


async def add_job(
    session: AsyncSession,
    document_id: UUID,
    target: ExportTarget,
    status: JobStatus = JobStatus.PENDING,
) -> ExportJob:
    job = ExportJob(document_id=document_id, target_id=target.id, status=status)
    session.add(job)
    await session.flush()
    return job


# Raw SQL: export may not import the documents or review modules' models.
async def add_approved_document(
    session: AsyncSession,
    *,
    filename: str = "invoice.pdf",
    invoice: dict[str, Any] = INVOICE,
    counterparty_id: UUID | None = None,
    approved_by: str = "system",
    approved_at: datetime | None = None,
    owner_id: UUID | None = None,
) -> UUID:
    document_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO documents.documents"
            " (id, owner_id, file_key, file_hash, filename, mime_type, size_bytes, source, status)"
            " VALUES (:id, :owner_id, :key, :hash, :filename, 'application/pdf', 1, 'upload',"
            " 'approved')"
        ),
        {
            "id": document_id,
            "owner_id": owner_id,
            "key": f"k/{document_id}",
            "hash": str(document_id),
            "filename": filename,
        },
    )
    await session.execute(
        text(
            "INSERT INTO review.approved_documents"
            " (document_id, extraction_id, data, counterparty_id, approved_by, approved_at)"
            " VALUES (:id, :extraction_id, CAST(:data AS jsonb), :counterparty_id, :approved_by,"
            " COALESCE(CAST(:approved_at AS timestamptz), now()))"
        ),
        {
            "id": document_id,
            "extraction_id": uuid7(),
            "data": json.dumps(invoice),
            "counterparty_id": counterparty_id,
            "approved_by": approved_by,
            "approved_at": approved_at,
        },
    )
    return document_id


async def add_counterparty(session: AsyncSession, name: str) -> UUID:
    counterparty_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO counterparties.counterparties (id, name, aliases, name_keys)"
            " VALUES (:id, :name, '{}', '{}')"
        ),
        {"id": counterparty_id, "name": name},
    )
    return counterparty_id
