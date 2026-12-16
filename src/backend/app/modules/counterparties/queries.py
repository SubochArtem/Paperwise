from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties.domain import Candidate, tax_id_key
from app.modules.counterparties.models import Counterparty
from app.modules.identity.public import CurrentUser, sees_all_data


async def candidates(
    session: AsyncSession, owner_id: UUID | None, tax_id: str | None
) -> list[Candidate]:
    # The whole registry is scanned for name matches; fine for hundreds or a few thousand entries.
    registry = select(Counterparty).where(Counterparty.owner_id.is_not_distinct_from(owner_id))
    key = tax_id_key(tax_id)
    rows: list[Counterparty] = []
    if key:
        rows = list(await session.scalars(registry.where(Counterparty.tax_id_key == key)))
    if not rows:
        rows = list(await session.scalars(registry.order_by(Counterparty.id)))
    return [Candidate(c.id, c.name, c.tax_id, c.name_keys) for c in rows]


async def get_or_404(
    session: AsyncSession, user: CurrentUser, counterparty_id: UUID
) -> Counterparty:
    counterparty = await session.get(Counterparty, counterparty_id)
    if counterparty is None or not visible_to(user, counterparty):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Counterparty not found")
    return counterparty


async def ensure_tax_id_free(
    session: AsyncSession, owner_id: UUID | None, tax_id: str | None, exclude: UUID | None = None
) -> None:
    key = tax_id_key(tax_id)
    if key is None:
        return
    query = select(Counterparty.id).where(
        Counterparty.owner_id.is_not_distinct_from(owner_id), Counterparty.tax_id_key == key
    )
    if exclude is not None:
        query = query.where(Counterparty.id != exclude)
    if await session.scalar(query.limit(1)) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A counterparty with this tax ID already exists"
        )


def visible_to(user: CurrentUser, counterparty: Counterparty) -> bool:
    return sees_all_data(user) or counterparty.owner_id == user.id
