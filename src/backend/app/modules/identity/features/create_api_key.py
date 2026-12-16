from typing import Annotated

import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select

from app.modules.identity.dependencies import SessionUserDep
from app.modules.identity.domain import (
    MAX_API_KEYS_PER_USER,
    api_key_hint,
    generate_api_key,
    hash_api_key,
)
from app.modules.identity.models import ApiKey, User
from app.modules.identity.schemas import ApiKeyInfo
from app.shared.db import SessionDep

router = APIRouter(tags=["identity"])
logger = structlog.get_logger(__name__)


class CreateApiKeyRequest(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class CreatedApiKey(ApiKeyInfo):
    # Returned only once, at creation.
    key: str


@router.post(
    "/api-keys",
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_409_CONFLICT: {"description": "Too many API keys"}},
)
async def create_api_key(
    body: CreateApiKeyRequest, user: SessionUserDep, session: SessionDep
) -> CreatedApiKey:
    # Serializes concurrent creations by the same user, so the limit holds.
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    count = await session.scalar(
        select(func.count()).select_from(ApiKey).where(ApiKey.user_id == user.id)
    )
    if (count or 0) >= MAX_API_KEYS_PER_USER:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"At most {MAX_API_KEYS_PER_USER} API keys per user"
        )

    key = generate_api_key()
    api_key = ApiKey(
        user_id=user.id, name=body.name, hint=api_key_hint(key), key_hash=hash_api_key(key)
    )
    session.add(api_key)
    await session.commit()
    await session.refresh(api_key)
    logger.info("api_key_created", user_id=str(user.id), api_key_id=str(api_key.id))
    return CreatedApiKey(
        **ApiKeyInfo.model_validate(api_key, from_attributes=True).model_dump(), key=key
    )
