from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, cast

from fastapi import Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain import (
    Role,
    SessionToken,
    TokenSettings,
    hash_api_key,
    is_api_key,
    issue_token,
    read_token,
)
from app.modules.identity.models import ApiKey, User
from app.modules.identity.ports import GoogleSignIn, RateLimiter
from app.modules.identity.schemas import CurrentUser
from app.shared.config import Settings, SettingsDep
from app.shared.db import SessionDep

SESSION_COOKIE = "paperwise_session"
# Writing on every request would turn each API call into a DB write.
API_KEY_USAGE_PRECISION = timedelta(minutes=5)

bearer = HTTPBearer(
    auto_error=False,
    scheme_name="ApiKey",
    description="Personal API key from Settings → API keys: `Authorization: Bearer pw_...`",
)


def token_settings(settings: Settings) -> TokenSettings:
    return TokenSettings(
        secret=settings.auth_secret, ttl=timedelta(minutes=settings.auth_token_ttl_minutes)
    )


def set_session_cookie(response: Response, user: User, settings: Settings) -> None:
    tokens = token_settings(settings)
    response.set_cookie(
        SESSION_COOKIE,
        issue_token(SessionToken(user.id, user.session_version), tokens),
        max_age=int(tokens.ttl.total_seconds()),
        path="/api",
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )


async def find_session_user(
    session: AsyncSession, settings: Settings, token: str | None
) -> User | None:
    claims = read_token(token, token_settings(settings)) if token else None
    user = await session.get(User, claims.user_id) if claims else None
    if user is None or claims is None or not user.is_active:
        return None
    if user.session_version != claims.version:
        return None
    return user


async def load_session_user(
    session: SessionDep,
    settings: SettingsDep,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> User:
    user = await find_session_user(session, settings, token)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


async def _user_by_api_key(session: AsyncSession, key: str) -> User | None:
    if not is_api_key(key):
        return None
    found = (
        await session.execute(
            select(ApiKey, User)
            .join(User, User.id == ApiKey.user_id)
            .where(ApiKey.key_hash == hash_api_key(key))
        )
    ).one_or_none()
    if found is None:
        return None
    api_key, user = found
    now = datetime.now(UTC)
    if api_key.last_used_at is None or now - api_key.last_used_at > API_KEY_USAGE_PRECISION:
        await session.execute(
            update(ApiKey).where(ApiKey.id == api_key.id).values(last_used_at=now)
        )
        await session.commit()
    return user


async def load_current_user(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> User:
    """A user signed in with the session cookie or calling the API with a personal key."""
    if credentials is None:
        return await load_session_user(session, settings, token)
    user = await _user_by_api_key(session, credentials.credentials)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return user


async def current_user(user: Annotated[User, Depends(load_current_user)]) -> CurrentUser:
    return CurrentUser.from_model(user)


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]


async def uses_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> bool:
    """Whether the request is authenticated with a personal API key rather than a session."""
    return credentials is not None


ApiKeyRequestDep = Annotated[bool, Depends(uses_api_key)]


async def require_staff(user: CurrentUserDep) -> CurrentUser:
    if user.role == Role.DEMO:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not available in the demo")
    return user


STAFF_ONLY: dict[int | str, dict[str, Any]] = {
    status.HTTP_403_FORBIDDEN: {"description": "Not available to demo users"}
}
UserModelDep = Annotated[User, Depends(load_current_user)]

BROWSER_SESSION_REQUIRED = "browser_session_required"


async def load_browser_user(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> User:
    if credentials is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, BROWSER_SESSION_REQUIRED)
    return await load_session_user(session, settings, token)


# Actions that would outlive a key's revocation (new keys, a linked Telegram chat, export
# targets, mailboxes) need a browser session, so a leaked key cannot set up lasting access.
SessionUserDep = Annotated[User, Depends(load_browser_user)]


async def session_current_user(user: CurrentUserDep, api_key: ApiKeyRequestDep) -> CurrentUser:
    if api_key:
        raise HTTPException(status.HTTP_403_FORBIDDEN, BROWSER_SESSION_REQUIRED)
    return user


SessionCurrentUserDep = Annotated[CurrentUser, Depends(session_current_user)]
BROWSER_ONLY: dict[int | str, dict[str, Any]] = {
    status.HTTP_403_FORBIDDEN: {"description": "Needs a browser session, not an API key"}
}


def get_google_sign_in(request: Request) -> GoogleSignIn | None:
    return cast(GoogleSignIn | None, getattr(request.app.state, "google_sign_in", None))


GoogleSignInDep = Annotated[GoogleSignIn | None, Depends(get_google_sign_in)]


def get_rate_limiter(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.rate_limiter)


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
