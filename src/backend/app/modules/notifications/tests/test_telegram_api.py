from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.public import CurrentUser, Role, current_user
from app.modules.notifications.models import TelegramLink, TelegramLinkCode
from app.modules.notifications.router import router
from app.modules.notifications.tests.factories import add_link, add_user
from app.shared.config import Settings
from app.shared.db import get_session

ENABLED = Settings(
    app_env="test", telegram_bot_token=SecretStr("123:abc"), telegram_bot_username="@paperwise_bot"
)


@pytest.fixture
async def user_id(session: AsyncSession) -> UUID:
    return await add_user(session)


def make_app(session: AsyncSession, settings: Settings, user_id: UUID) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = settings

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id=user_id, email="me@example.com", role=Role.REVIEWER
    )
    return app


@pytest.fixture
async def client(session: AsyncSession, user_id: UUID) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=make_app(session, ENABLED, user_id))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_status_without_bot(session: AsyncSession, user_id: UUID) -> None:
    transport = ASGITransport(app=make_app(session, Settings(app_env="test"), user_id))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        status = (await client.get("/api/telegram")).json()
        response = await client.post("/api/telegram/link-code")

    assert status == {"enabled": False, "bot_username": None, "link": None}
    assert response.status_code == 409


async def test_link_code_replaces_previous_one(
    client: AsyncClient, session: AsyncSession, user_id: UUID
) -> None:
    first = await client.post("/api/telegram/link-code")
    second = await client.post("/api/telegram/link-code")

    assert first.status_code == 201
    body = second.json()
    assert body["url"].startswith("https://t.me/paperwise_bot?start=")
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)
    codes = list(await session.scalars(select(TelegramLinkCode.code)))
    assert codes == [body["url"].split("start=")[1]]
    assert (await session.get_one(TelegramLinkCode, codes[0])).user_id == user_id


async def test_status_shows_link_and_unlink_removes_it(
    client: AsyncClient, session: AsyncSession, user_id: UUID
) -> None:
    link = await add_link(session, user_id, chat_id=555)
    link.username = "alice"

    status = (await client.get("/api/telegram")).json()
    response = await client.delete("/api/telegram/link")

    assert status["enabled"] is True
    assert status["bot_username"] == "paperwise_bot"
    assert status["link"]["username"] == "alice"
    assert response.status_code == 204
    assert await session.get(TelegramLink, user_id) is None
    assert (await client.delete("/api/telegram/link")).status_code == 204


async def test_preferences_mute_kinds_of_a_linked_chat(
    client: AsyncClient, session: AsyncSession, user_id: UUID
) -> None:
    body = {"muted": ["approved", "review_required", "approved"]}
    assert (await client.put("/api/telegram/preferences", json=body)).status_code == 404

    await add_link(session, user_id, chat_id=555)
    response = await client.put("/api/telegram/preferences", json=body)

    assert response.status_code == 200
    assert response.json()["muted"] == ["approved", "review_required"]
    status = (await client.get("/api/telegram")).json()
    assert status["link"]["muted"] == ["approved", "review_required"]
    bad = await client.put("/api/telegram/preferences", json={"muted": ["spam"]})
    assert bad.status_code == 422


async def test_api_key_cannot_create_link_code(client: AsyncClient, session: AsyncSession) -> None:
    response = await client.post(
        "/api/telegram/link-code", headers={"Authorization": "Bearer pw_key"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "browser_session_required"}
    assert list(await session.scalars(select(TelegramLinkCode.code))) == []
