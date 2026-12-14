from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from app.modules.extraction.domain import normalize_amount, normalize_rate


class DocType(StrEnum):
    INVOICE = "invoice"
    ACT = "act"
    UPD = "upd"
    WAYBILL = "waybill"
    CONTRACT = "contract"
    OTHER = "other"


# Types extracted into the `Invoice` shape and run through validation.
FINANCIAL_TYPES = frozenset({DocType.INVOICE, DocType.ACT, DocType.UPD, DocType.WAYBILL})


Amount = Annotated[Decimal | None, BeforeValidator(normalize_amount)]
Rate = Annotated[Decimal | None, BeforeValidator(normalize_rate)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Party(_Model):
    name: str | None = None
    tax_id: str | None = None
    address: str | None = None
    bank_account: str | None = None


class InvoiceLine(_Model):
    description: str | None = None
    quantity: Amount = None
    unit: str | None = None
    unit_price: Amount = None
    net_amount: Amount = None
    vat_rate: Rate = None
    vat_amount: Amount = None
    gross_amount: Amount = None


class Invoice(_Model):
    number: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, max_length=3)
    contract_number: str | None = None
    contract_date: date | None = None
    supplier: Party = Field(default_factory=Party)
    buyer: Party = Field(default_factory=Party)
    lines: list[InvoiceLine] = Field(default_factory=list)
    net_total: Amount = None
    vat_total: Amount = None
    gross_total: Amount = None


class ExtractionOutput(_Model):
    doc_type: DocType
    invoice: Invoice | None = None


class ContractKind(StrEnum):
    SUPPLY = "supply"
    SERVICES = "services"
    WORK = "work"
    LEASE = "lease"
    OTHER = "other"


class ContractParty(Party):
    role: str | None = None


type PartySide = Literal["supplier", "customer"]


class Penalty(_Model):
    payer: PartySide | None = None
    rate_percent: Rate = None
    period: Literal["day", "once"] | None = None
    cap_percent: Rate = None
    text: str | None = None


class RiskCategory(StrEnum):
    ONE_SIDED_TERMINATION = "one_sided_termination"
    UNLIMITED_LIABILITY = "unlimited_liability"
    ONE_SIDED_PENALTY = "one_sided_penalty"
    PRICE_CHANGE = "price_change"
    LONG_PAYMENT_TERM = "long_payment_term"
    PREPAYMENT = "prepayment"
    AUTO_RENEWAL = "auto_renewal"
    JURISDICTION = "jurisdiction"
    OTHER = "other"


class RiskFlag(_Model):
    category: RiskCategory = RiskCategory.OTHER
    against: PartySide | None = None
    quote: str
    note: str | None = None

    @field_validator("category", mode="before")
    @classmethod
    def _unknown_category_is_other(cls, value: object) -> object:
        return value if value in set(RiskCategory) else RiskCategory.OTHER


class Contract(_Model):
    number: str | None = None
    signed_date: date | None = None
    kind: ContractKind | None = None
    subject: str | None = None
    supplier: ContractParty = Field(default_factory=ContractParty)
    customer: ContractParty = Field(default_factory=ContractParty)
    currency: str | None = Field(default=None, max_length=3)
    total_amount: Amount = None
    amount_includes_vat: bool | None = None
    vat_rate: Rate = None
    start_date: date | None = None
    end_date: date | None = None
    auto_renewal: bool | None = None
    prepayment_percent: Rate = None
    payment_due_days: int | None = None
    payment_terms: str | None = None
    penalties: list[Penalty] = Field(default_factory=list)
    jurisdiction: str | None = None
    termination_notice_days: int | None = None
    unilateral_termination: Literal["none", "supplier", "customer", "both"] | None = None
    risk_flags: list[RiskFlag] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _unknown_kind_is_other(cls, value: object) -> object:
        return value if value is None or value in set(ContractKind) else ContractKind.OTHER
