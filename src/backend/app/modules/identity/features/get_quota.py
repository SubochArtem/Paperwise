from fastapi import APIRouter, status
from pydantic import BaseModel

from app.modules.identity.dependencies import UserModelDep
from app.modules.identity.schemas import Me
from app.shared.config import SettingsDep

router = APIRouter(tags=["identity"])


class QuotaStatus(BaseModel):
    unlimited: bool
    limit: int | None
    used: int | None
    remaining: int | None


@router.get(
    "/quota",
    responses={status.HTTP_401_UNAUTHORIZED: {"description": "Not authenticated"}},
)
async def get_quota(user: UserModelDep, settings: SettingsDep) -> QuotaStatus:
    """Documents the caller may still upload; duplicates of their own files are free."""
    quota = Me.build(user, settings.demo_document_quota).document_quota
    if quota is None:
        return QuotaStatus(unlimited=True, limit=None, used=None, remaining=None)
    return QuotaStatus(
        unlimited=False, limit=quota.limit, used=quota.used, remaining=quota.remaining
    )
