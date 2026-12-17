from collections.abc import Sequence

from app.shared.google_sheets import SheetsApiError, SheetValue, SpreadsheetInfo
from app.shared.webhook import WebhookError, WebhookRequest, WebhookResponse


class FakeWebhookClient:
    def __init__(self) -> None:
        self.requests: list[WebhookRequest] = []
        self.responses: list[WebhookResponse | WebhookError] = []

    def respond(self, status_code: int, body: str = "") -> None:
        self.responses.append(WebhookResponse(status_code=status_code, body=body))

    async def post(self, request: WebhookRequest) -> WebhookResponse:
        self.requests.append(request)
        response = self.responses.pop(0) if self.responses else WebhookResponse(200, "ok")
        if isinstance(response, WebhookError):
            raise response
        return response


class FakeSheetsClient:
    """One in-memory spreadsheet; `errors` are raised by the next calls, in order."""

    service_account_email = "paperwise@example.iam.gserviceaccount.com"

    def __init__(self, time_zone: str = "UTC", owners: Sequence[str] = ()) -> None:
        self.time_zone = time_zone
        self.owners = list(owners)
        self.sheets: dict[str, list[list[SheetValue]]] = {}
        self.errors: list[SheetsApiError] = []
        self.calls: list[str] = []

    async def get_spreadsheet(self, spreadsheet_id: str) -> SpreadsheetInfo:
        self._call(f"get_spreadsheet {spreadsheet_id}")
        return SpreadsheetInfo(time_zone=self.time_zone, sheet_titles=list(self.sheets))

    async def get_owner_emails(self, spreadsheet_id: str) -> list[str]:
        self._call(f"get_owner_emails {spreadsheet_id}")
        return self.owners

    async def add_sheet(self, spreadsheet_id: str, title: str) -> None:
        self._call(f"add_sheet {title}")
        self.sheets[title] = []

    async def get_values(self, spreadsheet_id: str, cell_range: str) -> list[list[SheetValue]]:
        self._call(f"get_values {cell_range}")
        return [row[:1] for row in self.sheets[_sheet_of(cell_range)]]

    async def append_rows(
        self, spreadsheet_id: str, cell_range: str, rows: Sequence[Sequence[SheetValue]]
    ) -> None:
        self._call(f"append_rows {cell_range}")
        self.sheets[_sheet_of(cell_range)].extend(list(row) for row in rows)

    def _call(self, call: str) -> None:
        self.calls.append(call)
        if self.errors:
            raise self.errors.pop(0)


def _sheet_of(cell_range: str) -> str:
    return cell_range.rsplit("!", 1)[0].strip("'").replace("''", "'")
