from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties import public as counterparties
from app.modules.documents import public as documents
from app.modules.export.tables import (
    ApprovedRecord,
    invoices_table,
    lines_table,
    to_csv,
    to_xlsx,
)
from app.modules.identity.public import CurrentUserDep, owner_scope
from app.modules.review import public as review
from app.shared.db import SessionDep

router = APIRouter(tags=["export"])

MAX_DOWNLOAD_DOCUMENTS = 5000
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"


class DownloadFormat(StrEnum):
    XLSX = "xlsx"
    CSV = "csv"


class CsvRows(StrEnum):
    INVOICES = "invoices"
    LINES = "lines"


@router.get(
    "/exports/download",
    response_class=Response,
    responses={
        200: {
            "content": {
                XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
                "text/csv": {"schema": {"type": "string", "format": "binary"}},
            }
        }
    },
)
async def download_approved_invoices(
    session: SessionDep,
    user: CurrentUserDep,
    *,
    file_format: Annotated[DownloadFormat, Query(alias="format")] = DownloadFormat.XLSX,
    rows: CsvRows = CsvRows.INVOICES,
    approved_from: AwareDatetime | None = None,
    approved_before: AwareDatetime | None = None,
    tz: Annotated[str, Query(max_length=64)] = "UTC",
) -> Response:
    """Approved invoices, oldest first. XLSX has an invoices and a lines sheet; CSV holds the
    table chosen by `rows`. `tz` is an IANA zone for the approval timestamps in the file.
    Covers the user's own documents: a demo user's, or the organization's for staff."""
    zone = _zone(tz)
    records = await _records(session, owner_scope(user), approved_from, approved_before, zone)
    if file_format is DownloadFormat.XLSX:
        content = to_xlsx([invoices_table(records), lines_table(records)])
        media_type, name = XLSX_MEDIA_TYPE, "invoices.xlsx"
    else:
        table = invoices_table(records) if rows is CsvRows.INVOICES else lines_table(records)
        content = to_csv(table)
        media_type, name = CSV_MEDIA_TYPE, f"{rows}.csv"
    filename = f"paperwise-{datetime.now(zone):%Y%m%d-%H%M%S}-{name}"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown time zone") from error


async def _records(
    session: AsyncSession,
    owner_id: UUID | None,
    approved_from: datetime | None,
    approved_before: datetime | None,
    zone: ZoneInfo,
) -> list[ApprovedRecord]:
    approved = await review.approved_documents_between(
        session,
        approved_from,
        approved_before,
        owner_id=owner_id,
        limit=MAX_DOWNLOAD_DOCUMENTS + 1,
    )
    if len(approved) > MAX_DOWNLOAD_DOCUMENTS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"More than {MAX_DOWNLOAD_DOCUMENTS} documents; narrow the date range",
        )
    infos = await documents.get_documents(session, {item.document_id for item in approved})
    names = await counterparties.get_names(
        session, {item.counterparty_id for item in approved if item.counterparty_id}
    )
    return [
        ApprovedRecord(
            document_id=item.document_id,
            filename=info.filename if (info := infos.get(item.document_id)) else "",
            approved_at=item.approved_at.astimezone(zone),
            auto_approved=item.auto_approved,
            counterparty=names.get(item.counterparty_id) if item.counterparty_id else None,
            invoice=item.invoice,
        )
        for item in approved
    ]
