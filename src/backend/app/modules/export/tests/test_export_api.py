import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.export.domain import JobStatus
from app.modules.export.events import ExportRequested
from app.modules.export.models import ExportTarget
from app.modules.export.router import router
from app.modules.export.tests.factories import (
    add_approved_document,
    add_job,
    add_sheets_target,
    add_target,
)
from app.modules.export.tests.fakes import FakeSheetsClient
from app.modules.identity.public import CurrentUser, Role, current_user
from app.shared.config import Settings
from app.shared.crypto import get_cipher
from app.shared.db import get_session
from app.shared.google_sheets import SheetsApiError
from app.shared.outbox import OutboxMessage

STAFF = CurrentUser(id=uuid7(), email="staff@example.com", role=Role.ADMIN)


@pytest.fixture
def current() -> CurrentUser:
    return STAFF


@pytest.fixture
def sheets() -> FakeSheetsClient:
    return FakeSheetsClient(owners=["Demo@Example.com"])


@pytest.fixture
async def client(
    session: AsyncSession, current: CurrentUser, sheets: FakeSheetsClient
) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.settings = Settings(app_env="test")
    app.state.sheets_client = sheets

    async def test_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[current_user] = lambda: current
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


WEBHOOK = {"kind": "webhook", "url": "https://erp.example.com/hook", "secret": "s3cret"}


async def create(client: AsyncClient, **body: Any) -> dict[str, Any]:
    response = await client.post(
        "/api/export-targets", json={"name": "ERP", "config": WEBHOOK} | body
    )
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


async def test_create_hides_secret(client: AsyncClient, session: AsyncSession) -> None:
    created = await create(client, name="  ERP  ")

    assert created["name"] == "ERP"
    assert created["enabled"] is True
    assert created["config"] == {
        "kind": "webhook",
        "url": "https://erp.example.com/hook",
        "has_secret": True,
    }
    stored = await session.get_one(ExportTarget, created["id"])
    assert stored.config["secret"] != "s3cret"
    assert get_cipher().decrypt(stored.config["secret"]) == "s3cret"
    listed = (await client.get("/api/export-targets")).json()
    assert listed == [created]


@pytest.mark.parametrize(
    "config",
    [
        {"kind": "webhook", "url": "ftp://erp.example.com"},
        {"kind": "webhook", "url": "not a url"},
        {"kind": "email", "url": "https://erp.example.com"},
    ],
)
async def test_create_rejects_bad_config(client: AsyncClient, config: dict[str, Any]) -> None:
    response = await client.post("/api/export-targets", json={"name": "ERP", "config": config})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/hook",
        "http://127.0.0.1/hook",
        "http://10.0.0.5/hook",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/hook",
        "http://postgres:5432/",
        "http://api.internal/hook",
    ],
)
async def test_create_rejects_private_webhook_url(client: AsyncClient, url: str) -> None:
    response = await client.post(
        "/api/export-targets", json={"name": "ERP", "config": {"kind": "webhook", "url": url}}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "webhook_url_not_public"}


async def test_update_rejects_private_webhook_url(client: AsyncClient) -> None:
    target = await create(client)

    response = await client.put(
        f"/api/export-targets/{target['id']}",
        json={"name": "ERP", "config": {"kind": "webhook", "url": "http://10.1.2.3/"}},
    )

    assert response.status_code == 422


async def test_update_keeps_secret_unless_sent(client: AsyncClient, session: AsyncSession) -> None:
    created = await create(client)
    url = f"/api/export-targets/{created['id']}"

    kept = await client.put(
        url,
        json={
            "name": "ERP 2",
            "enabled": False,
            "config": {"kind": "webhook", "url": "https://new.example.com/"},
        },
    )
    assert kept.status_code == 200
    assert kept.json()["name"] == "ERP 2"
    assert kept.json()["enabled"] is False
    assert kept.json()["config"] == {
        "kind": "webhook",
        "url": "https://new.example.com/",
        "has_secret": True,
    }

    cleared = await client.put(
        url,
        json={
            "name": "ERP 2",
            "config": {"kind": "webhook", "url": "https://new.example.com/", "secret": ""},
        },
    )
    assert cleared.json()["config"]["has_secret"] is False
    stored = await session.get_one(ExportTarget, created["id"])
    assert stored.config["secret"] is None


async def test_update_and_delete_unknown_target(client: AsyncClient) -> None:
    url = f"/api/export-targets/{uuid7()}"
    assert (await client.put(url, json={"name": "X", "config": WEBHOOK})).status_code == 404
    assert (await client.delete(url)).status_code == 404


async def test_delete(client: AsyncClient) -> None:
    created = await create(client)

    response = await client.delete(f"/api/export-targets/{created['id']}")

    assert response.status_code == 204
    assert (await client.get("/api/export-targets")).json() == []


async def test_target_with_jobs_cannot_be_deleted(
    client: AsyncClient, session: AsyncSession
) -> None:
    target = await add_target(session)
    await add_job(session, uuid7(), target)

    response = await client.delete(f"/api/export-targets/{target.id}")

    assert response.status_code == 409


async def test_list_exports(client: AsyncClient, session: AsyncSession) -> None:
    target = await add_target(session, name="ERP")
    document_id = await add_approved_document(session, filename="a.pdf")
    failed = await add_job(session, document_id, target, status=JobStatus.FAILED)
    other = await add_job(session, uuid7(), target, status=JobStatus.SUCCEEDED)

    everything = (await client.get("/api/exports")).json()
    assert everything["total"] == 2
    assert [item["id"] for item in everything["items"]] == [str(other.id), str(failed.id)]
    assert everything["items"][0]["filename"] is None

    only_failed = (await client.get("/api/exports", params={"status": "failed"})).json()
    [item] = only_failed["items"]
    assert item["id"] == str(failed.id)
    assert item["filename"] == "a.pdf"
    assert item["target_name"] == "ERP"
    assert item["status"] == "failed"

    by_document = (
        await client.get("/api/exports", params={"document_id": str(document_id)})
    ).json()
    assert [i["id"] for i in by_document["items"]] == [str(failed.id)]


async def test_retry_failed_job(client: AsyncClient, session: AsyncSession) -> None:
    document_id = await add_approved_document(session)
    job = await add_job(session, document_id, await add_target(session), status=JobStatus.FAILED)
    job.error = "HTTP 500"
    await session.flush()

    response = await client.post(f"/api/exports/{job.id}/retry")

    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    assert response.json()["error"] is None
    messages = await session.scalars(
        select(OutboxMessage).where(OutboxMessage.event_type == ExportRequested.event_type)
    )
    assert [m.payload["job_id"] for m in messages] == [str(job.id)]


@pytest.mark.parametrize("status", [JobStatus.PENDING, JobStatus.SUCCEEDED])
async def test_retry_requires_failed_job(
    client: AsyncClient, session: AsyncSession, status: JobStatus
) -> None:
    job = await add_job(session, uuid7(), await add_target(session), status=status)

    response = await client.post(f"/api/exports/{job.id}/retry")

    assert response.status_code == 409


async def test_retry_unknown_job(client: AsyncClient) -> None:
    assert (await client.post(f"/api/exports/{uuid7()}/retry")).status_code == 404


SPREADSHEET_ID = "1O39q-pTf5B1V_PpIRw96kodz6MA17-XzON5QgX5qWyc"


async def test_create_google_sheets_target_from_link(
    client: AsyncClient, session: AsyncSession, sheets: FakeSheetsClient
) -> None:
    config = {
        "kind": "google_sheets",
        "spreadsheet_id": f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit#gid=0",
        "lines_sheet": " Строки ",
    }

    created = await create(client, name="Бухгалтерия", config=config)

    assert created["config"] == {
        "kind": "google_sheets",
        "spreadsheet_id": SPREADSHEET_ID,
        "invoices_sheet": "Invoices",
        "lines_sheet": "Строки",
    }
    stored = await session.get_one(ExportTarget, created["id"])
    assert (stored.kind, stored.config["spreadsheet_id"]) == ("google_sheets", SPREADSHEET_ID)
    assert sheets.calls == [], "staff spreadsheets are not checked against Drive owners"

    updated = await client.put(
        f"/api/export-targets/{created['id']}",
        json={"name": "Бухгалтерия", "config": {"kind": "webhook", "url": "https://x.example"}},
    )
    assert updated.json()["config"] == {
        "kind": "webhook",
        "url": "https://x.example/",
        "has_secret": False,
    }


@pytest.mark.parametrize(
    "config",
    [
        {"kind": "google_sheets", "spreadsheet_id": "not an id"},
        {"kind": "google_sheets", "spreadsheet_id": SPREADSHEET_ID, "invoices_sheet": " "},
        {
            "kind": "google_sheets",
            "spreadsheet_id": SPREADSHEET_ID,
            "invoices_sheet": "Data",
            "lines_sheet": "Data",
        },
    ],
)
async def test_create_rejects_bad_sheets_config(
    client: AsyncClient, config: dict[str, Any]
) -> None:
    response = await client.post("/api/export-targets", json={"name": "S", "config": config})
    assert response.status_code == 422


async def test_google_sheets_account(client: AsyncClient, tmp_path: Path) -> None:
    url = "/api/export-targets/google-sheets-account"
    assert (await client.get(url)).json() == {"email": None}

    app: Any = client._transport.app  # type: ignore[attr-defined]
    key_file = tmp_path / "key.json"
    app.state.settings = Settings(app_env="test", google_service_account_file=key_file)
    assert (await client.get(url)).json() == {"email": None}

    key_file.write_text(json.dumps({"client_email": "pw@project.iam.gserviceaccount.com"}))
    assert (await client.get(url)).json() == {"email": "pw@project.iam.gserviceaccount.com"}


DEMO = CurrentUser(id=uuid7(), email="demo@example.com", role=Role.DEMO)
OWN_SHEET = {"kind": "google_sheets", "spreadsheet_id": SPREADSHEET_ID}


class TestDemoUser:
    @pytest.fixture
    def current(self) -> CurrentUser:
        return DEMO

    async def test_has_one_own_google_sheet(
        self, client: AsyncClient, session: AsyncSession
    ) -> None:
        organization_id = (await add_target(session)).id

        created = await create(client, name="Mine", config=OWN_SHEET)
        second = await client.post(
            "/api/export-targets", json={"name": "Again", "config": OWN_SHEET}
        )

        assert second.status_code == 409
        assert [t["id"] for t in (await client.get("/api/export-targets")).json()] == [
            created["id"]
        ]
        stored = await session.get_one(ExportTarget, created["id"])
        assert stored.owner_id == DEMO.id
        assert (await client.delete(f"/api/export-targets/{organization_id}")).status_code == 404

    async def test_webhooks_are_not_allowed(self, client: AsyncClient) -> None:
        response = await client.post("/api/export-targets", json={"name": "W", "config": WEBHOOK})

        assert response.status_code == 422
        assert response.json()["detail"] == "target_kind_not_allowed"

    async def test_spreadsheet_of_another_owner_is_refused(
        self, client: AsyncClient, session: AsyncSession
    ) -> None:
        await add_sheets_target(session, spreadsheet_id=SPREADSHEET_ID)

        response = await client.post(
            "/api/export-targets", json={"name": "Mine", "config": OWN_SHEET}
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "spreadsheet_in_use"

    async def test_checks_the_drive_owner(
        self, client: AsyncClient, sheets: FakeSheetsClient
    ) -> None:
        await create(client, name="Mine", config=OWN_SHEET)

        assert sheets.calls == [f"get_owner_emails {SPREADSHEET_ID}"]

    @pytest.mark.parametrize("owners", [["someone@example.com"], []])
    async def test_spreadsheet_owned_by_someone_else_is_refused(
        self, client: AsyncClient, sheets: FakeSheetsClient, owners: list[str]
    ) -> None:
        sheets.owners = owners

        response = await client.post(
            "/api/export-targets", json={"name": "Mine", "config": OWN_SHEET}
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "spreadsheet_not_owned"

    async def test_update_checks_the_owner_too(
        self, client: AsyncClient, sheets: FakeSheetsClient
    ) -> None:
        created = await create(client, name="Mine", config=OWN_SHEET)
        other = {"kind": "google_sheets", "spreadsheet_id": "b" * 44}
        sheets.owners = ["someone@example.com"]

        response = await client.put(
            f"/api/export-targets/{created['id']}", json={"name": "Mine", "config": other}
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "spreadsheet_not_owned"

    @pytest.mark.parametrize(
        ("error", "status_code", "detail"),
        [
            (SheetsApiError(404, "File not found"), 422, "spreadsheet_not_shared"),
            (SheetsApiError(403, "Drive API disabled"), 503, "spreadsheet_check_failed"),
            (SheetsApiError(None, "ConnectError"), 503, "spreadsheet_check_failed"),
        ],
    )
    async def test_owner_check_errors(
        self,
        client: AsyncClient,
        sheets: FakeSheetsClient,
        error: SheetsApiError,
        status_code: int,
        detail: str,
    ) -> None:
        sheets.errors.append(error)

        response = await client.post(
            "/api/export-targets", json={"name": "Mine", "config": OWN_SHEET}
        )

        assert (response.status_code, response.json()["detail"]) == (status_code, detail)

    async def test_without_service_account_nothing_can_be_checked(
        self, client: AsyncClient
    ) -> None:
        app: Any = client._transport.app  # type: ignore[attr-defined]
        app.state.sheets_client = None

        response = await client.post(
            "/api/export-targets", json={"name": "Mine", "config": OWN_SHEET}
        )

        assert (response.status_code, response.json()["detail"]) == (
            503,
            "spreadsheet_check_failed",
        )

    async def test_sees_and_retries_only_jobs_of_own_target(
        self, client: AsyncClient, session: AsyncSession
    ) -> None:
        own = await add_sheets_target(session, owner_id=DEMO.id, spreadsheet_id="a" * 44)
        organization = await add_target(session)
        own_job = await add_job(
            session, await add_approved_document(session, owner_id=DEMO.id), own, JobStatus.FAILED
        )
        other_job = await add_job(
            session, await add_approved_document(session), organization, JobStatus.FAILED
        )

        listed = (await client.get("/api/exports")).json()

        assert [job["id"] for job in listed["items"]] == [str(own_job.id)]
        assert (await client.post(f"/api/exports/{other_job.id}/retry")).status_code == 404
        assert (await client.post(f"/api/exports/{own_job.id}/retry")).status_code == 202


async def test_api_key_cannot_create_or_change_targets(client: AsyncClient) -> None:
    target = await create(client)
    key = {"Authorization": "Bearer pw_key"}
    body = {"name": "ERP", "config": WEBHOOK}

    created = await client.post("/api/export-targets", json=body, headers=key)
    updated = await client.put(f"/api/export-targets/{target['id']}", json=body, headers=key)

    assert created.status_code == updated.status_code == 403
    assert created.json() == {"detail": "browser_session_required"}
    assert len((await client.get("/api/export-targets")).json()) == 1
