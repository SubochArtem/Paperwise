from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete

from app.modules.identity.dependencies import SessionUserDep
from app.modules.identity.models import ApiKey
from app.shared.db import SessionDep

router = APIRouter(tags=["identity"])
logger = structlog.get_logger(__name__)


@router.delete(
    "/api-keys/{api_key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_404_NOT_FOUND: {"description": "API key not found"}},
)
async def revoke_api_key(api_key_id: UUID, user: SessionUserDep, session: SessionDep) -> None:
    deleted = await session.scalar(
        delete(ApiKey)
        .where(ApiKey.id == api_key_id, ApiKey.user_id == user.id)
        .returning(ApiKey.id)
    )
    if deleted is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    await session.commit()
    logger.info("api_key_revoked", user_id=str(user.id), api_key_id=str(api_key_id))
