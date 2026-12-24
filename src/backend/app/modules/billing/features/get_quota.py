from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.billing.public import purchased_documents
from app.modules.identity.public import CurrentUserDep, free_document_quota
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["billing"])


class QuotaStatus(BaseModel):
    unlimited: bool
    # The free allowance.
    limit: int | None
    used: int | None
    # Purchased documents left.
    purchased: int | None
    # Free and purchased together.
    remaining: int | None


@router.get("/quota")
async def get_quota(
    user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> QuotaStatus:
    """Documents the caller may still upload; duplicates of their own files are free."""
    free = await free_document_quota(session, user, settings.demo_document_quota)
    if free is None:
        return QuotaStatus(unlimited=True, limit=None, used=None, purchased=None, remaining=None)
    purchased = await purchased_documents(session, user.id)
    return QuotaStatus(
        unlimited=False,
        limit=free.limit,
        used=free.used,
        purchased=purchased,
        remaining=free.remaining + purchased,
    )
