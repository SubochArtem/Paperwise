from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

CENT = Decimal("0.01")


class Defect(StrEnum):
    WRONG_GROSS_TOTAL = "wrong_gross_total"
    WRONG_LINE_NET = "wrong_line_net"
    INVALID_TAX_ID = "invalid_tax_id"
    DUE_BEFORE_ISSUE = "due_before_issue"


# Validation rules each defect must trigger in the backend; other issues may appear as well.
EXPECTED_ISSUES: dict[Defect, str] = {
    Defect.WRONG_GROSS_TOTAL: "gross_total_mismatch",
    Defect.WRONG_LINE_NET: "line_net_mismatch",
    Defect.INVALID_TAX_ID: "invalid_tax_id",
    Defect.DUE_BEFORE_ISSUE: "due_before_issue",
}


class Variant(StrEnum):
    TEXT = "text"  # born-digital PDF with a text layer
    SCAN = "scan"  # image-only PDF with scanner noise
    PHOTO = "photo"  # single JPEG with phone-camera noise


class LineColumn(StrEnum):
    QUANTITY = "quantity"
    UNIT = "unit"
    UNIT_PRICE = "unit_price"
    NET_AMOUNT = "net_amount"
    VAT_RATE = "vat_rate"
    VAT_AMOUNT = "vat_amount"
    GROSS_AMOUNT = "gross_amount"


@dataclass(frozen=True)
class Party:
    name: str
    tax_id: str | None
    address: str | None
    bank_account: str | None


@dataclass(frozen=True)
class Line:
    description: str
    quantity: Decimal
    unit: str | None
    unit_price: Decimal
    net_amount: Decimal
    vat_rate: Decimal | None  # None: exempt from VAT
    vat_amount: Decimal
    gross_amount: Decimal


@dataclass(frozen=True)
class Invoice:
    number: str
    issue_date: date
    due_date: date | None
    currency: str
    supplier: Party
    buyer: Party
    lines: list[Line]
    net_total: Decimal
    vat_total: Decimal | None  # None: the invoice is exempt from VAT
    gross_total: Decimal
    defects: list[Defect] = field(default_factory=list)
    contract_number: str | None = None
    contract_date: date | None = None

    @property
    def vat_rates(self) -> set[Decimal | None]:
        return {line.vat_rate for line in self.lines}


def _amount(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _party_truth(party: Party) -> dict[str, Any]:
    return {
        "name": party.name,
        "tax_id": party.tax_id,
        "address": party.address,
        "bank_account": party.bank_account,
    }


def invoice_truth(invoice: Invoice, columns: tuple[LineColumn, ...]) -> dict[str, Any]:
    """What a perfect reader extracts: the printed values in the backend's invoice schema.

    Line fields whose column the template does not print are null.
    """
    lines = []
    for line in invoice.lines:
        values: dict[str, Any] = {
            LineColumn.QUANTITY: _amount(line.quantity),
            LineColumn.UNIT: line.unit,
            LineColumn.UNIT_PRICE: _amount(line.unit_price),
            LineColumn.NET_AMOUNT: _amount(line.net_amount),
            LineColumn.VAT_RATE: _amount(line.vat_rate),
            LineColumn.VAT_AMOUNT: _amount(line.vat_amount),
            LineColumn.GROSS_AMOUNT: _amount(line.gross_amount),
        }
        lines.append(
            {"description": line.description}
            | {str(c): (values[c] if c in columns else None) for c in LineColumn}
        )
    return {
        "number": invoice.number,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "currency": invoice.currency,
        "supplier": _party_truth(invoice.supplier),
        "buyer": _party_truth(invoice.buyer),
        "lines": lines,
        "net_total": _amount(invoice.net_total),
        "vat_total": _amount(invoice.vat_total),
        "gross_total": _amount(invoice.gross_total),
        "contract_number": invoice.contract_number,
        "contract_date": invoice.contract_date.isoformat() if invoice.contract_date else None,
    }
