from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import (
    BROWSER_ONLY,
    STAFF_ONLY,
    ApiKeyRequestDep,
    CurrentUserDep,
    SessionCurrentUserDep,
    current_user,
    require_staff,
)
from app.modules.identity.domain import Role, has_document_quota
from app.modules.identity.models import User
from app.modules.identity.schemas import CurrentUser, DocumentQuota

__all__ = [
    "BROWSER_ONLY",
    "STAFF_ONLY",
    "ApiKeyRequestDep",
    "CurrentUser",
    "CurrentUserDep",
    "DocumentQuota",
    "DocumentQuotaExceededError",
    "Role",
    "SessionCurrentUserDep",
    "active_staff_ids",
    "active_user_ids",
    "current_user",
    "free_document_quota",
    "get_active_user",
    "owner_scope",
    "require_staff",
    "sees_all_data",
    "use_document_quota",
]


class DocumentQuotaExceededError(Exception):
    pass


def owner_scope(user: CurrentUser) -> UUID | None:
    """Owner of the data the user creates: a demo user owns theirs, staff share the
    organization's data, which has no owner (None)."""
    return user.id if user.role == Role.DEMO else None


def sees_all_data(user: CurrentUser) -> bool:
    return user.role != Role.DEMO


async def active_user_ids(session: AsyncSession, ids: Collection[UUID]) -> set[UUID]:
    if not ids:
        return set()
    found = await session.scalars(select(User.id).where(User.id.in_(ids), User.is_active))
    return set(found)


async def get_active_user(session: AsyncSession, user_id: UUID) -> CurrentUser | None:
    user = await session.get(User, user_id)
    return CurrentUser.from_model(user) if user is not None and user.is_active else None


async def active_staff_ids(session: AsyncSession, ids: Collection[UUID]) -> set[UUID]:
    if not ids:
        return set()
    found = await session.scalars(
        select(User.id).where(User.id.in_(ids), User.is_active, User.role != Role.DEMO)
    )
    return set(found)


async def free_document_quota(
    session: AsyncSession, user: CurrentUser, limit: int
) -> DocumentQuota | None:
    """The free allowance of a limited user; None for users without a limit."""
    if not has_document_quota(user.role):
        return None
    return DocumentQuota.build(await session.get_one(User, user.id), limit)


async def use_document_quota(session: AsyncSession, user: CurrentUser, limit: int) -> None:
    """Counts a new document of a limited user; raises DocumentQuotaExceededError at the limit.

    Does not commit: the count is kept only if the caller commits the new document with it.
    """
    if not has_document_quota(user.role):
        return
    counted = await session.scalar(
        update(User)
        .where(User.id == user.id, User.documents_uploaded < limit)
        .values(documents_uploaded=User.documents_uploaded + 1)
        .returning(User.id)
    )
    if counted is None:
        raise DocumentQuotaExceededError
