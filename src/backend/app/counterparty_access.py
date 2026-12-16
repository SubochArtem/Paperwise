from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.counterparties import public as counterparties
from app.modules.identity.public import CurrentUser


class RegistryCounterpartyAccess:
    """Gives review the counterparties registry (they cannot call each other directly)."""

    async def __call__(
        self, session: AsyncSession, user: CurrentUser, counterparty_id: UUID
    ) -> bool:
        return await counterparties.is_visible(session, user, counterparty_id)
