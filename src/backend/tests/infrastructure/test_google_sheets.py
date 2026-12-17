import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.oauth2.service_account import Credentials

from app.infrastructure.google_sheets import GoogleSheetsClient
from app.modules.export.ports import SheetsClient
from app.modules.export.tests.fakes import FakeSheetsClient
from app.shared.google_sheets import SheetsApiError

SPREADSHEET = "https://sheets.googleapis.com/v4/spreadsheets/sheet-1"
EMAIL = "pw@project.iam.gserviceaccount.com"


def credentials(*, fresh: bool = True) -> Credentials:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    info = {
        "type": "service_account",
        "client_email": EMAIL,
        "private_key": pem,
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    result: Credentials = Credentials.from_service_account_info(info)
    if fresh:
        result.token = "token-1"
        # google-auth compares naive UTC datetimes.
        result.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
    return result


def client(
    handler: Callable[[httpx2.Request], httpx2.Response], creds: Credentials | None = None
) -> GoogleSheetsClient:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return GoogleSheetsClient(http, creds or credentials())


def ok(seen: list[httpx2.Request], body: dict[str, Any] | None = None) -> Callable[..., Any]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=body or {})

    return handler


async def test_get_spreadsheet() -> None:
    seen: list[httpx2.Request] = []
    body = {
        "properties": {"timeZone": "Europe/Minsk"},
        "sheets": [{"properties": {"title": "Лист1"}}, {"properties": {"title": "Invoices"}}],
    }

    info = await client(ok(seen, body)).get_spreadsheet("sheet-1")

    assert (info.time_zone, info.sheet_titles) == ("Europe/Minsk", ["Лист1", "Invoices"])
    [request] = seen
    assert request.url.path == "/v4/spreadsheets/sheet-1"
    assert request.url.params["fields"] == "properties.timeZone,sheets.properties.title"
    assert request.headers["Authorization"] == "Bearer token-1"


async def test_get_owner_emails_from_drive() -> None:
    seen: list[httpx2.Request] = []
    body = {"owners": [{"emailAddress": "me@gmail.com"}, {"displayName": "Hidden"}]}

    assert await client(ok(seen, body)).get_owner_emails("sheet-1") == ["me@gmail.com"]
    [request] = seen
    assert request.url.host == "www.googleapis.com"
    assert request.url.path == "/drive/v3/files/sheet-1"
    assert request.url.params["fields"] == "owners(emailAddress)"
    assert request.url.params["supportsAllDrives"] == "true"


async def test_shared_drive_file_has_no_owners() -> None:
    assert await client(ok([], {})).get_owner_emails("sheet-1") == []


async def test_append_rows_as_raw_values() -> None:
    seen: list[httpx2.Request] = []

    await client(ok(seen)).append_rows("sheet-1", "'Счета'!A1", [["=1+1", 12.5, True]])

    [request] = seen
    assert request.method == "POST"
    assert request.url.raw_path.decode().startswith(
        "/v4/spreadsheets/sheet-1/values/%27%D0%A1%D1%87%D0%B5%D1%82%D0%B0%27%21A1:append?"
    )
    assert request.url.params["valueInputOption"] == "RAW"
    assert request.url.params["insertDataOption"] == "INSERT_ROWS"
    assert json.loads(request.content) == {"values": [["=1+1", 12.5, True]]}


async def test_get_values_and_add_sheet() -> None:
    seen: list[httpx2.Request] = []
    sheets = client(ok(seen, {"values": [["Document ID"], ["d-1"]]}))

    assert await sheets.get_values("sheet-1", "'Invoices'!A:A") == [["Document ID"], ["d-1"]]
    await sheets.add_sheet("sheet-1", "Lines")

    add = seen[1]
    assert str(add.url) == f"{SPREADSHEET}:batchUpdate"
    properties = json.loads(add.content)["requests"][0]["addSheet"]["properties"]
    assert properties == {"title": "Lines", "gridProperties": {"frozenRowCount": 1}}


async def test_empty_range_has_no_values() -> None:
    assert await client(ok([])).get_values("sheet-1", "'Invoices'!A:A") == []


async def test_api_error_carries_status_and_message() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            403, json={"error": {"code": 403, "message": "The caller does not have permission"}}
        )

    with pytest.raises(SheetsApiError) as error:
        await client(handler).get_spreadsheet("sheet-1")

    assert (error.value.status_code, error.value.message) == (
        403,
        "The caller does not have permission",
    )
    assert not error.value.retryable


@pytest.mark.parametrize(("status", "retryable"), [(429, True), (503, True), (400, False)])
async def test_retryable_statuses(status: int, retryable: bool) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, text="plain text")

    with pytest.raises(SheetsApiError) as error:
        await client(handler).get_spreadsheet("sheet-1")

    assert error.value.message == "plain text"
    assert error.value.retryable is retryable


async def test_connection_error_is_retryable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    with pytest.raises(SheetsApiError) as error:
        await client(handler).get_spreadsheet("sheet-1")

    assert error.value.status_code is None
    assert error.value.retryable


async def test_refreshes_expired_token(monkeypatch: pytest.MonkeyPatch) -> None:
    creds = credentials(fresh=False)
    refreshes: list[object] = []

    def refresh(request: object) -> None:
        refreshes.append(request)
        creds.token = "token-2"
        creds.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)

    monkeypatch.setattr(creds, "refresh", refresh)
    seen: list[httpx2.Request] = []
    sheets = client(ok(seen), creds)

    await sheets.get_values("sheet-1", "A:A")
    await sheets.get_values("sheet-1", "A:A")

    assert len(refreshes) == 1
    assert {request.headers["Authorization"] for request in seen} == {"Bearer token-2"}
    assert sheets.service_account_email == EMAIL


def test_clients_satisfy_the_port() -> None:
    real: SheetsClient = client(ok([]))
    fake: SheetsClient = FakeSheetsClient()
    assert real.service_account_email == EMAIL
    assert fake.service_account_email
