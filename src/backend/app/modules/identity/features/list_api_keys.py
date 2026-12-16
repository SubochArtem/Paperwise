from fastapi import APIRouter
from sqlalchemy import select

from app.modules.identity.dependencies import SessionUserDep
from app.modules.identity.models import ApiKey
from app.modules.identity.schemas import ApiKeyInfo
from app.shared.db import SessionDep

router = APIRouter(tags=["identity"])


@router.get("/api-keys")
async def list_api_keys(user: SessionUserDep, session: SessionDep) -> list[ApiKeyInfo]:
    keys = await session.scalars(
        select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())
    )
    return [ApiKeyInfo.model_validate(key, from_attributes=True) for key in keys]
