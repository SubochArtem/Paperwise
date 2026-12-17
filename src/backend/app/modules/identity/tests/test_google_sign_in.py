from collections.abc import AsyncIterator
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import SESSION_COOKIE
from app.modules.identity.domain import Role
from app.modules.identity.features.create_user import create_user
from app.modules.identity.features.google_sign_in import STATE_COOKIE
from app.modules.identity.models import User
from app.modules.identity.router import router
from app.modules.identity.tests.fakes import FakeGoogleSignIn
from app.shared.config import Settings
from app.shared.db import get_session
from app.shared.google_sign_in import GoogleIdentity

SETTINGS = Settings(
    app_env="test",
    auth_secret_key="t" * 32,
    app_base_url="https://paperwise.test",
    demo_document_quota=20,
)
CALLBACK_URL = "https://paperwise.test/api/auth/google/callback"
ANNA = GoogleIdentity(subject="google-anna", email="Anna@Example.com", email_verified=True)


@pytest.fixture
def google() -> FakeGoogleSignIn:
    return FakeGoogleSignIn()


@pytest.fixture
def app(session: AsyncSession, google: FakeGoogleSignIn) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = SETTINGS
    app.state.google_sign_in = google

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def start(client: AsyncClient, redirect: str | None = None) -> str:
    params = {"redirect": redirect} if redirect else {}
    response = await client.get("/api/auth/google/login", params=params)
    assert response.status_code == 302
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["redirect_uri"] == [CALLBACK_URL]
    return query["state"][0]


async def finish(client: AsyncClient, state: str, code: str = "anna") -> str:
    response = await client.get("/api/auth/google/callback", params={"code": code, "state": state})
    assert response.status_code == 302
    return response.headers["location"]


async def test_first_sign_in_creates_a_demo_user_with_a_session(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    google.identities["anna"] = ANNA
    state = await start(client, "/documents?page=2")
    assert STATE_COOKIE in client.cookies

    assert await finish(client, state) == "/documents?page=2"

    assert google.redirect_uris == [CALLBACK_URL]
    assert SESSION_COOKIE in client.cookies
    assert STATE_COOKIE not in client.cookies
    me = (await client.get("/api/auth/me")).json()
    assert me["email"] == "anna@example.com"
    assert me["role"] == "demo"
    assert me["document_quota"] == {"limit": 20, "used": 0, "remaining": 20}
    user = await session.scalar(select(User).where(User.email == "anna@example.com"))
    assert user is not None
    assert user.google_sub == "google-anna"
    assert user.password_hash is None


async def test_returning_user_is_found_by_google_subject(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    google.identities["anna"] = ANNA
    await finish(client, await start(client))
    google.identities["anna"] = GoogleIdentity("google-anna", "renamed@example.com", True)
    client.cookies.clear()

    assert await finish(client, await start(client)) == "/"

    users = (await session.scalars(select(User))).all()
    assert [user.email for user in users] == ["anna@example.com"]


@pytest.mark.parametrize("role", [Role.ADMIN, Role.REVIEWER])
async def test_verified_email_does_not_link_a_staff_account(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn, role: Role
) -> None:
    staff = await create_user(session, "anna@example.com", "correct horse", role)
    google.identities["anna"] = ANNA

    assert await finish(client, await start(client)) == "/login?error=google_password"

    assert staff.google_sub is None
    assert SESSION_COOKIE not in client.cookies
    assert STATE_COOKIE not in client.cookies
    users = (await session.scalars(select(User))).all()
    assert [user.id for user in users] == [staff.id]


async def test_staff_account_linked_earlier_can_still_sign_in(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    admin = await create_user(session, "anna@example.com", "correct horse", Role.ADMIN)
    admin.google_sub = "google-anna"
    google.identities["anna"] = ANNA

    assert await finish(client, await start(client)) == "/"

    assert (await client.get("/api/auth/me")).json()["role"] == "admin"


async def test_verified_email_links_a_demo_account_without_google(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    demo = await create_user(session, "anna@example.com", "correct horse", Role.DEMO)
    google.identities["anna"] = ANNA

    await finish(client, await start(client))

    assert demo.google_sub == "google-anna"
    assert (await client.get("/api/auth/me")).json()["role"] == "demo"


async def test_unverified_email_does_not_take_over_an_account(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    admin = await create_user(session, "anna@example.com", "correct horse", Role.ADMIN)
    google.identities["anna"] = GoogleIdentity("google-anna", "anna@example.com", False)

    assert await finish(client, await start(client)) == "/login?error=google"

    assert admin.google_sub is None
    assert SESSION_COOKIE not in client.cookies


@pytest.mark.parametrize(
    "params",
    [
        {"code": "anna", "state": "forged"},
        {"code": "unknown", "state": None},
        {"error": "access_denied", "state": None},
        {"code": "anna"},
    ],
)
async def test_failed_sign_in_redirects_to_login(
    client: AsyncClient, google: FakeGoogleSignIn, params: dict[str, str | None]
) -> None:
    google.identities["anna"] = ANNA
    state = await start(client)
    query = {key: value or state for key, value in params.items()}

    response = await client.get("/api/auth/google/callback", params=query)

    assert response.headers["location"] == "/login?error=google"
    assert SESSION_COOKIE not in client.cookies
    assert STATE_COOKIE not in client.cookies


async def test_callback_without_the_state_cookie_fails(
    client: AsyncClient, google: FakeGoogleSignIn
) -> None:
    google.identities["anna"] = ANNA
    state = await start(client)
    client.cookies.clear()

    assert await finish(client, state) == "/login?error=google"


async def test_deactivated_user_cannot_sign_in(
    client: AsyncClient, session: AsyncSession, google: FakeGoogleSignIn
) -> None:
    google.identities["anna"] = ANNA
    await finish(client, await start(client))
    user = await session.scalar(select(User).where(User.google_sub == "google-anna"))
    assert user is not None
    user.is_active = False
    client.cookies.clear()

    assert await finish(client, await start(client)) == "/login?error=google"


async def test_external_redirect_target_is_replaced(
    client: AsyncClient, google: FakeGoogleSignIn
) -> None:
    google.identities["anna"] = ANNA
    assert await finish(client, await start(client, "//evil.example")) == "/"


async def test_options_and_login_when_google_is_not_configured(
    client: AsyncClient, app: FastAPI
) -> None:
    assert (await client.get("/api/auth/options")).json() == {"google": True}
    app.state.google_sign_in = None

    assert (await client.get("/api/auth/options")).json() == {"google": False}
    assert (await client.get("/api/auth/google/login")).status_code == 404
