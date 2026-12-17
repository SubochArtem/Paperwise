from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.domain import Outcome, stp_rate
from app.modules.analytics.models import DocumentMetric
from app.modules.documents import public as documents
from app.modules.identity.public import CurrentUserDep, owner_scope, sees_all_data
from app.modules.validation import public as validation
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["analytics"])

TOP_ISSUES = 10


class Totals(BaseModel):
    finished: int
    approved: int
    auto_approved: int
    rejected: int
    stp_rate: float | None
    avg_corrections: float | None
    cost_total: Decimal | None
    cost_avg: Decimal | None
    median_seconds_auto: float | None
    median_seconds_reviewed: float | None


class DayVolume(BaseModel):
    date: date
    auto_approved: int
    reviewed: int
    rejected: int


class IssueCount(BaseModel):
    rule_code: str
    count: int


class DemoDailyUsage(BaseModel):
    limit: int
    used: int
    remaining: int
    resets_at: datetime


class AnalyticsSummary(BaseModel):
    days: int
    totals: Totals
    daily: list[DayVolume]
    top_issues: list[IssueCount]
    # Staff only: new demo documents accepted today by all demo users together.
    demo_daily: DemoDailyUsage | None


@router.get(
    "/analytics/summary",
    responses={status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Unknown time zone"}},
)
async def get_analytics_summary(
    session: SessionDep,
    user: CurrentUserDep,
    settings: SettingsDep,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    tz: str = "UTC",
) -> AnalyticsSummary:
    """Documents finished (approved or rejected) in the last `days` local days, today included.

    Covers the user's own documents: a demo user's, or the organization's for staff. LLM costs
    are shown to staff only (null for demo users), and so is `demo_daily`: the shared daily
    limit of new demo documents (UTC day).
    """
    try:
        zone = ZoneInfo(tz)
    except ZoneInfoNotFoundError, ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown time zone") from None
    today = datetime.now(zone).date()
    first_day = today - timedelta(days=days - 1)
    since = datetime.combine(first_day, datetime.min.time(), tzinfo=zone).astimezone(UTC)

    owner_id = owner_scope(user)
    show_costs = sees_all_data(user)
    in_range = (DocumentMetric.finished_at >= since) & DocumentMetric.document_id.in_(
        documents.document_ids_owned_by(owner_id)
    )
    approved = DocumentMetric.outcome == Outcome.APPROVED
    reviewed = approved & ~DocumentMetric.auto_approved
    auto = approved & DocumentMetric.auto_approved

    totals_row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(approved),
                func.count().filter(auto),
                func.avg(DocumentMetric.corrections_count).filter(reviewed),
                func.coalesce(func.sum(DocumentMetric.cost), 0),
                func.round(func.avg(DocumentMetric.cost), 6),
                func.percentile_cont(0.5).within_group(DocumentMetric.processing_ms).filter(auto),
                func.percentile_cont(0.5)
                .within_group(DocumentMetric.processing_ms)
                .filter(reviewed),
            ).where(in_range)
        )
    ).one()
    finished, approved_count, auto_count = totals_row[0], totals_row[1], totals_row[2]

    local_day = cast(func.timezone(tz, DocumentMetric.finished_at), Date)
    day_rows = await session.execute(
        select(
            local_day,
            func.count().filter(auto),
            func.count().filter(reviewed),
            func.count().filter(~approved),
        )
        .where(in_range)
        .group_by(local_day)
    )
    by_day = {row[0]: row for row in day_rows}
    daily = [
        DayVolume(
            date=day,
            auto_approved=by_day[day][1] if day in by_day else 0,
            reviewed=by_day[day][2] if day in by_day else 0,
            rejected=by_day[day][3] if day in by_day else 0,
        )
        for day in (first_day + timedelta(days=i) for i in range(days))
    ]

    return AnalyticsSummary(
        days=days,
        totals=Totals(
            finished=finished,
            approved=approved_count,
            auto_approved=auto_count,
            rejected=finished - approved_count,
            stp_rate=stp_rate(auto_count, finished),
            avg_corrections=_float(totals_row[3]),
            cost_total=totals_row[4] if show_costs else None,
            cost_avg=totals_row[5] if show_costs else None,
            median_seconds_auto=_seconds(totals_row[6]),
            median_seconds_reviewed=_seconds(totals_row[7]),
        ),
        daily=daily,
        top_issues=[
            IssueCount(rule_code=rule.rule_code, count=rule.count)
            for rule in await validation.rule_counts(session, since, TOP_ISSUES, owner_id)
        ],
        demo_daily=await _demo_daily(session, settings.demo_daily_document_limit)
        if show_costs
        else None,
    )


async def _demo_daily(session: AsyncSession, limit: int) -> DemoDailyUsage:
    used = await documents.demo_documents_accepted_today(session)
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    return DemoDailyUsage(
        limit=limit,
        used=used,
        remaining=max(0, limit - used),
        resets_at=datetime.combine(tomorrow, datetime.min.time(), tzinfo=UTC),
    )


def _float(value: Decimal | float | None) -> float | None:
    return float(value) if value is not None else None


def _seconds(milliseconds: float | None) -> float | None:
    return milliseconds / 1000 if milliseconds is not None else None
