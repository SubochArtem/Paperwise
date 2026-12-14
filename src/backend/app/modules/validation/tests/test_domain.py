from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid7

import pytest

from app.modules.contracts.public import ContractTerms
from app.modules.counterparties.public import CounterpartyMatch, MatchMethod
from app.modules.extraction.public import DocType, Invoice, Party
from app.modules.validation.domain import (
    Decision,
    Issue,
    PriorInvoice,
    Rule,
    Severity,
    SupplierContracts,
    contract_amount,
    contract_in_force,
    decide,
    invoice_contract,
    invoice_key,
    number_key,
    supplier_key,
    validate,
)
from app.shared.tax_id import is_valid_tax_id

TODAY = date(2026, 12, 8)
KNOWN = CounterpartyMatch(uuid7(), "Romashka", "7707083893", MatchMethod.TAX_ID, 1.0)


def make_invoice(**overrides: Any) -> Invoice:
    data: dict[str, Any] = {
        "number": "INV-42",
        "issue_date": "2026-12-01",
        "due_date": "2026-12-15",
        "currency": "RUB",
        "supplier": {"name": "OOO Romashka", "tax_id": "7707083893"},
        "buyer": {"name": "Buyer LLC", "tax_id": "500100732259"},
        "lines": [
            {
                "quantity": "3",
                "unit_price": "100.00",
                "net_amount": "300.00",
                "vat_rate": "20",
                "vat_amount": "60.00",
                "gross_amount": "360.00",
            },
            {
                "quantity": "1",
                "unit_price": "50.50",
                "net_amount": "50.50",
                "vat_rate": "20",
                "vat_amount": "10.10",
                "gross_amount": "60.60",
            },
        ],
        "net_total": "350.50",
        "vat_total": "70.10",
        "gross_total": "420.60",
    }
    data.update(overrides)
    return Invoice.model_validate(data)


def rules(issues: list[Issue]) -> list[tuple[Rule, str | None]]:
    return [(issue.rule, issue.field_path) for issue in issues]


def check(invoice: Invoice, **kwargs: Any) -> list[Issue]:
    kwargs.setdefault("counterparty", KNOWN)
    return validate(DocType.INVOICE, invoice, today=TODAY, **kwargs)


def test_valid_invoice_has_no_issues() -> None:
    issues = check(make_invoice())
    assert issues == []
    assert decide(issues) == Decision.AUTO


@pytest.mark.parametrize("doc_type", [DocType.ACT, DocType.UPD, DocType.WAYBILL])
def test_other_financial_types_are_validated(doc_type: DocType) -> None:
    ok = validate(doc_type, make_invoice(), today=TODAY, counterparty=KNOWN)
    bad = validate(doc_type, make_invoice(gross_total="1.00"), today=TODAY, counterparty=KNOWN)
    assert ok == []
    assert Rule.GROSS_TOTAL_MISMATCH in [i.rule for i in bad]


@pytest.mark.parametrize(
    ("doc_type", "invoice"), [(DocType.OTHER, None), (None, None), (DocType.INVOICE, None)]
)
def test_not_an_invoice_goes_to_review(doc_type: DocType | None, invoice: Invoice | None) -> None:
    issues = validate(doc_type, invoice, today=TODAY, counterparty=None)
    assert rules(issues) == [(Rule.NOT_INVOICE, None)]
    assert decide(issues) == Decision.REVIEW


def test_missing_required_fields() -> None:
    invoice = make_invoice(
        number=" ", issue_date=None, supplier={}, gross_total=None, currency=None
    )
    assert rules(check(invoice)) == [
        (Rule.MISSING_FIELD, "number"),
        (Rule.MISSING_FIELD, "issue_date"),
        (Rule.MISSING_FIELD, "supplier.name"),
        (Rule.MISSING_FIELD, "gross_total"),
        (Rule.MISSING_FIELD, "currency"),
    ]


def test_missing_currency_and_lines_are_warnings() -> None:
    invoice = make_invoice(currency=None, lines=[], net_total=None, vat_total=None)
    issues = check(invoice)
    assert rules(issues) == [(Rule.MISSING_FIELD, "currency"), (Rule.MISSING_FIELD, "lines")]
    assert {issue.severity for issue in issues} == {Severity.WARNING}
    assert decide(issues) == Decision.AUTO


def test_line_amount_mismatches() -> None:
    line = {
        "quantity": "3",
        "unit_price": "100",
        "net_amount": "290",
        "vat_rate": "20",
        "vat_amount": "50",
        "gross_amount": "350",
    }
    invoice = make_invoice(lines=[line], net_total="290", vat_total="50", gross_total="340")
    issues = check(invoice)
    assert rules(issues) == [
        (Rule.LINE_NET_MISMATCH, "lines[0].net_amount"),
        (Rule.LINE_VAT_MISMATCH, "lines[0].vat_amount"),
        (Rule.LINE_GROSS_MISMATCH, "lines[0].gross_amount"),
    ]
    assert issues[0].params == {"expected": "300.00", "actual": "290"}
    assert issues[1].params == {"expected": "58.00", "actual": "50"}


def test_line_tolerates_rounded_unit_price() -> None:
    line = {"quantity": "3", "unit_price": "33.33", "net_amount": "100.00"}
    invoice = make_invoice(lines=[line], net_total="100.00", vat_total=None, gross_total="100.00")
    assert check(invoice) == []


def test_unit_price_including_vat_matches_gross() -> None:
    line = {
        "quantity": "2",
        "unit_price": "120",
        "net_amount": "200",
        "vat_rate": "20",
        "vat_amount": "40",
        "gross_amount": "240",
    }
    invoice = make_invoice(lines=[line], net_total="200", vat_total="40", gross_total="240")
    assert check(invoice) == []


def test_totals_must_match_lines() -> None:
    invoice = make_invoice(net_total="400.00", vat_total="80.00", gross_total="500.00")
    issues = check(invoice)
    assert rules(issues) == [
        (Rule.NET_TOTAL_MISMATCH, "net_total"),
        (Rule.VAT_TOTAL_MISMATCH, "vat_total"),
        (Rule.GROSS_TOTAL_MISMATCH, "gross_total"),
    ]
    assert issues[0].params == {"expected": "350.50", "actual": "400.00"}
    assert decide(issues) == Decision.REVIEW


def test_gross_total_checked_against_lines_without_net_and_vat_totals() -> None:
    invoice = make_invoice(net_total=None, vat_total=None, gross_total="999.00")
    assert rules(check(invoice)) == [(Rule.GROSS_TOTAL_MISMATCH, "gross_total")]


def test_totals_skip_lines_with_unknown_amounts() -> None:
    invoice = make_invoice(lines=[{"description": "Service"}], gross_total="420.60")
    assert check(invoice) == []


@pytest.mark.parametrize(
    ("tax_id", "valid"),
    [
        ("7707083893", True),
        ("7707083894", False),
        ("500100732259", True),
        ("500100732258", False),
        ("100582333", True),
        ("100582334", False),
        ("770 708-3893", True),
        ("DE123456789", None),
        ("12345", None),
    ],
)
def test_tax_id_checksum(tax_id: str, valid: bool | None) -> None:
    assert is_valid_tax_id(tax_id) is valid


def test_invalid_tax_ids() -> None:
    invoice = make_invoice(
        supplier={"name": "A", "tax_id": "7707083894"},
        buyer={"name": "B", "tax_id": "100582334"},
    )
    assert rules(check(invoice)) == [
        (Rule.INVALID_TAX_ID, "supplier.tax_id"),
        (Rule.INVALID_TAX_ID, "buyer.tax_id"),
    ]


def test_dates() -> None:
    assert rules(check(make_invoice(issue_date="2026-12-09", due_date=None))) == [
        (Rule.FUTURE_DATE, "issue_date")
    ]
    old = check(make_invoice(issue_date="2024-12-07", due_date=None))
    assert rules(old) == [(Rule.OLD_DATE, "issue_date")]
    assert decide(old) == Decision.AUTO
    assert check(make_invoice(issue_date="2024-12-08", due_date=None)) == []
    assert rules(check(make_invoice(due_date="2026-11-30"))) == [
        (Rule.DUE_BEFORE_ISSUE, "due_date")
    ]


def test_duplicate() -> None:
    invoice = make_invoice()
    other_id = uuid7()
    same = PriorInvoice(other_id, invoice_key(make_invoice(number="inv 42"), DocType.INVOICE))
    other_total = PriorInvoice(
        uuid7(), invoice_key(make_invoice(gross_total="1.00"), DocType.INVOICE)
    )
    other_type = PriorInvoice(uuid7(), invoice_key(make_invoice(number="inv 42"), DocType.ACT))
    other_supplier = PriorInvoice(
        uuid7(),
        invoice_key(make_invoice(supplier={"name": "X", "tax_id": "100582333"}), DocType.INVOICE),
    )

    issues = check(invoice, prior=[other_total, other_supplier, same])

    assert rules(issues) == [(Rule.DUPLICATE, "number")]
    assert issues[0].params == {"document_id": str(other_id)}
    assert check(invoice, prior=[other_total, other_supplier, other_type]) == []


@pytest.mark.parametrize(
    ("history", "anomaly"),
    [
        (["100", "120", "110"], True),
        (["100", "120"], False),
        (["200", "150", "140"], False),
        (["0", "0", "0"], False),
    ],
)
def test_amount_anomaly(history: list[str], anomaly: bool) -> None:
    issues = check(make_invoice(), supplier_totals=[Decimal(v) for v in history])
    assert rules(issues) == ([(Rule.AMOUNT_ANOMALY, "gross_total")] if anomaly else [])


@pytest.mark.parametrize(
    ("limits", "currency", "expected"),
    [
        ({}, "RUB", []),
        ({"RUB": Decimal("420.60")}, "RUB", []),
        ({"rub": Decimal(1000)}, "RUB", []),
        ({"RUB": Decimal("420.59")}, "RUB", [(Rule.AMOUNT_ABOVE_LIMIT, "gross_total")]),
        ({"USD": Decimal(1000)}, "RUB", [(Rule.NO_AMOUNT_LIMIT, "currency")]),
        ({"RUB": Decimal(1000)}, None, [(Rule.NO_AMOUNT_LIMIT, "currency")]),
    ],
)
def test_amount_limit(
    limits: dict[str, Decimal], currency: str | None, expected: list[tuple[Rule, str]]
) -> None:
    issues = check(make_invoice(currency=currency), amount_limits=limits)
    assert [i for i in rules(issues) if i != (Rule.MISSING_FIELD, "currency")] == expected
    if expected:
        assert decide(issues) == Decision.REVIEW


def test_amount_limit_params() -> None:
    [issue] = check(make_invoice(), amount_limits={"RUB": Decimal(100)})
    assert issue.params == {"amount": "420.60", "limit": "100", "currency": "RUB"}


def test_keys() -> None:
    assert supplier_key(Party(name="X", tax_id=" 7707-083893 ")) == "tax:7707083893"
    assert supplier_key(Party(name='  OOO  "Romashka", Ltd. ')) == "name:ooo romashka ltd"
    assert supplier_key(Party()) is None
    assert number_key("№ INV-2026/01") == "INV202601"
    assert number_key(" - ") is None
    assert number_key(None) is None


def test_unknown_counterparty_goes_to_review() -> None:
    issues = check(make_invoice(), counterparty=None)

    assert rules(issues) == [(Rule.UNKNOWN_COUNTERPARTY, "supplier")]
    assert issues[0].params == {"name": "OOO Romashka", "tax_id": "7707083893"}
    assert decide(issues) == Decision.REVIEW


def test_unknown_counterparty_is_not_reported_without_supplier() -> None:
    issues = check(make_invoice(supplier={}), counterparty=None)

    assert rules(issues) == [(Rule.MISSING_FIELD, "supplier.name")]


def test_counterparty_tax_id_mismatch() -> None:
    match = CounterpartyMatch(uuid7(), "Romashka", "500100732259", MatchMethod.NAME, 1.0, True)

    issues = check(make_invoice(), counterparty=match)

    assert rules(issues) == [(Rule.COUNTERPARTY_TAX_ID_MISMATCH, "supplier.tax_id")]
    assert issues[0].params == {
        "name": "Romashka",
        "expected": "500100732259",
        "actual": "7707083893",
    }
    assert decide(issues) == Decision.REVIEW


def test_fuzzy_counterparty_match_goes_to_review() -> None:
    match = CounterpartyMatch(uuid7(), "Romashko", None, MatchMethod.FUZZY_NAME, 0.9)

    issues = check(make_invoice(), counterparty=match)

    assert rules(issues) == [(Rule.COUNTERPARTY_FUZZY_MATCH, "supplier.name")]
    assert decide(issues) == Decision.REVIEW


CONTRACT_RULES = {
    Rule.NO_CONTRACT,
    Rule.CONTRACT_NOT_IN_FORCE,
    Rule.CONTRACT_CURRENCY_MISMATCH,
    Rule.CONTRACT_BUYER_MISMATCH,
    Rule.CONTRACT_AMOUNT_EXCEEDED,
    Rule.CONTRACT_REFERENCE_UNKNOWN,
}


def make_contract(**overrides: Any) -> ContractTerms:
    values: dict[str, Any] = {
        "document_id": uuid7(),
        "number": "17/2026",
        "signed_date": date(2026, 1, 10),
        "currency": "RUB",
        "total_amount": Decimal(1000),
        "amount_includes_vat": True,
        "start_date": date(2026, 1, 15),
        "end_date": date(2026, 12, 31),
        "auto_renewal": False,
        "customer_tax_key": "500100732259",
    }
    values.update(overrides)
    return ContractTerms(**values)


def contract_rules(
    invoice: Invoice, *contracts: ContractTerms, invoiced_before: str = "0"
) -> list[tuple[Rule, Severity]]:
    issues = check(invoice, contracts=SupplierContracts(contracts, Decimal(invoiced_before)))
    # Dates around the contract term may also be in the future; only contract rules matter.
    return [(i.rule, i.severity) for i in issues if i.rule in CONTRACT_RULES]


def test_no_contract_checks_without_a_registry() -> None:
    assert check(make_invoice(), contracts=None) == []


def test_invoice_under_contract_is_clean() -> None:
    assert contract_rules(make_invoice(), make_contract()) == []


def test_no_contract_is_a_warning() -> None:
    assert contract_rules(make_invoice()) == [(Rule.NO_CONTRACT, Severity.WARNING)]


def test_no_contract_is_not_reported_without_a_supplier() -> None:
    invoice = make_invoice(supplier={})
    assert Rule.NO_CONTRACT not in [r for r, _ in contract_rules(invoice)]


@pytest.mark.parametrize(
    ("issued", "in_force"),
    [
        ("2026-01-14", False),
        ("2026-01-15", True),
        ("2026-12-31", True),
        ("2027-01-01", False),
    ],
)
def test_contract_must_be_in_force_on_the_issue_date(issued: str, in_force: bool) -> None:
    invoice = make_invoice(issue_date=issued, due_date=None)
    expected = [] if in_force else [(Rule.CONTRACT_NOT_IN_FORCE, Severity.ERROR)]
    assert contract_rules(invoice, make_contract()) == expected


def test_renewing_and_open_ended_contracts_stay_in_force() -> None:
    invoice = make_invoice(issue_date="2027-03-01", due_date=None)
    assert contract_rules(invoice, make_contract(auto_renewal=True)) == []
    assert contract_rules(invoice, make_contract(end_date=None)) == []


def test_not_in_force_names_the_latest_contract() -> None:
    old = make_contract(number="1", start_date=date(2024, 1, 1), end_date=date(2024, 12, 31))
    new = make_contract(number="2", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31))
    [issue] = check(make_invoice(), contracts=SupplierContracts([new, old]))
    assert issue.rule == Rule.CONTRACT_NOT_IN_FORCE
    assert issue.params["number"] == "2"
    assert issue.params["end_date"] == "2025-12-31"


def test_most_recent_contract_in_force_is_chosen() -> None:
    old = make_contract(number="1", start_date=date(2025, 1, 1), end_date=None)
    new = make_contract(number="2", start_date=date(2026, 6, 1))
    assert contract_in_force([old, new], date(2026, 7, 1)) == new
    assert contract_in_force([old, new], date(2026, 3, 1)) == old
    assert contract_in_force([old, new], None) == new
    assert contract_in_force([], None) is None


def test_referenced_contract_is_chosen_over_the_latest_in_force() -> None:
    old = make_contract(number="№ 5-П", start_date=date(2025, 1, 1), end_date=None)
    new = make_contract(number="2", start_date=date(2026, 6, 1))
    invoice = make_invoice(issue_date="2026-07-01", contract_number="5-п")
    assert invoice_contract([old, new], invoice) == old


def test_contract_date_tells_apart_contracts_with_the_same_number() -> None:
    first = make_contract(number="1", signed_date=date(2025, 1, 10), start_date=None)
    second = make_contract(number="1", signed_date=date(2024, 1, 10), start_date=None)
    invoice = make_invoice(contract_number="1", contract_date="2024-01-10")
    assert invoice_contract([first, second], invoice) == second
    no_match = make_invoice(contract_number="1", contract_date="2023-01-10")
    assert invoice_contract([first, second], no_match) == first


def test_reference_by_date_only() -> None:
    old = make_contract(number="1", signed_date=date(2025, 1, 10), end_date=None)
    new = make_contract(number="2", signed_date=date(2026, 1, 10))
    assert invoice_contract([old, new], make_invoice(contract_date="2025-01-10")) == old
    assert invoice_contract([old, new], make_invoice(contract_date="2020-01-01")) == new


def test_unknown_contract_reference_is_an_error() -> None:
    invoice = make_invoice(contract_number="99", contract_date="2026-01-10")
    [issue] = check(invoice, contracts=SupplierContracts([make_contract()]))
    assert (issue.rule, issue.severity) == (Rule.CONTRACT_REFERENCE_UNKNOWN, Severity.ERROR)
    assert issue.field_path == "contract_number"
    assert issue.params == {"number": "99", "date": "2026-01-10"}


def test_contract_reference_without_a_registry_is_not_checked() -> None:
    invoice = make_invoice(contract_number="99")
    assert contract_rules(invoice) == [(Rule.NO_CONTRACT, Severity.WARNING)]


def test_referenced_contract_must_be_in_force() -> None:
    expired = make_contract(number="1", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31))
    current = make_contract(number="2")
    invoice = make_invoice(contract_number="1")
    [issue] = check(invoice, contracts=SupplierContracts([expired, current]))
    assert issue.rule == Rule.CONTRACT_NOT_IN_FORCE
    assert issue.params["number"] == "1"


def test_contract_currency_mismatch() -> None:
    invoice = make_invoice(currency="EUR")
    assert contract_rules(invoice, make_contract(total_amount=Decimal(1))) == [
        (Rule.CONTRACT_CURRENCY_MISMATCH, Severity.ERROR)
    ]


def test_contract_buyer_mismatch_is_a_warning() -> None:
    contract = make_contract(customer_tax_key="7743013901")
    assert contract_rules(make_invoice(), contract) == [
        (Rule.CONTRACT_BUYER_MISMATCH, Severity.WARNING)
    ]
    assert contract_rules(make_invoice(), make_contract(customer_tax_key=None)) == []


@pytest.mark.parametrize(
    ("invoiced_before", "exceeded"),
    [("0", False), ("579.40", False), ("579.41", False), ("579.42", True)],
)
def test_contract_amount_exceeded(invoiced_before: str, exceeded: bool) -> None:
    # The invoice is 420.60 gross: 579.40 before leaves exactly the contract's 1000.
    result = contract_rules(make_invoice(), make_contract(), invoiced_before=invoiced_before)
    assert result == ([(Rule.CONTRACT_AMOUNT_EXCEEDED, Severity.ERROR)] if exceeded else [])


def test_contract_amount_exceeded_params() -> None:
    [issue] = check(
        make_invoice(),
        contracts=SupplierContracts([make_contract(total_amount=Decimal(400))]),
    )
    assert issue.field_path == "gross_total"
    assert dict(issue.params) == {
        "number": "17/2026",
        "contract_id": issue.params["contract_id"],
        "invoiced": "420.60",
        "limit": "400",
        "currency": "RUB",
    }


def test_contract_price_without_vat_is_compared_with_net() -> None:
    contract = make_contract(total_amount=Decimal(400), amount_includes_vat=False)
    assert contract_rules(make_invoice(), contract) == []
    contract = make_contract(total_amount=Decimal(350), amount_includes_vat=False)
    assert contract_rules(make_invoice(), contract) == [
        (Rule.CONTRACT_AMOUNT_EXCEEDED, Severity.ERROR)
    ]


def test_contract_amount() -> None:
    net, gross = Decimal(100), Decimal(120)
    assert contract_amount(net, gross, True) == gross
    assert contract_amount(net, gross, None) == gross
    assert contract_amount(net, gross, False) == net
