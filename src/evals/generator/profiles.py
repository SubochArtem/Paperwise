import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from generator import tax_ids


@dataclass(frozen=True)
class CatalogItem:
    description: str
    unit: str
    min_price: int
    max_price: int
    fractional_quantity: bool = False


@dataclass(frozen=True)
class Profile:
    """A country preset: language, currencies, VAT rates, tax IDs and number formats."""

    key: str
    language: str
    faker_locale: str
    currencies: tuple[str, ...]
    vat_rates: tuple[Decimal | None, ...]
    tax_id_label: str
    supplier_tax_id: Callable[[random.Random], str]
    buyer_tax_id: Callable[[random.Random], str]
    has_checksum: bool
    decimal_sep: str
    group_sep: str
    bank_account: Callable[[random.Random], str]
    number_formats: tuple[str, ...]


def _ru_account(rng: random.Random) -> str:
    return "40702810" + "".join(str(rng.randint(0, 9)) for _ in range(12))


def _by_account(rng: random.Random) -> str:
    return (
        "BY"
        + f"{rng.randint(10, 99)}"
        + "ALFA3012"
        + "".join(str(rng.randint(0, 9)) for _ in range(16))
    )


def _iban(country: str, bban_length: int) -> Callable[[random.Random], str]:
    def make(rng: random.Random) -> str:
        bban = "".join(str(rng.randint(0, 9)) for _ in range(bban_length))
        return f"{country}{rng.randint(10, 99)}{bban}"

    return make


def _ru_buyer_tax_id(rng: random.Random) -> str:
    return tax_ids.inn12(rng) if rng.random() < 0.2 else tax_ids.inn10(rng)


PROFILES: dict[str, Profile] = {
    "ru": Profile(
        key="ru",
        language="ru",
        faker_locale="ru_RU",
        currencies=("RUB",),
        vat_rates=(Decimal(20), Decimal(20), Decimal(20), Decimal(10), None),
        tax_id_label="ИНН",
        supplier_tax_id=tax_ids.inn10,
        buyer_tax_id=_ru_buyer_tax_id,
        has_checksum=True,
        decimal_sep=",",
        group_sep=" ",
        bank_account=_ru_account,
        number_formats=("{n}", "СЧ-{n:06d}", "{n}/{yy}"),
    ),
    "by": Profile(
        key="by",
        language="ru",
        faker_locale="ru_RU",
        currencies=("BYN",),
        vat_rates=(Decimal(20), Decimal(20), Decimal(10)),
        tax_id_label="УНП",
        supplier_tax_id=tax_ids.unp,
        buyer_tax_id=tax_ids.unp,
        has_checksum=True,
        decimal_sep=",",
        group_sep=" ",
        bank_account=_by_account,
        number_formats=("{n}", "{n:04d}-{yy}"),
    ),
    "en": Profile(
        key="en",
        language="en",
        faker_locale="en_GB",
        currencies=("GBP", "GBP", "EUR", "USD"),
        vat_rates=(Decimal(20), Decimal(20), Decimal(5), Decimal(0)),
        tax_id_label="VAT No.",
        supplier_tax_id=lambda rng: tax_ids.vat_id(rng, "GB"),
        buyer_tax_id=lambda rng: tax_ids.vat_id(rng, "GB"),
        has_checksum=False,
        decimal_sep=".",
        group_sep=",",
        bank_account=_iban("GB", 18),
        number_formats=("INV-{yyyy}-{n:04d}", "{n:05d}", "INV{n}"),
    ),
    "de": Profile(
        key="de",
        language="de",
        faker_locale="de_DE",
        currencies=("EUR",),
        vat_rates=(Decimal(19), Decimal(19), Decimal(7)),
        tax_id_label="USt-IdNr.",
        supplier_tax_id=lambda rng: tax_ids.vat_id(rng, "DE"),
        buyer_tax_id=lambda rng: tax_ids.vat_id(rng, "DE"),
        has_checksum=False,
        decimal_sep=",",
        group_sep=".",
        bank_account=_iban("DE", 18),
        number_formats=("RE-{yyyy}-{n:04d}", "{yyyy}{n:04d}", "R{n:05d}"),
    ),
}


CATALOGS: dict[str, tuple[CatalogItem, ...]] = {
    "ru": (
        CatalogItem("Бумага офисная А4, 500 листов", "пач", 280, 520),
        CatalogItem("Картридж лазерный HP 85A", "шт", 2400, 6500),
        CatalogItem("Ручка шариковая синяя", "шт", 15, 90),
        CatalogItem("Папка-регистратор 75 мм", "шт", 150, 420),
        CatalogItem('Монитор 27" IPS', "шт", 14000, 32000),
        CatalogItem("Клавиатура беспроводная", "шт", 900, 4500),
        CatalogItem("Услуги по технической поддержке", "ч", 1200, 3500, fractional_quantity=True),
        CatalogItem("Доставка груза по городу", "усл", 500, 3000),
        CatalogItem("Аренда офисного помещения за месяц", "мес", 45000, 180000),
        CatalogItem("Вода питьевая 19 л", "шт", 250, 450),
        CatalogItem("Кофе зерновой 1 кг", "кг", 1200, 2800, fractional_quantity=True),
        CatalogItem(
            "Разработка программного обеспечения", "ч", 2000, 6000, fractional_quantity=True
        ),
        CatalogItem("Кабель витая пара Cat.6", "м", 25, 70, fractional_quantity=True),
        CatalogItem("Обслуживание кондиционеров", "усл", 2500, 9000),
        CatalogItem("Канцелярский набор", "компл", 600, 2200),
        CatalogItem("Лицензия на антивирус, 1 год", "шт", 1500, 4000),
    ),
    "en": (
        CatalogItem("A4 copy paper, 500 sheets", "ream", 4, 9),
        CatalogItem("Laser toner cartridge", "pcs", 35, 120),
        CatalogItem("Ballpoint pens, box of 50", "box", 6, 18),
        CatalogItem("Lever arch file", "pcs", 2, 7),
        CatalogItem("27-inch monitor", "pcs", 180, 420),
        CatalogItem("Wireless keyboard", "pcs", 20, 80),
        CatalogItem("IT support", "h", 45, 120, fractional_quantity=True),
        CatalogItem("Courier delivery", "service", 12, 60),
        CatalogItem("Office rent, monthly", "month", 900, 4500),
        CatalogItem("Software development", "h", 60, 150, fractional_quantity=True),
        CatalogItem("Coffee beans, 1 kg", "kg", 18, 40, fractional_quantity=True),
        CatalogItem("Cleaning services", "visit", 80, 250),
        CatalogItem("Cat6 network cable", "m", 1, 3, fractional_quantity=True),
        CatalogItem("Annual antivirus licence", "pcs", 25, 70),
    ),
    "de": (
        CatalogItem("Kopierpapier A4, 500 Blatt", "Pck.", 4, 9),
        CatalogItem("Tonerkartusche schwarz", "Stk.", 35, 120),
        CatalogItem("Kugelschreiber blau, 50er Pack", "Pck.", 6, 18),
        CatalogItem("Ordner breit", "Stk.", 2, 7),
        CatalogItem("Monitor 27 Zoll", "Stk.", 180, 420),
        CatalogItem("Funktastatur", "Stk.", 20, 80),
        CatalogItem("IT-Support", "Std.", 45, 120, fractional_quantity=True),
        CatalogItem("Kurierdienst", "pauschal", 12, 60),
        CatalogItem("Büromiete, monatlich", "Monat", 900, 4500),
        CatalogItem("Softwareentwicklung", "Std.", 60, 150, fractional_quantity=True),
        CatalogItem("Kaffeebohnen 1 kg", "kg", 18, 40, fractional_quantity=True),
        CatalogItem("Unterhaltsreinigung", "Einsatz", 80, 250),
        CatalogItem("Netzwerkkabel Cat6", "m", 1, 3, fractional_quantity=True),
    ),
}

CURRENCY_LABELS: dict[str, dict[str, str]] = {
    "ru": {"RUB": "руб.", "BYN": "бел. руб."},
    "en": {"GBP": "£", "EUR": "€", "USD": "$"},
    "de": {"EUR": "€"},
}

_MONTHS = {
    "ru": (
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ),
    "en": (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
    "de": (
        "Januar", "Februar", "März", "April", "Mai", "Juni",
        "Juli", "August", "September", "Oktober", "November", "Dezember",
    ),
}  # fmt: skip


def format_number(value: Decimal, profile: Profile, places: int = 2) -> str:
    text = f"{value:,.{places}f}"
    return (
        text.replace(",", "\0").replace(".", profile.decimal_sep).replace("\0", profile.group_sep)
    )


def format_quantity(value: Decimal, profile: Profile) -> str:
    places = 0 if value == value.to_integral_value() else 2
    text = format_number(value, profile, places)
    if places:
        text = text.rstrip("0")
    return text


def format_money(value: Decimal, currency: str, profile: Profile) -> str:
    number = format_number(value, profile)
    label = CURRENCY_LABELS[profile.language][currency]
    if profile.language == "en":
        return f"{label}{number}"
    return f"{number} {label}"


def format_rate(value: Decimal) -> str:
    return f"{value.normalize():f}%"


def format_date(value: date, profile: Profile, style: int) -> str:
    month = _MONTHS[profile.language][value.month - 1]
    match profile.language, style % 2:
        case "ru", 0:
            return value.strftime("%d.%m.%Y")
        case "ru", _:
            return f"{value.day} {month} {value.year} г."
        case "de", 0:
            return value.strftime("%d.%m.%Y")
        case "de", _:
            return f"{value.day}. {month} {value.year}"
        case _, 0:
            return f"{value.day} {month[:3]} {value.year}"
        case _:
            return f"{month} {value.day}, {value.year}"


def contract_date(value: date, style: int) -> str:
    """Russian contract-style dates; style 2 is the plain form used in "Основание" fields."""
    match style % 3:
        case 0:
            return f"{value:%d.%m.%Y} г."
        case 1:
            return f"«{value.day:02d}» {_MONTHS['ru'][value.month - 1]} {value.year} г."
        case _:
            return f"{value:%d.%m.%Y}"
