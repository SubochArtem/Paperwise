from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.public import CurrentUser


class CounterpartyAccess(Protocol):
    async def __call__(
        self, session: AsyncSession, user: CurrentUser, counterparty_id: UUID
    ) -> bool:
        """Whether the registry entry exists and the user may see it."""
        ...
