from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from app.counterparty_access import RegistryCounterpartyAccess
from app.main import create_app
from app.modules.counterparties.models import Counterparty
from app.modules.identity.public import CurrentUser, Role
from app.shared.config import Settings

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.REVIEWER)
DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)


async def add_counterparty(session: AsyncSession, owner_id: UUID | None) -> UUID:
    counterparty = Counterparty(owner_id=owner_id)
    counterparty.set_identity("Acme LLC", None, [])
    session.add(counterparty)
    await session.flush()
    return counterparty.id


async def test_demo_users_see_only_their_own_registry(session: AsyncSession) -> None:
    access = RegistryCounterpartyAccess()
    organization = await add_counterparty(session, None)
    own = await add_counterparty(session, DEMO.id)
    foreign = await add_counterparty(session, uuid7())

    assert [await access(session, DEMO, i) for i in (organization, own, foreign)] == [
        False,
        True,
        False,
    ]
    assert [await access(session, STAFF, i) for i in (organization, own, foreign)] == [
        True,
        True,
        True,
    ]
    assert not await access(session, STAFF, uuid7())


def test_the_app_gives_review_the_registry() -> None:
    app = create_app(Settings(app_env="test"))
    assert isinstance(app.state.counterparty_access, RegistryCounterpartyAccess)
