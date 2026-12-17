import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx2
from google.auth.credentials import TokenState
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials

from app.shared.google_sheets import SheetsApiError, SheetValue, SpreadsheetInfo

API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
SCOPES = (
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.metadata.readonly",
)
TIMEOUT_SECONDS = 20.0
MAX_ERROR_MESSAGE_LENGTH = 500


class GoogleSheetsClient:
    def __init__(self, client: httpx2.AsyncClient, credentials: Credentials) -> None:
        self._client = client
        self._credentials = credentials
        self._token_lock = asyncio.Lock()

    @property
    def service_account_email(self) -> str:
        return str(self._credentials.service_account_email)

    async def get_spreadsheet(self, spreadsheet_id: str) -> SpreadsheetInfo:
        data = await self._request(
            "GET",
            f"/{spreadsheet_id}",
            params={"fields": "properties.timeZone,sheets.properties.title"},
        )
        return SpreadsheetInfo(
            time_zone=data["properties"]["timeZone"],
            sheet_titles=[sheet["properties"]["title"] for sheet in data.get("sheets", [])],
        )

    async def get_owner_emails(self, spreadsheet_id: str) -> list[str]:
        data = await self._request(
            "GET",
            f"/{spreadsheet_id}",
            params={"fields": "owners(emailAddress)", "supportsAllDrives": "true"},
            base_url=DRIVE_FILES_URL,
        )
        # Files on a shared drive have no owners.
        return [
            owner["emailAddress"] for owner in data.get("owners", []) if "emailAddress" in owner
        ]

    async def add_sheet(self, spreadsheet_id: str, title: str) -> None:
        properties = {"title": title, "gridProperties": {"frozenRowCount": 1}}
        await self._request(
            "POST",
            f"/{spreadsheet_id}:batchUpdate",
            json={"requests": [{"addSheet": {"properties": properties}}]},
        )

    async def get_values(self, spreadsheet_id: str, cell_range: str) -> list[list[SheetValue]]:
        data = await self._request("GET", f"/{spreadsheet_id}/values/{quote(cell_range, safe='')}")
        values: list[list[SheetValue]] = data.get("values", [])
        return values

    async def append_rows(
        self, spreadsheet_id: str, cell_range: str, rows: Sequence[Sequence[SheetValue]]
    ) -> None:
        await self._request(
            "POST",
            f"/{spreadsheet_id}/values/{quote(cell_range, safe='')}:append",
            # RAW keeps text as text: extracted strings starting with "=" never become formulas.
            params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
            json={"values": [list(row) for row in rows]},
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        base_url: str = API_URL,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {await self._token()}"}
        try:
            response = await self._client.request(
                method, base_url + path, params=params, json=json, headers=headers
            )
        except httpx2.HTTPError as error:
            raise SheetsApiError(None, f"{type(error).__name__}: {error}") from error
        if response.is_success:
            data: dict[str, Any] = response.json()
            return data
        raise SheetsApiError(response.status_code, _error_message(response))

    async def _token(self) -> str:
        async with self._token_lock:
            if self._credentials.token_state is not TokenState.FRESH:
                try:
                    # google-auth refreshes synchronously (requests); keep it off the event loop.
                    await asyncio.to_thread(self._credentials.refresh, Request())
                except GoogleAuthError as error:
                    raise SheetsApiError(None, f"Token refresh failed: {error}") from error
            return str(self._credentials.token)


def _error_message(response: httpx2.Response) -> str:
    try:
        message = str(response.json()["error"]["message"])
    except ValueError, KeyError, TypeError:
        message = response.text
    return message[:MAX_ERROR_MESSAGE_LENGTH]


def load_credentials(key_file: Path) -> Credentials:
    credentials: Credentials = Credentials.from_service_account_file(str(key_file), scopes=SCOPES)
    return credentials


@asynccontextmanager
async def open_google_sheets_client(key_file: Path) -> AsyncIterator[GoogleSheetsClient]:
    credentials = load_credentials(key_file)
    async with httpx2.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        yield GoogleSheetsClient(client, credentials)
