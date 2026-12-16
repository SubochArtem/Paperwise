from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties.domain import (
    CounterpartyMatch,
    MatchMethod,
    match_counterparty,
    name_key,
    tax_id_key,
)
from app.modules.counterparties.models import Counterparty
from app.modules.counterparties.queries import candidates, visible_to
from app.modules.identity.public import CurrentUser

__all__ = [
    "CounterpartyMatch",
    "MatchMethod",
    "get_names",
    "is_visible",
    "match",
    "name_key",
    "tax_id_key",
]


async def match(
    session: AsyncSession, owner_id: UUID | None, name: str | None, tax_id: str | None
) -> CounterpartyMatch | None:
    """Matches against one owner's registry (None: the organization's)."""
    return match_counterparty(name, tax_id, await candidates(session, owner_id, tax_id))


async def get_names(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, str]:
    if not ids:
        return {}
    rows = await session.execute(
        select(Counterparty.id, Counterparty.name).where(Counterparty.id.in_(ids))
    )
    return {counterparty_id: name for counterparty_id, name in rows}


async def is_visible(session: AsyncSession, user: CurrentUser, counterparty_id: UUID) -> bool:
    counterparty = await session.get(Counterparty, counterparty_id)
    return counterparty is not None and visible_to(user, counterparty)
