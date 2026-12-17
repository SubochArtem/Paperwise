import secrets
from typing import Annotated

import structlog
from fastapi import APIRouter, Cookie, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import GoogleSignInDep, set_session_cookie
from app.modules.identity.domain import Role, normalize_email, safe_redirect
from app.modules.identity.models import User
from app.shared.config import GOOGLE_CALLBACK_PATH, Settings, SettingsDep
from app.shared.db import SessionDep
from app.shared.google_sign_in import GoogleIdentity, GoogleSignInError

router = APIRouter(tags=["identity"])
logger = structlog.get_logger(__name__)

STATE_COOKIE = "paperwise_oauth_state"
STATE_COOKIE_PATH = GOOGLE_CALLBACK_PATH
STATE_TTL_SECONDS = 600
FAILURE_REDIRECT = "/login?error=google"
PASSWORD_ACCOUNT_REDIRECT = "/login?error=google_password"


class SignInError(Exception):
    redirect = FAILURE_REDIRECT


class PasswordAccountError(SignInError):
    redirect = PASSWORD_ACCOUNT_REDIRECT


class AuthOptions(BaseModel):
    google: bool


@router.get("/auth/options")
async def get_auth_options(google: GoogleSignInDep) -> AuthOptions:
    return AuthOptions(google=google is not None)


@router.get(
    "/auth/google/login",
    response_class=RedirectResponse,
    status_code=status.HTTP_302_FOUND,
    responses={status.HTTP_404_NOT_FOUND: {"description": "Google sign-in is not configured"}},
)
async def google_login(
    google: GoogleSignInDep,
    settings: SettingsDep,
    redirect: Annotated[str | None, Query(max_length=2000)] = None,
) -> RedirectResponse:
    if google is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Google sign-in is not configured")
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(
        google.authorization_url(state=state, redirect_uri=settings.google_callback_url),
        status_code=status.HTTP_302_FOUND,
    )
    # The state is a token_urlsafe string, so the first ":" separates it from the target path.
    response.set_cookie(
        STATE_COOKIE,
        f"{state}:{safe_redirect(redirect)}",
        max_age=STATE_TTL_SECONDS,
        path=STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )
    return response


@router.get(
    "/auth/google/callback",
    response_class=RedirectResponse,
    status_code=status.HTTP_302_FOUND,
    include_in_schema=False,
)
async def google_callback(
    *,
    google: GoogleSignInDep,
    session: SessionDep,
    settings: SettingsDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    state_cookie: Annotated[str | None, Cookie(alias=STATE_COOKIE)] = None,
) -> RedirectResponse:
    expected_state, _, target = (state_cookie or "").partition(":")
    try:
        if google is None:
            raise SignInError("not configured")
        if error:
            raise SignInError(f"google returned {error}")
        if not code or not state or not expected_state:
            raise SignInError("missing code or state")
        if not secrets.compare_digest(state, expected_state):
            raise SignInError("state mismatch")
        identity = await google.exchange_code(code=code, redirect_uri=settings.google_callback_url)
        user = await _find_or_create_user(session, identity)
    except (SignInError, GoogleSignInError) as failure:
        logger.info("google_sign_in_failed", reason=str(failure))
        redirect = failure.redirect if isinstance(failure, SignInError) else FAILURE_REDIRECT
        return _finish(RedirectResponse(redirect, status.HTTP_302_FOUND), settings)

    await session.commit()
    logger.info("google_sign_in_succeeded", user_id=str(user.id))
    response = RedirectResponse(safe_redirect(target), status.HTTP_302_FOUND)
    set_session_cookie(response, user, settings)
    return _finish(response, settings)


async def _find_or_create_user(session: AsyncSession, identity: GoogleIdentity) -> User:
    user = await session.scalar(select(User).where(User.google_sub == identity.subject))
    if user is None:
        if not identity.email_verified:
            raise SignInError("email not verified")
        email = normalize_email(identity.email)
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email, password_hash=None, google_sub=identity.subject, role=Role.DEMO
            )
            session.add(user)
        elif user.role != Role.DEMO:
            # A staff account must not be taken over by whoever controls the mailbox at Google
            # (e.g. a reissued Workspace address); staff sign in with their password.
            raise PasswordAccountError("email belongs to a staff account")
        elif user.google_sub is None:
            user.google_sub = identity.subject
        else:
            raise SignInError("email is linked to another Google account")
        await session.flush()
    if not user.is_active:
        raise SignInError("user is deactivated")
    return user


def _finish(response: RedirectResponse, settings: Settings) -> RedirectResponse:
    response.delete_cookie(
        STATE_COOKIE,
        path=STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )
    return response
