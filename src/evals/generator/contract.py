import random
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any

from faker import Faker

from generator import tax_ids
from generator.model import CENT
from generator.profiles import Profile, contract_date, format_money
from generator.render import LABELS, _style


class ContractDefect(StrEnum):
    # Risky clauses
    AUTO_RENEWAL = "auto_renewal"
    NO_END_DATE = "no_end_date"
    LONG_PAYMENT_TERM = "long_payment_term"
    HIGH_PREPAYMENT = "high_prepayment"
    HIGH_PENALTY = "high_penalty"
    ONE_SIDED_PENALTY = "one_sided_penalty"
    ONE_SIDED_TERMINATION = "one_sided_termination"
    PRICE_CHANGE = "price_change"
    UNLIMITED_LIABILITY = "unlimited_liability"
    # Data errors
    INVALID_TAX_ID = "invalid_tax_id"
    EXPIRED = "expired"
    MISSING_BANK_ACCOUNT = "missing_bank_account"


# Findings of the backend's contract analysis each defect must produce. Clauses that no rule
# reads are found only by the model's risk flags (`risk_flag:<category>`).
CONTRACT_EXPECTED_ISSUES: dict[ContractDefect, str] = {
    ContractDefect.AUTO_RENEWAL: "auto_renewal",
    ContractDefect.NO_END_DATE: "no_end_date",
    ContractDefect.LONG_PAYMENT_TERM: "long_payment_term",
    ContractDefect.HIGH_PREPAYMENT: "high_prepayment",
    ContractDefect.HIGH_PENALTY: "high_penalty",
    ContractDefect.ONE_SIDED_PENALTY: "one_sided_penalty",
    ContractDefect.ONE_SIDED_TERMINATION: "one_sided_termination",
    ContractDefect.PRICE_CHANGE: "risk_flag:price_change",
    ContractDefect.UNLIMITED_LIABILITY: "risk_flag:unlimited_liability",
    ContractDefect.INVALID_TAX_ID: "invalid_tax_id",
    ContractDefect.EXPIRED: "contract_expired",
    ContractDefect.MISSING_BANK_ACCOUNT: "missing_bank_account",
}

_EXCLUSIVE = {
    frozenset({ContractDefect.EXPIRED, ContractDefect.NO_END_DATE}),
    frozenset({ContractDefect.EXPIRED, ContractDefect.AUTO_RENEWAL}),
    frozenset({ContractDefect.AUTO_RENEWAL, ContractDefect.NO_END_DATE}),
}


def pick_defects(rng: random.Random) -> list[ContractDefect]:
    chosen: list[ContractDefect] = []
    for _ in range(rng.choice((1, 1, 2, 3))):
        allowed = [
            d
            for d in ContractDefect
            if d not in chosen and not any(frozenset({d, c}) in _EXCLUSIVE for c in chosen)
        ]
        chosen.append(rng.choice(allowed))
    return chosen


@dataclass(frozen=True)
class Kind:
    key: str  # the backend's ContractKind
    title: str
    supplier: str
    customer: str
    subjects: tuple[str, ...]
    subject_clause: str
    obj: str  # what is paid for, genitive
    obj_acc: str
    delay: str
    undelivered: str
    acceptance: str


KINDS = (
    Kind(
        "supply",
        "Договор поставки",
        "Поставщик",
        "Покупатель",
        (
            "офисную бумагу и канцелярские товары",
            "компьютерную технику и комплектующие",
            "строительные материалы",
            "кофе, чай и питьевую воду",
        ),
        "{supplier} обязуется передать в собственность {customer_gen} {subject} (далее — Товар), "
        "а {customer} обязуется принять и оплатить Товар на условиях настоящего Договора.",
        "Товара",
        "Товар",
        "сроков поставки Товара",
        "не поставленного в срок Товара",
        "подписания товарной накладной (УПД)",
    ),
    Kind(
        "services",
        "Договор оказания услуг",
        "Исполнитель",
        "Заказчик",
        (
            "техническому обслуживанию компьютерной техники",
            "уборке офисных помещений",
            "бухгалтерскому сопровождению",
            "охране объекта",
        ),
        "{supplier} обязуется по заданию {customer_gen} оказать услуги по {subject}, "
        "а {customer} обязуется оплатить эти услуги.",
        "услуг",
        "услуги",
        "сроков оказания услуг",
        "не оказанных в срок услуг",
        "подписания акта оказанных услуг",
    ),
    Kind(
        "work",
        "Договор подряда",
        "Подрядчик",
        "Заказчик",
        (
            "ремонту офисного помещения",
            "монтажу системы видеонаблюдения",
            "разработке веб-сайта",
            "прокладке кабельной сети",
        ),
        "{supplier} обязуется выполнить по заданию {customer_gen} работы по {subject} и сдать их "
        "результат {customer_dat}, а {customer} обязуется принять результат работ и оплатить его.",
        "работ",
        "работы",
        "сроков выполнения работ",
        "не выполненных в срок работ",
        "подписания акта выполненных работ",
    ),
)

_DAY_WORDS = {
    5: "пяти",
    7: "семи",
    10: "десяти",
    14: "четырнадцати",
    15: "пятнадцати",
    20: "двадцати",
    30: "тридцати",
    45: "сорока пяти",
    60: "шестидесяти",
    90: "девяноста",
}


def _dative(role: str) -> str:
    return role[:-1] + "ю" if role.endswith("ь") else role + "у"


def _genitive(role: str) -> str:
    return role[:-1] + "я" if role.endswith("ь") else role + "а"


@dataclass(frozen=True)
class ContractParty:
    role: str
    name: str
    tax_id: str
    kpp: str | None
    address: str
    bank_account: str | None
    signer: str  # surname and initials
    signer_gen: str


@dataclass(frozen=True)
class Penalty:
    payer: str  # "supplier" | "customer"
    rate: Decimal
    period: str  # "day" | "once"
    cap: Decimal | None


@dataclass(frozen=True)
class RiskFlag:
    category: str
    against: str
    quote: str


@dataclass
class Contract:
    kind: Kind
    number: str
    city: str
    signed_date: date
    supplier: ContractParty
    customer: ContractParty
    currency: str | None  # printed only with a price
    total_amount: Decimal | None
    vat_style: str  # framework | exempt | included | on_top
    amount_includes_vat: bool | None
    vat_rate: Decimal | None
    start_date: date | None
    end_date: date | None
    auto_renewal: bool
    prepayment_percent: Decimal | None
    payment_due_days: int | None
    penalties: list[Penalty]
    termination_notice_days: int | None
    unilateral_termination: str  # "none" | "supplier" | "customer" | "both"
    jurisdiction: str
    defects: list[ContractDefect]
    subject: str = ""
    risk_flags: list[RiskFlag] = field(default_factory=list)
    sections: list[tuple[str, list[str]]] = field(default_factory=list)


def _party(
    fake: Faker, rng: random.Random, profile: Profile, role: str, *, supplier: bool
) -> ContractParty:
    tax_id = profile.supplier_tax_id(rng) if supplier else profile.buyer_tax_id(rng)
    sole_trader = profile.key == "ru" and len(tax_id) == 12
    if sole_trader:
        name = (
            f"ИП {fake.last_name_male()} {fake.first_name_male()[0]}. {fake.middle_name_male()[0]}."
        )
    else:
        name = fake.company()
    signer, signer_gen = (name[3:], name[3:]) if sole_trader else _signer(fake)
    return ContractParty(
        role=role,
        name=name,
        tax_id=tax_id,
        kpp=f"{tax_id[:4]}01001" if profile.key == "ru" and not sole_trader else None,
        address=", ".join(p.strip() for p in fake.address().splitlines() if p.strip()),
        bank_account=profile.bank_account(rng),
        signer=signer,
        signer_gen=signer_gen,
    )


def _signer(fake: Faker) -> tuple[str, str]:
    """Surname with initials, nominative and genitive; only surnames with a regular genitive."""
    surname = next(
        (n for n in (fake.last_name_male() for _ in range(30)) if n.endswith(("ов", "ев", "ин"))),
        "Иванов",
    )
    initials = f"{fake.first_name_male()[0]}. {fake.middle_name_male()[0]}."
    return f"{surname} {initials}", f"{surname}а {initials}"


def _amount(rng: random.Random) -> Decimal:
    value = Decimal(rng.randint(30, 4000) * 1000)
    if rng.random() < 0.3:
        value += Decimal(rng.randint(1, 99999)) / 100
    return value.quantize(CENT)


def make_contract(
    fake: Faker,
    rng: random.Random,
    profile: Profile,
    reference_date: date,
    defects: list[ContractDefect],
) -> Contract:
    has = set(defects)
    kind = rng.choice(KINDS)
    supplier = _party(fake, rng, profile, kind.supplier, supplier=True)
    customer = _party(fake, rng, profile, kind.customer, supplier=False)
    if ContractDefect.INVALID_TAX_ID in has:
        if rng.random() < 0.5:
            supplier = _broken(supplier)
        else:
            customer = _broken(customer)
    if ContractDefect.MISSING_BANK_ACCOUNT in has:
        supplier = replace(supplier, bank_account=None)
    signed, start, end = _term(rng, reference_date, has)
    total, vat_style, includes_vat, vat_rate = _price(rng, profile)
    prepayment, due_days = _payment(rng, has)
    unilateral = rng.choice(("none", "both"))
    if ContractDefect.ONE_SIDED_TERMINATION in has:
        unilateral = rng.choice(("supplier", "customer"))
    contract = Contract(
        kind=kind,
        number=rng.choice(("{n}", "{n}/{yy}", "Д-{n:03d}", "{n}-П")).format(
            n=rng.randint(1, 450), yy=f"{signed:%y}"
        ),
        city=fake.city_name(),
        signed_date=signed,
        supplier=supplier,
        customer=customer,
        currency=profile.currencies[0] if total is not None else None,
        total_amount=total,
        vat_style=vat_style,
        amount_includes_vat=includes_vat,
        vat_rate=vat_rate,
        start_date=start,
        end_date=end,
        auto_renewal=ContractDefect.AUTO_RENEWAL in has,
        prepayment_percent=prepayment,
        payment_due_days=due_days,
        penalties=_penalties(rng, has),
        termination_notice_days=None if unilateral == "none" else rng.choice((10, 14, 30, 60)),
        unilateral_termination=unilateral,
        jurisdiction=(
            "в Арбитражный суд по месту нахождения ответчика"
            if profile.key == "ru"
            else "в экономический суд по месту нахождения ответчика"
        ),
        defects=list(defects),
    )
    _write_sections(contract, rng, profile)
    return contract


def _term(
    rng: random.Random, reference_date: date, has: set[ContractDefect]
) -> tuple[date, date | None, date | None]:
    expired = ContractDefect.EXPIRED in has
    signed = reference_date - timedelta(
        days=rng.randint(400, 900) if expired else rng.randint(0, 150)
    )
    start = signed + timedelta(days=rng.choice((0, 0, 1, 7, 14))) if rng.random() < 0.5 else None
    end: date | None = None
    if ContractDefect.NO_END_DATE not in has:
        end = (start or signed) + timedelta(days=364 if expired else rng.choice((364, 365, 729)))
    return signed, start, end


def _price(
    rng: random.Random, profile: Profile
) -> tuple[Decimal | None, str, bool | None, Decimal | None]:
    """Price, how VAT is printed, `amount_includes_vat` and the VAT rate."""
    if rng.random() < 0.25:
        return None, "framework", None, None
    total = _amount(rng)
    rate = rng.choice(profile.vat_rates)
    if rate is None:
        return total, "exempt", False, None
    if rng.random() < 0.7:
        return total, "included", True, rate
    return total, "on_top", False, rate


def _payment(rng: random.Random, has: set[ContractDefect]) -> tuple[Decimal | None, int | None]:
    prepayment: Decimal | None = None
    if ContractDefect.HIGH_PREPAYMENT in has:
        choices = (50, 70) if ContractDefect.LONG_PAYMENT_TERM in has else (50, 70, 100)
        prepayment = Decimal(rng.choice(choices))
    elif rng.random() < 0.4:
        prepayment = Decimal(rng.choice((10, 20, 30)))
    due_days = rng.choice((5, 7, 10, 14, 15, 20, 30))
    if ContractDefect.LONG_PAYMENT_TERM in has:
        due_days = rng.choice((45, 60, 90))
    return prepayment, None if prepayment == 100 else due_days


def _penalties(rng: random.Random, has: set[ContractDefect]) -> list[Penalty]:
    one_sided = ContractDefect.ONE_SIDED_PENALTY in has
    high = ContractDefect.HIGH_PENALTY in has
    if rng.random() >= 0.8 and not (one_sided or high):
        return []
    cap = rng.choice((None, Decimal(5), Decimal(10)))
    # Different rates for the two sides would be a risk of its own.
    rate = rng.choice((Decimal("0.01"), Decimal("0.05"), Decimal("0.1")))
    penalties = [Penalty(payer, rate, "day", cap) for payer in ("supplier", "customer")]
    if rng.random() < 0.3:
        penalties.append(Penalty("supplier", Decimal(rng.choice((5, 10))), "once", None))
    if rng.random() < 0.5:
        rng.shuffle(penalties)
    if one_sided:
        payer = rng.choice(("supplier", "customer"))
        penalties = [p for p in penalties if p.payer == payer]
    if high:
        i = rng.choice([i for i, p in enumerate(penalties) if p.period == "day"])
        penalties[i] = replace(penalties[i], rate=Decimal(rng.choice(("0.3", "0.5", "1"))))
    return penalties


def _broken(party: ContractParty) -> ContractParty:
    return replace(party, tax_id=tax_ids.break_checksum(party.tax_id))


def _percent(value: Decimal) -> str:
    return format(value.normalize(), "f").replace(".", ",")


def _days(n: int, rng: random.Random) -> str:
    return f"{n} ({_DAY_WORDS[n]})" if rng.random() < 0.6 else str(n)


def _roles(kind: Kind) -> dict[str, str]:
    roles = {"supplier": kind.supplier, "customer": kind.customer}
    for side, role in list(roles.items()):
        roles[f"{side}_dat"] = _dative(role)
        roles[f"{side}_gen"] = _genitive(role)
    return roles


def _write_sections(contract: Contract, rng: random.Random, profile: Profile) -> None:
    kind = contract.kind
    roles = _roles(kind)
    country = "Российской Федерации" if profile.key == "ru" else "Республики Беларусь"
    contract.subject = kind.subject_clause.format(subject=rng.choice(kind.subjects), **roles)
    contract.sections = [
        ("Предмет договора", [contract.subject]),
        (
            "Права и обязанности сторон",
            [
                f"{kind.supplier} обязуется исполнить обязательства по Договору качественно и в "
                f"согласованные сроки.",
                f"{kind.customer} обязуется своевременно принять и оплатить {kind.obj_acc} в "
                f"порядке и сроки, предусмотренные Договором.",
            ],
        ),
        ("Цена и порядок расчётов", _price_section(contract, rng, profile, roles)),
        ("Ответственность сторон", _liability_section(contract, rng, roles, country)),
        ("Срок действия и расторжение договора", _term_section(contract, rng, roles)),
        (
            "Разрешение споров",
            [
                "Споры решаются путём переговоров. Срок ответа на претензию — 10 рабочих дней.",
                f"Споры, не урегулированные в претензионном порядке, передаются "
                f"{contract.jurisdiction}.",
            ],
        ),
        (
            "Прочие условия",
            [
                "Стороны освобождаются от ответственности за неисполнение обязательств, "
                "вызванное обстоятельствами непреодолимой силы.",
                "Изменения и дополнения к Договору действительны, если они совершены в "
                "письменной форме и подписаны обеими Сторонами.",
                "Договор составлен в двух экземплярах, имеющих равную юридическую силу, по "
                "одному для каждой из Сторон.",
            ],
        ),
    ]


def _price_section(
    contract: Contract, rng: random.Random, profile: Profile, roles: dict[str, str]
) -> list[str]:
    kind = contract.kind
    total, rate = contract.total_amount, contract.vat_rate
    currency = contract.currency or ""
    money = format_money(total, currency, profile) if total is not None else ""
    match contract.vat_style:
        case "framework":
            price = [
                f"Цена и количество {kind.obj} определяются в спецификациях (заявках), "
                f"являющихся неотъемлемой частью настоящего Договора."
            ]
        case "exempt":
            price = [
                f"Цена Договора составляет {money}. НДС не облагается в связи с применением "
                f"упрощённой системы налогообложения."
            ]
        case "included":
            assert total is not None
            assert rate is not None
            vat = (total * rate / (100 + rate)).quantize(CENT, ROUND_HALF_UP)
            price = [
                f"Цена Договора составляет {money}, в том числе НДС {_percent(rate)} % — "
                f"{format_money(vat, currency, profile)}"
            ]
        case _:
            assert rate is not None
            price = [f"Цена Договора составляет {money}, кроме того НДС {_percent(rate)} %."]
    if ContractDefect.PRICE_CHANGE in contract.defects:
        quote = (
            f"{kind.supplier} вправе в одностороннем порядке изменять цену {kind.obj}, уведомив "
            f"{roles['customer_gen']} не менее чем за 5 календарных дней до вступления новой "
            f"цены в силу."
        )
        price.append(quote)
        contract.risk_flags.append(RiskFlag("price_change", "customer", quote))
    prepayment, due = contract.prepayment_percent, contract.payment_due_days
    if prepayment == 100:
        price.append(
            f"{kind.customer} производит 100 % предварительную оплату {kind.obj} до начала "
            f"исполнения обязательств {roles['supplier_gen']}."
        )
    elif prepayment is not None:
        assert due is not None
        price.append(
            f"{kind.customer} перечисляет аванс в размере {_percent(prepayment)} % стоимости "
            f"{kind.obj} в течение 5 банковских дней с даты подписания Договора. Оставшуюся "
            f"часть {kind.customer} оплачивает в течение {_days(due, rng)} календарных дней с "
            f"даты {kind.acceptance}."
        )
    else:
        assert due is not None
        price.append(
            f"{kind.customer} оплачивает стоимость {kind.obj} в течение {_days(due, rng)} "
            f"календарных дней с даты {kind.acceptance}."
        )
    price.append(
        f"Оплата производится в безналичном порядке на расчётный счёт {roles['supplier_gen']}."
    )
    return price


def _liability_section(
    contract: Contract, rng: random.Random, roles: dict[str, str], country: str
) -> list[str]:
    liability = [_penalty_text(penalty, contract.kind, roles) for penalty in contract.penalties]
    if ContractDefect.UNLIMITED_LIABILITY in contract.defects:
        side = rng.choice(("supplier", "customer"))
        other = "customer" if side == "supplier" else "supplier"
        quote = (
            f"{roles[side]} возмещает {roles[other + '_dat']} все убытки, причинённые "
            f"неисполнением или ненадлежащим исполнением Договора, включая упущенную выгоду, "
            f"в полном объёме сверх неустойки и без ограничения размера."
        )
        liability.append(quote)
        contract.risk_flags.append(RiskFlag("unlimited_liability", side, quote))
    liability.append(
        f"В остальном Стороны несут ответственность в соответствии с законодательством {country}."
    )
    return liability


def _term_section(contract: Contract, rng: random.Random, roles: dict[str, str]) -> list[str]:
    date_style = rng.randrange(2)
    start, end = contract.start_date, contract.end_date
    if end is None:
        since = (
            f"действует с {contract_date(start, date_style)}"
            if start
            else "вступает в силу с момента его подписания и действует"
        )
        term = [f"Договор {since} до полного исполнения Сторонами своих обязательств."]
    elif start is None:
        term = [
            f"Договор вступает в силу с момента его подписания и действует до "
            f"{contract_date(end, date_style)}"
        ]
    else:
        term = [
            f"Договор действует с {contract_date(start, date_style)} по "
            f"{contract_date(end, date_style)}"
        ]
    if contract.auto_renewal:
        term.append(
            "Если ни одна из Сторон не менее чем за 30 календарных дней до окончания срока "
            "действия Договора не заявит о его прекращении, Договор считается продлённым на "
            "каждый следующий календарный год на тех же условиях."
        )
    notice = contract.termination_notice_days
    side = contract.unilateral_termination
    if side == "none":
        term.append(
            "Договор может быть расторгнут по соглашению Сторон или по решению суда в "
            "случаях, предусмотренных законодательством."
        )
        return term
    assert notice is not None
    if side == "both":
        term.append(
            f"Каждая из Сторон вправе в одностороннем порядке отказаться от исполнения "
            f"Договора, письменно уведомив другую Сторону не менее чем за {_days(notice, rng)} "
            f"календарных дней."
        )
        return term
    other = "customer" if side == "supplier" else "supplier"
    term.append(
        f"{roles[side]} вправе в одностороннем порядке отказаться от исполнения Договора, "
        f"письменно уведомив {roles[other + '_gen']} не менее чем за {_days(notice, rng)} "
        f"календарных дней. {roles[other]} не вправе отказаться от исполнения Договора в "
        f"одностороннем порядке."
    )
    return term


def _penalty_text(penalty: Penalty, kind: Kind, roles: dict[str, str]) -> str:
    cap = ""
    if penalty.cap is not None:
        cap = f", но не более {_percent(penalty.cap)} % от цены Договора"
    rate = _percent(penalty.rate)
    if penalty.period == "once":
        return (
            f"За передачу результата ненадлежащего качества {roles['supplier']} уплачивает "
            f"{roles['customer_dat']} штраф в размере {rate} % от стоимости {kind.obj}."
        )
    if penalty.payer == "supplier":
        return (
            f"В случае нарушения {kind.delay} {roles['supplier']} уплачивает "
            f"{roles['customer_dat']} пени в размере {rate} % от стоимости {kind.undelivered} "
            f"за каждый день просрочки{cap}."
        )
    return (
        f"В случае просрочки оплаты {roles['customer']} уплачивает {roles['supplier_dat']} пени "
        f"в размере {rate} % от неоплаченной суммы за каждый день просрочки{cap}."
    )


def _amount_str(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _party_truth(party: ContractParty) -> dict[str, Any]:
    return {
        "role": party.role,
        "name": party.name,
        "tax_id": party.tax_id,
        "address": party.address,
        "bank_account": party.bank_account,
    }


def contract_truth(contract: Contract) -> dict[str, Any]:
    """The printed values in the backend's contract schema."""
    return {
        "number": contract.number,
        "signed_date": contract.signed_date.isoformat(),
        "kind": contract.kind.key,
        "subject": contract.subject,
        "supplier": _party_truth(contract.supplier),
        "customer": _party_truth(contract.customer),
        "currency": contract.currency,
        "total_amount": _amount_str(contract.total_amount),
        "amount_includes_vat": contract.amount_includes_vat,
        "vat_rate": _amount_str(contract.vat_rate),
        "start_date": contract.start_date.isoformat() if contract.start_date else None,
        "end_date": contract.end_date.isoformat() if contract.end_date else None,
        "auto_renewal": contract.auto_renewal,
        "prepayment_percent": _amount_str(contract.prepayment_percent),
        "payment_due_days": contract.payment_due_days,
        "payment_terms": None,
        "penalties": [
            {
                "payer": p.payer,
                "rate_percent": _amount_str(p.rate),
                "period": p.period,
                "cap_percent": _amount_str(p.cap),
                "text": None,
            }
            for p in contract.penalties
        ],
        "jurisdiction": contract.jurisdiction,
        "termination_notice_days": contract.termination_notice_days,
        "unilateral_termination": contract.unilateral_termination,
        "risk_flags": [
            {"category": f.category, "against": f.against, "quote": f.quote, "note": None}
            for f in contract.risk_flags
        ],
    }


def contract_context(contract: Contract, rng: random.Random, profile: Profile) -> dict[str, Any]:
    kind = contract.kind
    style = rng.randrange(2)

    def preamble_party(party: ContractParty) -> str:
        if party.name.startswith("ИП "):
            return (
                f"{party.name}, действующий на основании записи в ЕГРИП, именуемый в "
                f"дальнейшем «{party.role}»"
            )
        return (
            f"{party.name}, в лице генерального директора {party.signer_gen}, действующего на "
            f"основании Устава, именуемое в дальнейшем «{party.role}»"
        )

    preamble = (
        f"{preamble_party(contract.supplier)}, с одной стороны, и "
        f"{preamble_party(contract.customer)}, с другой стороны, вместе именуемые «Стороны», "
        f"заключили настоящий Договор о нижеследующем:"
    )
    kpp_inline = rng.random() < 0.5

    def requisites(party: ContractParty) -> list[str]:
        lines = [party.name]
        if party.kpp and kpp_inline:
            lines.append(f"ИНН/КПП {party.tax_id}/{party.kpp}")
        else:
            lines.append(f"{profile.tax_id_label} {party.tax_id}")
            if party.kpp:
                lines.append(f"КПП {party.kpp}")
        lines.append(f"Адрес: {party.address}")
        if party.bank_account:
            if profile.key == "ru":
                lines += [
                    f"р/с {party.bank_account}",
                    f"в банке {rng.choice(('ПАО Сбербанк', 'АО «Альфа-Банк»', 'Банк ВТБ (ПАО)'))}",
                    f"БИК 04452{rng.randint(1000, 9999)}",
                    "к/с 30101810400000000225",
                ]
            else:
                lines += [f"р/с {party.bank_account}", "в ЗАО «Альфа-Банк», БИК ALFABY2X"]
        lines.append(f"______________ / {party.signer} /")
        return lines

    return {
        "lang": "ru",
        "labels": LABELS["ru"],
        "style": _style(rng),
        "title": f"{kind.title} № {contract.number}",
        "city": f"г. {contract.city}",
        "date": contract_date(contract.signed_date, style),
        "preamble": preamble,
        "sections": [
            (f"{i}. {title}", [f"{i}.{j}. {text}" for j, text in enumerate(paragraphs, start=1)])
            for i, (title, paragraphs) in enumerate(contract.sections, start=1)
        ],
        "requisites_title": f"{len(contract.sections) + 1}. Адреса и реквизиты сторон",
        "parties": [
            (kind.supplier, requisites(contract.supplier)),
            (kind.customer, requisites(contract.customer)),
        ],
    }
