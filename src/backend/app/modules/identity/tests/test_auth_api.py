from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import SESSION_COOKIE, token_settings
from app.modules.identity.domain import Role, SessionToken, issue_token
from app.modules.identity.features.create_user import UserError, create_user, set_password
from app.modules.identity.models import User
from app.modules.identity.router import router
from app.modules.identity.tests.fakes import FakeRateLimiter
from app.shared.config import Settings
from app.shared.db import get_session

PASSWORD = "correct horse"
SETTINGS = Settings(
    app_env="test",
    auth_secret_key="t" * 32,
    login_max_attempts_per_ip=8,
    login_max_failures_per_email=3,
)


@pytest.fixture
def limiter() -> FakeRateLimiter:
    return FakeRateLimiter()


@pytest.fixture
async def client(session: AsyncSession, limiter: FakeRateLimiter) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = SETTINGS
    app.state.rate_limiter = limiter

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
async def user(session: AsyncSession) -> User:
    return await create_user(session, " Anna@Example.com ", PASSWORD, Role.ADMIN)


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> int:
    response = await client.post("/api/auth/login", json={"email": email, "password": password})
    return response.status_code


async def test_login_sets_session_cookie_and_me_returns_user(
    client: AsyncClient, user: User
) -> None:
    response = await client.post(
        "/api/auth/login", json={"email": "ANNA@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(user.id),
        "email": "anna@example.com",
        "role": "admin",
        "document_quota": None,
    }
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api" in cookie
    assert "Secure" not in cookie
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == str(user.id)


async def test_wrong_credentials_are_rejected(client: AsyncClient, user: User) -> None:
    assert await login(client, user.email, "wrong password") == 401
    assert await login(client, "nobody@example.com") == 401
    assert SESSION_COOKIE not in client.cookies


async def test_failed_logins_for_an_email_are_throttled_until_a_success_resets_them(
    client: AsyncClient, user: User, limiter: FakeRateLimiter
) -> None:
    assert await login(client, user.email, "wrong") == 401
    assert await login(client, user.email, "wrong") == 401
    assert await login(client, user.email) == 200
    for _ in range(3):
        assert await login(client, user.email, "wrong") == 401

    response = await client.post(
        "/api/auth/login", json={"email": "ANNA@example.com", "password": PASSWORD}
    )

    assert response.status_code == 429
    assert response.json() == {"detail": "too_many_login_attempts"}
    assert response.headers["retry-after"] == str(SETTINGS.login_window_seconds)
    assert limiter.counts == {"login:ip:127.0.0.1": 7, "login:email:anna@example.com": 3}


async def test_login_attempts_from_one_ip_are_throttled_across_emails(
    client: AsyncClient, user: User
) -> None:
    for number in range(7):
        assert await login(client, f"user{number}@example.com") == 401
    assert await login(client, user.email) == 200

    assert await login(client, user.email) == 429
    assert await login(client, "other@example.com") == 429


async def test_inactive_user_cannot_log_in_or_use_a_session(
    client: AsyncClient, session: AsyncSession, user: User
) -> None:
    assert await login(client, user.email) == 200
    user.is_active = False
    await session.flush()

    assert (await client.get("/api/auth/me")).status_code == 401
    assert await login(client, user.email) == 401


async def test_logout_clears_cookie(client: AsyncClient, user: User) -> None:
    assert await login(client, user.email) == 200

    response = await client.post("/api/auth/logout")

    assert response.status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_logout_revokes_every_session_of_the_user(client: AsyncClient, user: User) -> None:
    assert await login(client, user.email) == 200
    copied = client.cookies[SESSION_COOKIE]
    assert await login(client, user.email) == 200

    assert (await client.post("/api/auth/logout")).status_code == 204

    client.cookies.set(SESSION_COOKIE, copied, path="/api")
    assert (await client.get("/api/auth/me")).status_code == 401
    client.cookies.clear()
    assert await login(client, user.email) == 200
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_logout_without_valid_session_only_clears_cookie(
    client: AsyncClient, user: User
) -> None:
    client.cookies.set(SESSION_COOKIE, "junk", path="/api")

    assert (await client.post("/api/auth/logout")).status_code == 204
    assert user.session_version == 0


async def test_me_requires_valid_token(client: AsyncClient, user: User) -> None:
    assert (await client.get("/api/auth/me")).status_code == 401
    expired = issue_token(
        SessionToken(user.id, user.session_version),
        token_settings(SETTINGS),
        now=datetime.now(UTC) - timedelta(days=2),
    )
    client.cookies.set(SESSION_COOKIE, expired, path="/api")
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_create_user_validates_input(session: AsyncSession, user: User) -> None:
    with pytest.raises(UserError, match="already exists"):
        await create_user(session, "anna@example.com", PASSWORD, Role.REVIEWER)
    with pytest.raises(UserError, match="at least"):
        await create_user(session, "bob@example.com", "short", Role.REVIEWER)
    with pytest.raises(UserError, match="Not an email"):
        await create_user(session, "bob", PASSWORD, Role.REVIEWER)


async def test_set_password(client: AsyncClient, session: AsyncSession, user: User) -> None:
    assert await login(client, user.email) == 200

    await set_password(session, "anna@example.com", "new password")

    assert (await client.get("/api/auth/me")).status_code == 401

    assert await login(client, user.email) == 401
    assert await login(client, user.email, "new password") == 200
    with pytest.raises(UserError, match="not found"):
        await set_password(session, "nobody@example.com", "new password")
