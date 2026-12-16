import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from faker import Faker

from generator import tax_ids
from generator.model import CENT, Defect, Invoice, Line, Party
from generator.profiles import CATALOGS, Profile


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def _one_line(text: str) -> str:
    return ", ".join(part.strip() for part in text.splitlines() if part.strip())


def make_party(fake: Faker, rng: random.Random, profile: Profile, *, supplier: bool) -> Party:
    tax_id = profile.supplier_tax_id(rng) if supplier else profile.buyer_tax_id(rng)
    if profile.key == "ru" and len(tax_id) == 12:
        name = (
            f"ИП {fake.last_name_male()} {fake.first_name_male()[0]}. {fake.middle_name_male()[0]}."
        )
    else:
        name = fake.company()
    return Party(
        name=name,
        tax_id=tax_id if supplier or rng.random() < 0.85 else None,
        address=_one_line(fake.address()),
        bank_account=profile.bank_account(rng) if supplier else None,
    )


def make_lines(
    rng: random.Random, profile: Profile, count: int, rates: list[Decimal | None]
) -> list[Line]:
    catalog = CATALOGS[profile.language]
    items = rng.sample(catalog, min(count, len(catalog)))
    items += [rng.choice(catalog) for _ in range(count - len(items))]
    lines = []
    for item in items:
        if item.fractional_quantity and rng.random() < 0.5:
            quantity = Decimal(rng.randint(5, 400)) / 10
        else:
            quantity = Decimal(rng.choice((1, 1, 1, 2, 3, 4, 5, 10, 12, 20, 25, 50)))
        price = _money(Decimal(rng.uniform(item.min_price, item.max_price)))
        if price >= 1000 and rng.random() < 0.6:
            price = price.quantize(Decimal(1))
        rate = rng.choice(rates)
        net = _money(quantity * price)
        vat = _money(net * rate / 100) if rate is not None else Decimal("0.00")
        lines.append(
            Line(item.description, quantity, item.unit, price, net, rate, vat, _money(net + vat))
        )
    return lines


def invoice_number(rng: random.Random, profile: Profile, issued: date) -> str:
    template = rng.choice(profile.number_formats)
    return template.format(n=rng.randint(1, 9999), yy=f"{issued:%y}", yyyy=f"{issued:%Y}")


CONTRACT_NUMBER_FORMATS = (
    "{n}", "{n}/{yy}", "{n}-П", "Д-{n}", "ПС-{yyyy}/{n:03d}", "{n}/{yyyy}-К", "{n}-{yy}/У",
)  # fmt: skip


def contract_reference(rng: random.Random, issued: date) -> tuple[str, date]:
    """Number and signing date of the contract an invoice is issued under."""
    signed = issued - timedelta(days=rng.randint(5, 900))
    number = rng.choice(CONTRACT_NUMBER_FORMATS).format(
        n=rng.randint(1, 480), yy=f"{signed:%y}", yyyy=f"{signed:%Y}"
    )
    return number, signed


def make_invoice(
    fake: Faker,
    rng: random.Random,
    profile: Profile,
    reference_date: date,
    *,
    max_lines: int,
    mixed_rates: bool,
    defects: list[Defect],
    supplier: Party | None = None,
) -> Invoice:
    issued = reference_date - timedelta(days=rng.randint(0, 180))
    due: date | None = None
    if rng.random() < 0.7:
        due = issued + timedelta(days=rng.choice((5, 7, 10, 14, 30)))
    rate = rng.choice(profile.vat_rates)
    taxed = [r for r in profile.vat_rates if r is not None]
    rates: list[Decimal | None] = (
        list(dict.fromkeys(taxed)) if mixed_rates and rate is not None else [rate]
    )
    count = rng.choice((1, 1, 2, 3, 3, 4, 5, 6, 8, 10, 15, 25, 40))
    lines = make_lines(rng, profile, min(count, max_lines), rates)
    supplier = supplier or make_party(fake, rng, profile, supplier=True)
    buyer = make_party(fake, rng, profile, supplier=False)

    net_total = sum((line.net_amount for line in lines), Decimal("0.00"))
    vat_total: Decimal | None = sum((line.vat_amount for line in lines), Decimal("0.00"))
    if all(line.vat_rate is None for line in lines):
        vat_total = None
    gross_total = net_total + (vat_total or Decimal(0))

    for defect in defects:
        match defect:
            case Defect.WRONG_GROSS_TOTAL:
                gross_total += _defect_delta(rng, gross_total)
            case Defect.WRONG_LINE_NET:
                i = rng.randrange(len(lines))
                line = lines[i]
                wrong = line.net_amount + _defect_delta(rng, line.net_amount)
                # Only the printed amount is wrong; totals still add up the correct values.
                lines[i] = Line(
                    line.description, line.quantity, line.unit, line.unit_price, wrong,
                    line.vat_rate, line.vat_amount, line.gross_amount,
                )  # fmt: skip
            case Defect.INVALID_TAX_ID:
                assert supplier.tax_id is not None
                supplier = Party(
                    supplier.name,
                    tax_ids.break_checksum(supplier.tax_id),
                    supplier.address,
                    supplier.bank_account,
                )
            case Defect.DUE_BEFORE_ISSUE:
                due = issued - timedelta(days=rng.randint(3, 20))

    return Invoice(
        number=invoice_number(rng, profile, issued),
        issue_date=issued,
        due_date=due,
        currency=rng.choice(profile.currencies),
        supplier=supplier,
        buyer=buyer,
        lines=lines,
        net_total=net_total,
        vat_total=vat_total,
        gross_total=gross_total,
        defects=defects,
    )


def _defect_delta(rng: random.Random, base: Decimal) -> Decimal:
    """A difference far above the validation tolerances, like a typo or a forgotten line."""
    delta = max(_money(base * Decimal(rng.uniform(0.05, 0.3))), Decimal(10))
    return delta if rng.random() < 0.7 else -min(delta, _money(base / 2))
