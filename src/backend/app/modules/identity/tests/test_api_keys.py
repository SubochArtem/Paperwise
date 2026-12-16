from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain import (
    MAX_API_KEYS_PER_USER,
    Role,
    api_key_hint,
    generate_api_key,
    hash_api_key,
)
from app.modules.identity.features.create_user import create_user
from app.modules.identity.models import ApiKey, User
from app.modules.identity.router import router
from app.modules.identity.tests.fakes import FakeRateLimiter
from app.shared.config import Settings
from app.shared.db import get_session

PASSWORD = "correct horse"


@pytest.fixture
async def app(session: AsyncSession) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = Settings(app_env="test", auth_secret_key="t" * 32)
    app.state.rate_limiter = FakeRateLimiter()

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    return app


def make_client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def user(session: AsyncSession) -> User:
    return await create_user(session, "anna@example.com", PASSWORD, Role.DEMO)


@pytest.fixture
async def client(app: FastAPI, user: User) -> AsyncIterator[AsyncClient]:
    async with make_client(app) as client:
        response = await client.post(
            "/api/auth/login", json={"email": user.email, "password": PASSWORD}
        )
        assert response.status_code == 200
        yield client


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


async def create_key(client: AsyncClient, name: str = "ERP") -> dict[str, str]:
    response = await client.post("/api/api-keys", json={"name": name})
    assert response.status_code == 201
    body: dict[str, str] = response.json()
    return body


def test_key_is_random_and_stored_only_as_hash() -> None:
    key = generate_api_key()

    assert key.startswith("pw_")
    assert len(key) > 40
    assert key != generate_api_key()
    assert hash_api_key(key) == hash_api_key(key) != key
    assert api_key_hint(key) == key[:7]


async def test_created_key_authenticates_without_a_session(
    app: FastAPI, client: AsyncClient, session: AsyncSession, user: User
) -> None:
    created = await create_key(client, "  Accounting script ")

    assert created["name"] == "Accounting script"
    assert created["hint"] == created["key"][:7]
    listed = (await client.get("/api/api-keys")).json()
    assert [key["id"] for key in listed] == [created["id"]]
    assert "key" not in listed[0]
    assert listed[0]["last_used_at"] is None

    async with make_client(app) as anonymous:
        assert (await anonymous.get("/api/auth/me")).status_code == 401
        me = await anonymous.get("/api/auth/me", headers=bearer(created["key"]))
    assert me.status_code == 200
    assert me.json()["id"] == str(user.id)
    stored = await session.get(ApiKey, created["id"])
    assert stored is not None
    await session.refresh(stored)
    assert stored.last_used_at is not None
    assert stored.key_hash == hash_api_key(created["key"])


async def test_invalid_or_revoked_key_is_rejected(app: FastAPI, client: AsyncClient) -> None:
    created = await create_key(client)

    assert (await client.delete(f"/api/api-keys/{created['id']}")).status_code == 204
    assert (await client.get("/api/api-keys")).json() == []
    async with make_client(app) as anonymous:
        for key in (created["key"], "pw_unknown", "not-a-key"):
            response = await anonymous.get("/api/auth/me", headers=bearer(key))
            assert response.status_code == 401


async def test_key_of_deactivated_user_is_rejected(
    app: FastAPI, client: AsyncClient, session: AsyncSession, user: User
) -> None:
    created = await create_key(client)
    user.is_active = False
    await session.flush()

    async with make_client(app) as anonymous:
        response = await anonymous.get("/api/auth/me", headers=bearer(created["key"]))
    assert response.status_code == 401


async def test_keys_are_managed_only_with_a_session(app: FastAPI, client: AsyncClient) -> None:
    created = await create_key(client)

    async with make_client(app) as anonymous:
        headers = bearer(created["key"])
        assert (await anonymous.get("/api/api-keys", headers=headers)).status_code == 403
        response = await anonymous.post("/api/api-keys", json={"name": "x"}, headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"] == "browser_session_required"
        response = await anonymous.delete(f"/api/api-keys/{created['id']}", headers=headers)
        assert response.status_code == 403


async def test_user_cannot_see_or_revoke_someone_elses_key(
    app: FastAPI, client: AsyncClient, session: AsyncSession
) -> None:
    created = await create_key(client)
    other = await create_user(session, "bob@example.com", PASSWORD, Role.ADMIN)

    async with make_client(app) as bob:
        await bob.post("/api/auth/login", json={"email": other.email, "password": PASSWORD})
        assert (await bob.get("/api/api-keys")).json() == []
        assert (await bob.delete(f"/api/api-keys/{created['id']}")).status_code == 404
    assert len((await client.get("/api/api-keys")).json()) == 1


async def test_number_of_keys_is_limited(client: AsyncClient) -> None:
    for index in range(MAX_API_KEYS_PER_USER):
        await create_key(client, f"key {index}")

    response = await client.post("/api/api-keys", json={"name": "one more"})

    assert response.status_code == 409
    assert (await client.post("/api/api-keys", json={"name": " "})).status_code == 422


async def test_quota_is_reported_for_a_key(
    app: FastAPI, client: AsyncClient, session: AsyncSession, user: User
) -> None:
    created = await create_key(client)
    user.documents_uploaded = 3
    await session.flush()

    async with make_client(app) as anonymous:
        assert (await anonymous.get("/api/quota")).status_code == 401
        response = await anonymous.get("/api/quota", headers=bearer(created["key"]))

    assert response.status_code == 200
    assert response.json() == {"unlimited": False, "limit": 20, "used": 3, "remaining": 17}


async def test_staff_quota_is_unlimited(app: FastAPI, session: AsyncSession) -> None:
    admin = await create_user(session, "bob@example.com", PASSWORD, Role.ADMIN)

    async with make_client(app) as bob:
        await bob.post("/api/auth/login", json={"email": admin.email, "password": PASSWORD})
        response = await bob.get("/api/quota")

    assert response.json() == {"unlimited": True, "limit": None, "used": None, "remaining": None}
