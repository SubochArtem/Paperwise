from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from html import escape

from app.modules.documents.public import DocumentStatus
from app.modules.notifications.domain import Language, shorten


@dataclass(frozen=True)
class Texts:
    not_linked: str
    link_invalid: str
    linked: str
    help: str
    received: str
    duplicate: str
    too_large: str
    unsupported: str
    empty: str
    quota_exceeded: str
    daily_limit: str
    download_failed: str
    review_required: str
    extraction_failed: str
    export_failed: str
    approved_auto: str
    approved_reviewed: str
    rejected: str
    contract_expiring: str
    contract_label: Callable[[str | None, str | None], str]
    days_left: Callable[[int], str]
    format_date: Callable[[date], str]
    open_document: str
    open_original: str
    open_review: str
    open_exports: str
    open_contract: str
    buy_documents: str
    statuses: dict[DocumentStatus, str]


_S = DocumentStatus


def _contract_label(
    noun: str, number_sign: str, with_: str, number: str | None, supplier: str | None
) -> str:
    """Escaped label such as `Contract No. 17 with <b>LLC Vector</b>`."""
    label = noun
    if number:
        label += f" {number_sign} {escape(number)}"
    if supplier:
        label += f" {with_} <b>{escape(supplier)}</b>"
    return label


def _ru_days(days: int) -> str:
    if days % 100 in range(11, 15):
        return "дней"
    return {1: "день", 2: "дня", 3: "дня", 4: "дня"}.get(days % 10, "дней")


EN = Texts(
    not_linked=(
        "This chat is not linked to a Paperwise account. Open Paperwise → Settings → Telegram "
        "and press “Connect Telegram”."
    ),
    link_invalid=(
        "This link is invalid or has expired. Create a new one in Paperwise → Settings → Telegram."
    ),
    linked=(
        "Done, this chat is linked to your Paperwise account. Send me invoices as PDF, PNG or "
        "JPEG files or photos. I will also let you know when documents need attention."
    ),
    help="Send me invoices as PDF, PNG or JPEG files or photos.",
    received="Got <b>{filename}</b>, processing it. I will report the result here.",
    duplicate="<b>{filename}</b> was received earlier. Current status: {status}.",
    too_large="The file is too large: the limit is {limit_mb} MB.",
    unsupported="Only PDF, PNG and JPEG files are supported.",
    empty="The file is empty.",
    quota_exceeded="All {limit} demo documents are used, so this file was not taken in.",
    daily_limit="The demo has reached today's document limit. Please try again tomorrow.",
    download_failed="Could not download the file from Telegram. Please send it again.",
    review_required="📝 <b>{filename}</b> needs review.",
    extraction_failed="⚠️ Could not process <b>{filename}</b>: {reason}",
    export_failed="⚠️ Export of <b>{filename}</b> failed: {reason}",
    approved_auto="✅ <b>{filename}</b> was approved automatically.",
    approved_reviewed="✅ <b>{filename}</b> was approved after review.",
    rejected="❌ <b>{filename}</b> was rejected: {reason}",
    contract_expiring="⏳ {contract} ends on {end_date}, {days_left}.",
    contract_label=lambda number, supplier: _contract_label(
        "Contract", "No.", "with", number, supplier
    ),
    days_left=lambda days: "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days",
    format_date=lambda value: value.isoformat(),
    open_document="Open document",
    open_original="Open the original",
    open_review="Open review",
    open_exports="Open failed exports",
    open_contract="Open contract",
    buy_documents="Buy documents",
    statuses={
        _S.RECEIVED: "received",
        _S.EXTRACTING: "extracting data",
        _S.VALIDATING: "validating",
        _S.NEEDS_REVIEW: "needs review",
        _S.APPROVED: "approved",
        _S.REJECTED: "rejected",
        _S.EXPORTED: "exported",
        _S.FAILED: "failed",
    },
)

RU = Texts(
    not_linked=(
        "Этот чат не привязан к аккаунту Paperwise. Откройте Paperwise → Настройки → Telegram "
        "и нажмите «Подключить Telegram»."
    ),
    link_invalid=(
        "Ссылка недействительна или устарела. Создайте новую в Paperwise → Настройки → Telegram."
    ),
    linked=(
        "Готово, чат привязан к вашему аккаунту Paperwise. Присылайте счета файлами PDF, PNG, "
        "JPEG или фото. Я также сообщу, когда документам нужно внимание."
    ),
    help="Присылайте счета файлами PDF, PNG, JPEG или фото.",
    received="Получил <b>{filename}</b>, обрабатываю. Результат пришлю сюда.",
    duplicate="<b>{filename}</b> уже был получен раньше. Текущий статус: {status}.",
    too_large="Файл слишком большой: максимум {limit_mb} МБ.",
    unsupported="Поддерживаются только файлы PDF, PNG и JPEG.",
    empty="Файл пустой.",
    quota_exceeded="Все {limit} демо-документов использованы, файл не принят.",
    daily_limit="Демо достигло дневного лимита документов. Попробуйте завтра.",
    download_failed="Не удалось скачать файл из Telegram. Пришлите его ещё раз.",
    review_required="📝 <b>{filename}</b> нужно проверить.",
    extraction_failed="⚠️ Не удалось обработать <b>{filename}</b>: {reason}",
    export_failed="⚠️ Экспорт <b>{filename}</b> не удался: {reason}",
    approved_auto="✅ <b>{filename}</b> одобрен автоматически.",
    approved_reviewed="✅ <b>{filename}</b> одобрен после проверки.",
    rejected="❌ <b>{filename}</b> отклонён: {reason}",
    contract_expiring="⏳ {contract} заканчивается {end_date}, {days_left}.",
    contract_label=lambda number, supplier: _contract_label("Договор", "№", "с", number, supplier),
    days_left=lambda days: (
        "сегодня" if days == 0 else "завтра" if days == 1 else f"через {days} {_ru_days(days)}"
    ),
    format_date=lambda value: value.strftime("%d.%m.%Y"),
    open_document="Открыть документ",
    open_original="Открыть оригинал",
    open_review="Открыть проверку",
    open_exports="Открыть ошибки экспорта",
    open_contract="Открыть договор",
    buy_documents="Купить документы",
    statuses={
        _S.RECEIVED: "получен",
        _S.EXTRACTING: "извлечение данных",
        _S.VALIDATING: "проверка правил",
        _S.NEEDS_REVIEW: "нужна проверка",
        _S.APPROVED: "одобрен",
        _S.REJECTED: "отклонён",
        _S.EXPORTED: "экспортирован",
        _S.FAILED: "ошибка",
    },
)

_TEXTS: dict[str, Texts] = {"en": EN, "ru": RU}


def texts(language: Language | str) -> Texts:
    return _TEXTS.get(language, EN)


def render(template: str, **values: object) -> str:
    """Fills a template, escaping values for Telegram HTML and shortening free-text reasons."""
    escaped = {
        key: escape(shorten(value) if key == "reason" else value)
        if isinstance(value, str)
        else value
        for key, value in values.items()
    }
    return template.format(**escaped)


def with_link(text: str, url: str, label: str) -> str:
    return f'{text}\n<a href="{escape(url)}">{escape(label)}</a>'
