from decimal import Decimal

from app.modules.evals.domain import (
    SampleScore,
    compare_documents,
    flatten,
    normalize_text,
    score_sample,
    summarize,
)
from app.modules.extraction.public import Contract, DocType, Invoice


def invoice(**changes: object) -> Invoice:
    data: dict[str, object] = {
        "number": "INV-1",
        "issue_date": "2026-12-01",
        "currency": "EUR",
        "supplier": {"name": "ООО «Ромашка»", "tax_id": "7707083893"},
        "lines": [{"description": "Paper", "quantity": "2", "net_amount": "10.00"}],
        "gross_total": "12.00",
    }
    return Invoice.model_validate(data | changes)


def score(
    *,
    variant: str = "text",
    errors: int = 0,
    decision: str | None = "auto",
    expected_decision: str = "auto",
    expected_issues: tuple[str, ...] = (),
    issues: tuple[str, ...] = (),
    cost: str | None = "0.001",
    latency_ms: int | None = 1000,
) -> SampleScore:
    actual = invoice(gross_total="99") if errors else invoice()
    return score_sample(
        variant=variant,
        expected_doc_type=DocType.INVOICE,
        expected=invoice(),
        expected_issues=expected_issues,
        expected_decision=expected_decision,
        doc_type=DocType.INVOICE if decision else None,
        document=actual if decision else None,
        issues=issues,
        decision=decision,
        cost=Decimal(cost) if cost else None,
        latency_ms=latency_ms,
    )


def test_normalize_text_ignores_quotes_spacing_and_case() -> None:
    assert normalize_text('ООО  "Ромашка"') == normalize_text("ооо «Ромашка»")


def test_identical_invoices_have_no_errors() -> None:
    total, errors = compare_documents(invoice(), invoice())

    assert total == 9
    assert errors == []


def test_amounts_compare_by_value() -> None:
    _, errors = compare_documents(invoice(gross_total="12.00"), invoice(gross_total="12"))

    assert errors == []


def test_wrong_missing_and_extra_fields_are_errors() -> None:
    actual = invoice(number="INV-7", currency=None, due_date="2026-12-31")

    total, errors = compare_documents(invoice(), actual)

    assert total == 10
    assert [(e.path, e.expected, e.actual) for e in errors] == [
        ("number", "INV-1", "INV-7"),
        ("currency", "EUR", None),
        ("due_date", None, "2026-12-31"),
    ]


def test_lines_compare_by_position() -> None:
    actual = invoice(lines=[{"description": "Paper", "quantity": "2", "net_amount": "10.00"}] * 2)

    _, errors = compare_documents(invoice(), actual)

    assert [e.path for e in errors] == [
        "lines[1].description",
        "lines[1].quantity",
        "lines[1].net_amount",
    ]


def test_invoice_data_of_other_documents_is_ignored() -> None:
    result = score_sample(
        variant="text",
        expected_doc_type=DocType.OTHER,
        expected=None,
        expected_issues=["not_invoice"],
        expected_decision="review",
        doc_type=DocType.OTHER,
        document=invoice(),
        issues=["not_invoice"],
        decision="review",
    )

    assert result.fields_total == 0
    assert result.field_accuracy is None
    assert result.exact_match
    assert result.missed_issues == []


def test_failed_sample_is_not_an_exact_match() -> None:
    result = score_sample(
        variant="scan",
        expected_doc_type=DocType.INVOICE,
        expected=invoice(),
        expected_issues=["gross_total_mismatch"],
        expected_decision="review",
        doc_type=None,
        document=None,
        issues=[],
        decision=None,
    )

    assert result.failed
    assert not result.exact_match
    assert result.field_accuracy == 0
    assert result.missed_issues == ["gross_total_mismatch"]


def test_summary() -> None:
    scores = [
        score(),
        score(errors=1, decision="auto"),
        score(
            variant="scan",
            decision="review",
            expected_decision="review",
            expected_issues=("gross_total_mismatch", "invalid_tax_id"),
            issues=("gross_total_mismatch",),
            cost=None,
            latency_ms=3000,
        ),
        score(variant="scan", decision=None, cost=None, latency_ms=None),
    ]

    summary = summarize(scores)

    assert summary.samples == 4
    assert summary.failed == 1
    assert summary.doc_type_accuracy == 0.75
    assert summary.field_accuracy == 0.7222  # 26 of 36 fields
    assert summary.exact_match_rate == 0.5
    assert summary.stp_rate == 0.5
    assert summary.expected_stp_rate == 0.75
    assert summary.unsafe_auto == 1
    assert (summary.expected_issues, summary.detected_issues) == (2, 1)
    assert summary.issue_recall == 0.5
    assert summary.missed_issues == {"invalid_tax_id": 1}
    assert summary.field_errors["gross_total"] == 2
    assert summary.field_errors["lines[].net_amount"] == 1
    assert summary.total_cost == Decimal("0.002")
    assert summary.cost_per_document == Decimal("0.001")
    assert (summary.latency_ms_mean, summary.latency_ms_p95) == (1667, 3000)
    assert summary.by_variant["text"].exact_match_rate == 0.5
    assert summary.by_variant["scan"].stp_rate == 0


def contract(**changes: object) -> Contract:
    data: dict[str, object] = {
        "number": "15/26",
        "kind": "supply",
        "subject": "Поставка бумаги",
        "supplier": {"role": "Поставщик", "name": "ООО «Ромашка»", "tax_id": "7707083893"},
        "customer": {"role": "Покупатель", "name": "АО «Лютик»", "tax_id": "7728168971"},
        "total_amount": "1000.00",
        "amount_includes_vat": True,
        "auto_renewal": False,
        "unilateral_termination": "none",
        "penalties": [{"payer": "supplier", "rate_percent": "0.1", "period": "day", "text": "…"}],
        "risk_flags": [{"category": "price_change", "quote": "…"}],
    }
    return Contract.model_validate(data | changes)


def test_contract_fields_skip_free_text_and_null_like_values() -> None:
    assert sorted(flatten(contract())) == [
        "amount_includes_vat",
        "customer.name",
        "customer.tax_id",
        "kind",
        "number",
        "penalties[0].payer",
        "penalties[0].period",
        "penalties[0].rate_percent",
        "supplier.name",
        "supplier.tax_id",
        "total_amount",
    ]


def test_contract_comparison() -> None:
    actual = contract(
        subject="Другой текст",
        auto_renewal=None,
        unilateral_termination=None,
        amount_includes_vat=False,
        penalties=[{"payer": "customer", "rate_percent": "0.10", "period": "day"}],
    )

    _, errors = compare_documents(contract(), actual)

    assert [(e.path, e.expected, e.actual) for e in errors] == [
        ("amount_includes_vat", "true", "false"),
        ("penalties[0].payer", "supplier", "customer"),
    ]


def test_penalties_are_compared_regardless_of_order() -> None:
    day = {"payer": "customer", "rate_percent": "0.1", "period": "day"}
    fine = {"payer": "customer", "rate_percent": "5", "period": "once"}
    supplier = {"payer": "supplier", "rate_percent": "0.1", "period": "day"}
    expected = contract(penalties=[fine, day, supplier])

    _, errors = compare_documents(expected, contract(penalties=[supplier, day]))

    assert [(e.path, e.expected, e.actual) for e in errors] == [
        ("penalties[0].payer", "customer", None),
        ("penalties[0].rate_percent", "5", None),
        ("penalties[0].period", "once", None),
    ]


def test_unmatched_penalties_are_compared_in_their_order() -> None:
    expected = contract(penalties=[{"payer": "supplier", "rate_percent": "1", "period": "day"}])
    actual = contract(
        penalties=[
            {"payer": "customer", "rate_percent": "1", "period": "day"},
            {"payer": "customer", "rate_percent": "10", "period": "once"},
        ]
    )

    _, errors = compare_documents(expected, actual)

    assert [(e.path, e.expected, e.actual) for e in errors] == [
        ("penalties[0].payer", "supplier", "customer"),
        ("penalties[1].payer", None, "customer"),
        ("penalties[1].rate_percent", None, "10"),
        ("penalties[1].period", None, "once"),
    ]


def test_unexpected_issues_exclude_what_the_ground_truth_raises() -> None:
    result = score_sample(
        variant="text",
        expected_doc_type=DocType.CONTRACT,
        expected=contract(),
        expected_issues=["risk_flag:price_change"],
        truth_issues=["risk_flag:price_change", "missing_bank_account"],
        expected_decision="review",
        doc_type=DocType.CONTRACT,
        document=contract(),
        issues=["missing_bank_account", "risk_flag:jurisdiction", "risk_flag:jurisdiction"],
        decision="review",
    )

    assert result.missed_issues == ["risk_flag:price_change"]
    assert result.unexpected_issues == ["risk_flag:jurisdiction"]
    assert result.exact_match
    assert summarize([result]).unexpected_issues == {"risk_flag:jurisdiction": 1}
