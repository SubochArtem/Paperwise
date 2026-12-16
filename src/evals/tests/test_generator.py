import json
import random
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf
import pytest
from faker import Faker

from generator import tax_ids
from generator.dataset import Options, generate, make_sample
from generator.model import Defect, Variant
from generator.profiles import (
    PROFILES,
    format_date,
    format_money,
    format_number,
    format_quantity,
)
from generator.spec import make_invoice

REFERENCE = date(2026, 12, 1)


def _inn_valid(inn: str) -> bool:
    def check(digits: str, weights: tuple[int, ...]) -> int:
        return sum(int(d) * w for d, w in zip(digits, weights, strict=False)) % 11 % 10

    if len(inn) == 10:
        return check(inn, (2, 4, 10, 3, 5, 9, 4, 6, 8)) == int(inn[9])
    return check(inn, (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)) == int(inn[10]) and check(
        inn, (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
    ) == int(inn[11])


def _unp_valid(unp: str) -> bool:
    weights = (29, 23, 19, 17, 13, 7, 5, 3)
    return sum(int(d) * w for d, w in zip(unp, weights, strict=False)) % 11 == int(unp[8])


def test_reference_inns_are_valid() -> None:
    assert _inn_valid("7707083893")
    assert _inn_valid("500100732259")


@pytest.mark.parametrize("seed", range(50))
def test_generated_tax_ids_are_valid_and_breakable(seed: int) -> None:
    rng = random.Random(seed)
    inn10, inn12, unp = tax_ids.inn10(rng), tax_ids.inn12(rng), tax_ids.unp(rng)
    assert (len(inn10), len(inn12), len(unp)) == (10, 12, 9)
    assert _inn_valid(inn10)
    assert _inn_valid(inn12)
    assert _unp_valid(unp)
    assert not _inn_valid(tax_ids.break_checksum(inn10))
    assert not _inn_valid(tax_ids.break_checksum(inn12))
    assert not _unp_valid(tax_ids.break_checksum(unp))


def test_number_formats() -> None:
    value = Decimal("1234567.5")
    assert format_number(value, PROFILES["ru"]) == "1 234 567,50"
    assert format_number(value, PROFILES["de"]) == "1.234.567,50"
    assert format_number(value, PROFILES["en"]) == "1,234,567.50"
    assert format_quantity(Decimal("2.5"), PROFILES["ru"]) == "2,5"
    assert format_quantity(Decimal(12), PROFILES["en"]) == "12"
    assert format_money(Decimal("10.5"), "GBP", PROFILES["en"]) == "£10.50"
    assert format_money(Decimal("10.5"), "EUR", PROFILES["de"]) == "10,50 €"
    assert format_money(Decimal("10.5"), "RUB", PROFILES["ru"]) == "10,50 руб."


def test_date_formats() -> None:
    day = date(2026, 3, 7)
    assert format_date(day, PROFILES["ru"], 0) == "07.03.2026"
    assert format_date(day, PROFILES["ru"], 1) == "7 марта 2026 г."
    assert format_date(day, PROFILES["de"], 1) == "7. März 2026"
    assert format_date(day, PROFILES["en"], 1) == "March 7, 2026"


def _make(profile: str, seed: int, defects: list[Defect], mixed: bool = False):  # type: ignore[no-untyped-def]
    fake = Faker(PROFILES[profile].faker_locale)
    fake.seed_instance(seed)
    return make_invoice(
        fake,
        random.Random(seed),
        PROFILES[profile],
        REFERENCE,
        max_lines=40,
        mixed_rates=mixed,
        defects=defects,
    )


@pytest.mark.parametrize("profile", sorted(PROFILES))
@pytest.mark.parametrize("seed", range(10))
def test_clean_invoice_adds_up(profile: str, seed: int) -> None:
    invoice = _make(profile, seed, [], mixed=seed % 2 == 0)
    cent = Decimal("0.01")
    for line in invoice.lines:
        assert line.net_amount == (line.quantity * line.unit_price).quantize(cent, ROUND_HALF_UP)
        if line.vat_rate is not None:
            expected_vat = (line.net_amount * line.vat_rate / 100).quantize(cent, ROUND_HALF_UP)
            assert line.vat_amount == expected_vat
        assert line.gross_amount == line.net_amount + line.vat_amount
    assert invoice.net_total == sum(line.net_amount for line in invoice.lines)
    assert invoice.gross_total == invoice.net_total + (invoice.vat_total or 0)
    assert invoice.issue_date <= REFERENCE
    assert invoice.due_date is None or invoice.due_date >= invoice.issue_date
    assert invoice.supplier.tax_id is not None


@pytest.mark.parametrize("seed", range(10))
def test_defects_break_what_they_claim(seed: int) -> None:
    invoice = _make("ru", seed, [Defect.WRONG_GROSS_TOTAL])
    assert abs(invoice.gross_total - invoice.net_total - (invoice.vat_total or 0)) >= 1

    invoice = _make("ru", seed, [Defect.WRONG_LINE_NET])
    assert any(
        abs(line.quantity * line.unit_price - line.net_amount) >= 1 for line in invoice.lines
    )
    assert invoice.net_total != sum(line.net_amount for line in invoice.lines)

    invoice = _make("by", seed, [Defect.INVALID_TAX_ID])
    assert invoice.supplier.tax_id is not None
    assert not _unp_valid(invoice.supplier.tax_id)

    invoice = _make("de", seed, [Defect.DUE_BEFORE_ISSUE])
    assert invoice.due_date is not None
    assert invoice.due_date < invoice.issue_date


def test_sample_ground_truth_is_deterministic() -> None:
    options = Options(count=3, seed=5, reference_date=REFERENCE, variants={Variant.TEXT: 1})
    first = make_sample(2, options).truth
    assert make_sample(2, options).truth == first
    assert make_sample(2, Options(**{**options.__dict__, "count": 50})).truth == first
    assert make_sample(1, options).truth != first


def _pdf_text(path: Path) -> str:
    document = pymupdf.open(path)
    return " ".join(" ".join(document[i].get_text().split()) for i in range(document.page_count))


def test_text_samples_print_the_ground_truth(tmp_path: Path) -> None:
    options = Options(
        count=12, seed=11, reference_date=REFERENCE, variants={Variant.TEXT: 1}, other_rate=0
    )
    truths = generate(options, tmp_path)

    lines = (tmp_path / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == truths
    assert json.loads((tmp_path / "dataset.json").read_text())["count"] == 12
    for truth in truths:
        profile = PROFILES[truth["profile"]]
        invoice = truth["invoice"]
        text = _pdf_text(tmp_path / truth["file"])
        assert truth["pages"] == pymupdf.open(tmp_path / truth["file"]).page_count
        expected = [invoice["number"], invoice["supplier"]["name"], invoice["supplier"]["tax_id"]]
        expected += [
            format_number(Decimal(invoice[k]), profile) for k in ("net_total", "gross_total")
        ]
        for line in invoice["lines"]:
            expected += [line["description"], format_number(Decimal(line["net_amount"]), profile)]
        for value in expected:
            assert value.replace("\xa0", " ") in text, (truth["id"], value)


def test_noisy_variants(tmp_path: Path) -> None:
    options = Options(
        count=4,
        seed=2,
        reference_date=REFERENCE,
        variants={Variant.SCAN: 1, Variant.PHOTO: 1},
        other_rate=0.5,
    )
    truths = generate(options, tmp_path)
    for truth in truths:
        data = (tmp_path / truth["file"]).read_bytes()
        if truth["variant"] == "photo":
            assert data.startswith(b"\xff\xd8")
            assert truth["pages"] == 1
        else:
            document = pymupdf.open(stream=data, filetype="pdf")
            assert document.page_count == truth["pages"]
            assert all(not document[i].get_text().strip() for i in range(document.page_count))
        if truth["doc_type"] == "other":
            assert truth["invoice"] is None
            assert truth["expected_issues"] == ["not_invoice"]


def test_supplier_pool_repeats_suppliers_with_stable_details() -> None:
    options = Options(
        count=12,
        seed=3,
        reference_date=REFERENCE,
        variants={Variant.TEXT: 1},
        defect_rate=0,
        other_rate=0,
        supplier_pool=2,
    )
    truths = [make_sample(i, options).truth for i in range(options.count)]
    suppliers = {json.dumps(t["invoice"]["supplier"], sort_keys=True) for t in truths}
    assert len(suppliers) == 2
    by_supplier: dict[str, set[str]] = {}
    for t in truths:
        by_supplier.setdefault(t["invoice"]["supplier"]["name"], set()).add(t["template"])
    assert all(len(templates) == 1 for templates in by_supplier.values())


def test_document_types_render_and_keep_default_stream(tmp_path: Path) -> None:
    base = Options(count=6, seed=4, reference_date=REFERENCE, variants={Variant.TEXT: 1})
    assert [make_sample(i, base).truth for i in range(6)] == [
        make_sample(i, Options(**{**base.__dict__, "document_types": {}})).truth for i in range(6)
    ]

    options = Options(
        count=24,
        seed=4,
        reference_date=REFERENCE,
        variants={Variant.TEXT: 1},
        other_rate=0,
        profiles={"ru": 1},
        defect_rate=0.5,
        document_types={"act": 0.3, "upd": 0.3, "waybill": 0.3},
    )
    truths = generate(options, tmp_path)
    assert {t["doc_type"] for t in truths} == {"invoice", "act", "upd", "waybill"}
    for truth in truths:
        invoice = truth["invoice"]
        assert truth["template"] == truth["doc_type"] or truth["doc_type"] == "invoice"
        if truth["doc_type"] != "invoice":
            assert invoice["due_date"] is None
            assert "due_before_issue" not in truth["defects"]
        text = _pdf_text(tmp_path / truth["file"])
        for value in (invoice["number"], invoice["supplier"]["name"]):
            assert value in text, (truth["id"], value)


def test_contract_references_print_and_keep_the_rest_of_the_sample(tmp_path: Path) -> None:
    base = Options(
        count=40,
        seed=6,
        reference_date=REFERENCE,
        variants={Variant.TEXT: 1},
        other_rate=0,
        profiles={"ru": 3, "by": 1, "en": 1},
        document_types={"act": 0.2, "upd": 0.2, "waybill": 0.2},
    )
    options = Options(**{**base.__dict__, "contract_reference_rate": 1})
    truths = generate(options, tmp_path)
    for truth in truths:
        invoice = truth["invoice"]
        without = make_sample(int(truth["id"]), base).truth
        assert without["invoice"]["contract_number"] is None
        assert without["invoice"] | {"contract_number": None, "contract_date": None} == (
            invoice | {"contract_number": None, "contract_date": None}
        )
        if truth["profile"] == "en":
            assert invoice["contract_number"] is None
            continue
        signed = date.fromisoformat(invoice["contract_date"])
        assert signed < date.fromisoformat(invoice["issue_date"])
        text = _pdf_text(tmp_path / truth["file"])
        assert invoice["contract_number"] in text, truth["id"]
        assert any(value in text for value in (f"{signed:%d.%m.%Y}", f"«{signed.day:02d}»")), truth[
            "id"
        ]
    assert {t["template"] for t in truths} >= {"classic", "modern", "act", "upd", "waybill"}


def _contract_options(**overrides: object) -> Options:
    values: dict[str, object] = {
        "count": 30,
        "seed": 9,
        "reference_date": REFERENCE,
        "variants": {Variant.TEXT: 1},
        "other_rate": 0,
        "profiles": {"ru": 3, "by": 1},
        "document_types": {"contract": 1},
    }
    return Options(**(values | overrides))  # type: ignore[arg-type]


def _tax_id_valid(tax_id: str) -> bool:
    return _unp_valid(tax_id) if len(tax_id) == 9 else _inn_valid(tax_id)


@pytest.mark.parametrize("seed", range(3))
def test_clean_contracts_have_no_risks(seed: int) -> None:
    options = _contract_options(seed=seed, defect_rate=0)
    for index in range(options.count):
        truth = make_sample(index, options).truth
        contract = truth["contract"]
        assert truth["doc_type"] == "contract"
        assert truth["expected_issues"] == []
        assert date.fromisoformat(contract["end_date"]) >= REFERENCE
        assert not contract["auto_renewal"]
        assert contract["payment_due_days"] <= 30
        assert Decimal(contract["prepayment_percent"] or 0) < 50
        assert contract["unilateral_termination"] in {"none", "both"}
        assert contract["risk_flags"] == []
        penalties = contract["penalties"]
        assert not penalties or {p["payer"] for p in penalties} == {"supplier", "customer"}
        assert all(
            Decimal(p["rate_percent"]) <= Decimal("0.1") for p in penalties if p["period"] == "day"
        )
        for side in ("supplier", "customer"):
            assert _tax_id_valid(contract[side]["tax_id"])
            assert contract[side]["bank_account"]


@pytest.mark.parametrize("seed", range(3))
def test_contract_defects_break_what_they_claim(seed: int) -> None:
    options = _contract_options(seed=seed, defect_rate=1)
    for index in range(options.count):
        truth = make_sample(index, options).truth
        contract, defects = truth["contract"], set(truth["defects"])
        assert defects
        assert len(truth["expected_issues"]) == len(defects)
        day_rates = [
            Decimal(p["rate_percent"]) for p in contract["penalties"] if p["period"] == "day"
        ]
        flags = {f["category"] for f in contract["risk_flags"]}
        checks = {
            "auto_renewal": contract["auto_renewal"] is True,
            "no_end_date": contract["end_date"] is None,
            "long_payment_term": (contract["payment_due_days"] or 0) > 30,
            "high_prepayment": Decimal(contract["prepayment_percent"] or 0) >= 50,
            "high_penalty": any(rate > Decimal("0.1") for rate in day_rates),
            "one_sided_penalty": len({p["payer"] for p in contract["penalties"]}) == 1,
            "one_sided_termination": contract["unilateral_termination"] in {"supplier", "customer"},
            "price_change": "price_change" in flags,
            "unlimited_liability": "unlimited_liability" in flags,
            "invalid_tax_id": not all(
                _tax_id_valid(contract[side]["tax_id"]) for side in ("supplier", "customer")
            ),
            "expired": date.fromisoformat(contract["end_date"] or "9999-12-31") < REFERENCE
            and not contract["auto_renewal"],
            "missing_bank_account": contract["supplier"]["bank_account"] is None,
        }
        for defect, holds in checks.items():
            assert holds == (defect in defects), (truth["id"], defect)


def test_contract_samples_print_the_ground_truth(tmp_path: Path) -> None:
    options = _contract_options(count=8, defect_rate=0.5)
    truths = generate(options, tmp_path)
    assert all(t["template"] == "contract" and t["invoice"] is None for t in truths)
    for truth in truths:
        profile = PROFILES[truth["profile"]]
        contract = truth["contract"]
        text = _pdf_text(tmp_path / truth["file"])
        expected = [contract["number"], *(f["quote"] for f in contract["risk_flags"])]
        for side in ("supplier", "customer"):
            party = contract[side]
            expected += [party["name"], party["tax_id"], party["bank_account"] or ""]
        if contract["total_amount"]:
            expected.append(format_number(Decimal(contract["total_amount"]), profile))
        for value in expected:
            assert value.replace("\xa0", " ") in text, (truth["id"], value)
