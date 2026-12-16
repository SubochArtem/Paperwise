import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from faker import Faker
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from weasyprint import HTML

from generator.model import Invoice, LineColumn, Party
from generator.profiles import (
    CURRENCY_LABELS,
    Profile,
    contract_date,
    format_date,
    format_money,
    format_number,
    format_quantity,
    format_rate,
)

_C = LineColumn


@dataclass(frozen=True)
class InvoiceTemplate:
    name: str
    columns: tuple[LineColumn, ...]
    per_line_rate: bool  # the template prints a VAT rate per line, so rates may differ
    doc_type: str = "invoice"
    labels: Mapping[str, str] = field(default_factory=dict)  # overrides of LABELS["ru"]


TEMPLATES: dict[str, InvoiceTemplate] = {
    t.name: t
    for t in (
        InvoiceTemplate("classic", (_C.QUANTITY, _C.UNIT, _C.UNIT_PRICE, _C.NET_AMOUNT), False),
        InvoiceTemplate(
            "modern",
            (
                _C.QUANTITY,
                _C.UNIT_PRICE,
                _C.VAT_RATE,
                _C.NET_AMOUNT,
                _C.VAT_AMOUNT,
                _C.GROSS_AMOUNT,
            ),
            True,
        ),
        InvoiceTemplate(
            "minimal", (_C.QUANTITY, _C.UNIT, _C.UNIT_PRICE, _C.VAT_RATE, _C.NET_AMOUNT), True
        ),
    )
}

_ALL_COLUMNS = (
    _C.QUANTITY,
    _C.UNIT,
    _C.UNIT_PRICE,
    _C.NET_AMOUNT,
    _C.VAT_RATE,
    _C.VAT_AMOUNT,
    _C.GROSS_AMOUNT,
)

# Russian only: acts, UPDs and waybills are Russian-practice documents.
DOCUMENT_TEMPLATES: dict[str, InvoiceTemplate] = {
    t.name: t
    for t in (
        InvoiceTemplate(
            "act",
            (_C.QUANTITY, _C.UNIT, _C.UNIT_PRICE, _C.NET_AMOUNT),
            False,
            "act",
            {
                "title": "Акт № {number} от {date}",
                "supplier": "Исполнитель",
                "buyer": "Заказчик",
                "description": "Наименование работ, услуг",
                "thanks": "Вышеперечисленные услуги выполнены полностью и в срок. "
                "Заказчик претензий по объёму, качеству и срокам оказания услуг не имеет.",
                "director": "От исполнителя",
                "accountant": "От заказчика",
            },
        ),
        InvoiceTemplate(
            "upd",
            _ALL_COLUMNS,
            True,
            "upd",
            {
                "title": "Универсальный передаточный документ № {number} от {date}",
                "supplier": "Продавец",
                "buyer": "Покупатель",
                "description": "Наименование товара (описание работ, услуг)",
                "thanks": "Статус: 1 — счёт-фактура и передаточный документ (акт).",
                "director": "Руководитель организации",
                "accountant": "Главный бухгалтер",
            },
        ),
        InvoiceTemplate(
            "waybill",
            (_C.QUANTITY, _C.UNIT, _C.UNIT_PRICE, _C.NET_AMOUNT, _C.VAT_RATE, _C.GROSS_AMOUNT),
            True,
            "waybill",
            {
                "title": "Товарная накладная № {number} от {date}",
                "supplier": "Грузоотправитель",
                "buyer": "Грузополучатель",
                "description": "Наименование, характеристика, сорт, артикул товара",
                "thanks": "Груз принял, претензий по количеству и внешнему виду товара не имею.",
                "director": "Отпуск груза разрешил",
                "accountant": "Груз получил",
            },
        ),
    )
}

LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "invoice": "Счёт на оплату",
        "title": "Счёт на оплату № {number} от {date}",
        "number": "Номер",
        "date": "Дата",
        "due": "Оплатить до",
        "supplier": "Поставщик",
        "buyer": "Покупатель",
        "address": "Адрес",
        "account": "Р/с",
        "row": "№",
        "description": "Наименование товаров, работ, услуг",
        "quantity": "Кол-во",
        "unit": "Ед.",
        "unit_price": "Цена",
        "vat_rate": "Ставка НДС",
        "net_amount": "Сумма без НДС",
        "net_amount_short": "Сумма",
        "vat_amount": "Сумма НДС",
        "gross_amount": "Сумма с НДС",
        "subtotal": "Итого",
        "vat": "НДС ({rate})",
        "vat_any": "НДС",
        "no_vat": "Без налога (НДС)",
        "total": "Всего к оплате",
        "currency": "Валюта: {currency}",
        "director": "Руководитель",
        "accountant": "Бухгалтер",
        "thanks": "Оплата данного счёта означает согласие с условиями поставки товара.",
        "page": "Страница",
        "of": "из",
    },
    "en": {
        "invoice": "Invoice",
        "title": "Invoice {number} dated {date}",
        "number": "Invoice No.",
        "date": "Invoice date",
        "due": "Due date",
        "supplier": "From",
        "buyer": "Bill to",
        "address": "Address",
        "account": "IBAN",
        "row": "#",
        "description": "Description",
        "quantity": "Qty",
        "unit": "Unit",
        "unit_price": "Unit price",
        "vat_rate": "VAT %",
        "net_amount": "Net",
        "net_amount_short": "Amount",
        "vat_amount": "VAT",
        "gross_amount": "Total",
        "subtotal": "Subtotal",
        "vat": "VAT ({rate})",
        "vat_any": "VAT",
        "no_vat": "VAT exempt",
        "total": "Total due",
        "currency": "Currency: {currency}",
        "director": "Authorised signature",
        "accountant": "Accounts",
        "thanks": "Thank you for your business. Please quote the invoice number with your payment.",
        "page": "Page",
        "of": "of",
    },
    "de": {
        "invoice": "Rechnung",
        "title": "Rechnung Nr. {number} vom {date}",
        "number": "Rechnungsnr.",
        "date": "Rechnungsdatum",
        "due": "Zahlbar bis",
        "supplier": "Rechnungssteller",
        "buyer": "Rechnungsempfänger",
        "address": "Anschrift",
        "account": "IBAN",
        "row": "Pos.",
        "description": "Bezeichnung",
        "quantity": "Menge",
        "unit": "Einheit",
        "unit_price": "Einzelpreis",
        "vat_rate": "USt.",
        "net_amount": "Netto",
        "net_amount_short": "Betrag",
        "vat_amount": "USt.-Betrag",
        "gross_amount": "Brutto",
        "subtotal": "Nettobetrag",
        "vat": "zzgl. USt. ({rate})",
        "vat_any": "Umsatzsteuer",
        "no_vat": "Steuerfrei",
        "total": "Gesamtbetrag",
        "currency": "Währung: {currency}",
        "director": "Geschäftsführung",
        "accountant": "Buchhaltung",
        "thanks": "Vielen Dank für Ihren Auftrag. Bitte bei Zahlung die Rechnungsnummer angeben.",
        "page": "Seite",
        "of": "von",
    },
}

OTHER_TITLES: dict[str, tuple[str, ...]] = {
    "ru": ("Договор поставки № {number}", "Коммерческое предложение", "Письмо № {number}"),
    "en": ("Service Agreement No. {number}", "Commercial Proposal", "Letter of Intent"),
    "de": ("Dienstleistungsvertrag Nr. {number}", "Angebot", "Auftragsbestätigung"),
}

FONTS = (
    '"Liberation Sans", "DejaVu Sans", sans-serif',
    '"Noto Sans", "DejaVu Sans", sans-serif',
    '"Liberation Serif", "DejaVu Serif", serif',
    '"DejaVu Sans", sans-serif',
)
ACCENTS = ("#1f4e79", "#2e7d32", "#6a1b9a", "#b71c1c", "#37474f", "#e65100", "#00695c")

_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def _style(rng: random.Random) -> dict[str, Any]:
    return {
        "font": rng.choice(FONTS),
        "font_size": rng.choice((8.5, 9, 9.5, 10, 10.5)),
        "accent": rng.choice(ACCENTS),
    }


def _party(party: Party) -> dict[str, str | None]:
    return {
        "name": party.name,
        "tax_id": party.tax_id,
        "address": party.address,
        "bank_account": party.bank_account,
    }


def _cell(column: LineColumn, value: Any, profile: Profile) -> str:
    if value is None:
        return "—"
    match column:
        case LineColumn.QUANTITY:
            return format_quantity(value, profile)
        case LineColumn.UNIT:
            return str(value)
        case LineColumn.VAT_RATE:
            return format_rate(value)
        case _:
            return format_number(value, profile)


_CONTRACT_KINDS = {
    "invoice": ("Договор", "Договор поставки", "Договор купли-продажи"),
    "act": (
        "Договор",
        "Договор оказания услуг",
        "Договор подряда",
        "Договор возмездного оказания услуг",
    ),
    "upd": ("Договор", "Договор поставки"),
    "waybill": ("Договор поставки", "Договор"),
}
_BASIS_LABELS = {
    "upd": ("Основание передачи (сдачи) / получения (приемки)", "Основание передачи"),
}
_TITLE_PREFIXES = ("по договору", "к договору")
# Templates without a printed title (the band shows only the word "Invoice").
_NO_TITLE = frozenset({"modern"})


def reference_context(
    invoice: Invoice, template: InvoiceTemplate, rng: random.Random
) -> dict[str, Any]:
    """Prints the invoice's contract reference where real documents put it: an "Основание"
    row, the title or a sentence of the text. Overrides of `invoice_context` keys."""
    if invoice.contract_number is None or invoice.contract_date is None:
        return {}
    sign = rng.choice(("№ ", "№ ", "№", "N "))
    signed = contract_date(invoice.contract_date, rng.randrange(3))
    reference = f"{sign}{invoice.contract_number} от {signed}"
    placements = ["basis", "basis", "text"]
    if template.name not in _NO_TITLE:
        placements.append("title")
    match rng.choice(placements):
        case "basis":
            kind = rng.choice(_CONTRACT_KINDS[template.doc_type])
            label = rng.choice(_BASIS_LABELS.get(template.doc_type, ("Основание",)))
            return {"basis": (label, f"{kind} {reference}")}
        case "title":
            return {"title_suffix": f" {rng.choice(_TITLE_PREFIXES)} {reference}"}
        case _:
            verb = "Услуги оказаны" if template.doc_type == "act" else "Поставка осуществляется"
            return {"note": f"{verb} по договору {reference}."}


def invoice_context(
    invoice: Invoice,
    template: InvoiceTemplate,
    profile: Profile,
    rng: random.Random,
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    labels = LABELS[profile.language] | dict(template.labels)
    date_style = rng.randrange(2)

    def fmt_date(value: date) -> str:
        return format_date(value, profile, date_style)

    def money(value: Decimal) -> str:
        return format_money(value, invoice.currency, profile)

    header_labels = labels | {}
    if LineColumn.VAT_RATE not in template.columns:
        header_labels["net_amount"] = labels["net_amount_short"]
    rows = [
        [str(i), line.description]
        + [_cell(c, getattr(line, c.value), profile) for c in template.columns]
        for i, line in enumerate(invoice.lines, start=1)
    ]

    totals: list[tuple[str, str]] = [(labels["subtotal"], money(invoice.net_total))]
    rates = invoice.vat_rates
    if invoice.vat_total is None:
        totals.append((labels["no_vat"], "—"))
    elif len(rates) == 1 and (rate := next(iter(rates))) is not None:
        totals.append((labels["vat"].format(rate=format_rate(rate)), money(invoice.vat_total)))
    else:
        totals.append((labels["vat_any"], money(invoice.vat_total)))
    totals.append((labels["total"], money(invoice.gross_total)))

    reference = reference or {}
    if note := reference.get("note"):
        header_labels["thanks"] = f"{note} {labels['thanks']}"
    title = labels["title"].format(number=invoice.number, date=fmt_date(invoice.issue_date))
    return {
        "lang": profile.language,
        "labels": header_labels,
        "style": _style(rng),
        "title": title + reference.get("title_suffix", ""),
        "basis": reference.get("basis"),
        "number": invoice.number,
        "issue_date": fmt_date(invoice.issue_date),
        "due_date": fmt_date(invoice.due_date) if invoice.due_date else None,
        "supplier": _party(invoice.supplier),
        "buyer": _party(invoice.buyer),
        "tax_id_label": profile.tax_id_label,
        "currency": CURRENCY_LABELS[profile.language][invoice.currency]
        if profile.language != "en"
        else invoice.currency,
        "columns": [c.value for c in template.columns],
        "rows": rows,
        "totals": totals,
    }


def other_context(
    fake: Faker, profile: Profile, rng: random.Random, reference_date: date
) -> dict[str, Any]:
    labels = LABELS[profile.language]
    title = rng.choice(OTHER_TITLES[profile.language]).format(number=rng.randint(1, 999))
    return {
        "lang": profile.language,
        "labels": labels,
        "style": _style(rng),
        "title": title,
        "date": format_date(reference_date, profile, rng.randrange(2)),
        "city": fake.city(),
        "sender": fake.company(),
        "recipient": fake.company(),
        "tax_id_label": profile.tax_id_label,
        "sender_tax_id": profile.supplier_tax_id(rng),
        "paragraphs": fake.paragraphs(nb=rng.randint(4, 9)),
        "signer": fake.name(),
    }


def render_pdf(template_name: str, context: dict[str, Any]) -> bytes:
    html = _ENV.get_template(f"{template_name}.html.j2").render(**context)
    pdf: bytes = HTML(string=html).write_pdf()
    return pdf
