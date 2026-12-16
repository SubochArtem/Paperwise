from typing import Annotated

import structlog
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app.modules.identity.dependencies import RateLimiterDep, set_session_cookie
from app.modules.identity.domain import normalize_email
from app.modules.identity.models import User
from app.modules.identity.passwords import verify_password
from app.modules.identity.schemas import Me
from app.shared.config import SettingsDep
from app.shared.db import SessionDep

router = APIRouter(tags=["identity"])
logger = structlog.get_logger(__name__)

TOO_MANY_LOGIN_ATTEMPTS = "too_many_login_attempts"


class LoginRequest(BaseModel):
    email: Annotated[str, StringConstraints(min_length=1, max_length=320)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


@router.post(
    "/auth/login",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Wrong email or password"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Too many login attempts"},
    },
)
async def login(
    *,
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    limiter: RateLimiterDep,
) -> Me:
    email = normalize_email(body.email)
    ip = request.client.host if request.client else "unknown"
    ip_key, email_key = f"login:ip:{ip}", f"login:email:{email}"
    # Checked before the password: every check costs an argon2 hash (64 MiB, ~50 ms of CPU).
    ip_attempts = await limiter.hit(ip_key, settings.login_window_seconds)
    email_failures = await limiter.count(email_key)
    if (
        ip_attempts > settings.login_max_attempts_per_ip
        or email_failures >= settings.login_max_failures_per_email
    ):
        logger.warning("login_throttled", email=email, ip=ip)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            TOO_MANY_LOGIN_ATTEMPTS,
            headers={"Retry-After": str(settings.login_window_seconds)},
        )

    user = await session.scalar(select(User).where(User.email == email))
    password_ok = await verify_password(user.password_hash if user else None, body.password)
    if user is None or not user.is_active or not password_ok:
        await limiter.hit(email_key, settings.login_window_seconds)
        logger.info("login_failed", email=email, ip=ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")

    await limiter.reset(email_key)
    set_session_cookie(response, user.id, settings)
    logger.info("login_succeeded", user_id=str(user.id))
    return Me.build(user, settings.demo_document_quota)
