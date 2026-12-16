from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.shared.llm import LLMUsage

PDF_MIME_TYPE = "application/pdf"
IMAGE_MIME_TYPES = frozenset({"image/png", "image/jpeg"})

MIN_TEXT_LAYER_CHARS = 50
# Fonts without a ToUnicode map extract as U+FFFD; such a text layer is unusable.
MAX_UNREADABLE_CHAR_SHARE = 0.1
POINTS_PER_INCH = 72
# A real invoice page has a few thousand characters; a crafted text layer must not inflate the
# paid prompt.
MAX_PAGE_TEXT_CHARS = 12_000


class PageMode(StrEnum):
    TEXT = "text"
    IMAGE = "image"


def page_mode(text: str) -> PageMode:
    chars = [c for c in text if not c.isspace()]
    if len(chars) < MIN_TEXT_LAYER_CHARS:
        return PageMode.IMAGE
    unreadable = sum(1 for c in chars if c == "�")
    if unreadable / len(chars) > MAX_UNREADABLE_CHAR_SHARE:
        return PageMode.IMAGE
    return PageMode.TEXT


def render_zoom(width_pt: float, height_pt: float, *, dpi: int, max_side_px: int) -> float:
    zoom = dpi / POINTS_PER_INCH
    longest = max(width_pt, height_pt)
    if longest <= 0:
        return zoom
    return min(zoom, max_side_px / longest)


def clip_page_text(text: str) -> str:
    return text.strip()[:MAX_PAGE_TEXT_CHARS]


def page_heading(number: int, page_count: int) -> str:
    return f"--- Page {number} of {page_count} ---"


class InputMode(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    MIXED = "mixed"


def input_mode(page_modes: Sequence[PageMode]) -> InputMode:
    modes = set(page_modes)
    if modes == {PageMode.TEXT}:
        return InputMode.TEXT
    if modes == {PageMode.IMAGE}:
        return InputMode.IMAGE
    return InputMode.MIXED


_GROUPING_CHARS = str.maketrans(
    "", "", " '\N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}\N{THIN SPACE}"
)


def normalize_amount(value: object) -> object:
    """Turns `1 250,50` or `1.250,50` into `1250.50`; non-strings are left to Pydantic."""
    if not isinstance(value, str):
        return value
    text = value.translate(_GROUPING_CHARS)
    if not text:
        return None
    comma, dot = text.rfind(","), text.rfind(".")
    if comma > dot:
        text = text.replace(".", "").replace(",", ".")
    elif comma != -1:
        text = text.replace(",", "")
    return text


def normalize_rate(value: object) -> object:
    if isinstance(value, str):
        value = value.strip().removesuffix("%")
    return normalize_amount(value)


TOKENS_PER_PRICE_UNIT = 1_000_000
COST_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True)
class TokenPrices:
    """Prices per million tokens."""

    input: Decimal
    cached_input: Decimal
    output: Decimal


def llm_cost(usage: LLMUsage, prices: TokenPrices) -> Decimal:
    # Cached tokens are a part of input_tokens, billed at their own rate.
    cached = min(usage.cached_input_tokens, usage.input_tokens)
    total = (
        (usage.input_tokens - cached) * prices.input
        + cached * prices.cached_input
        + usage.output_tokens * prices.output
    )
    return (total / TOKENS_PER_PRICE_UNIT).quantize(COST_QUANTUM)


# A supplier needs this many approved invoices before they are shown to the model.
SUPPLIER_MEMORY_MIN_APPROVED = 2
SUPPLIER_MEMORY_EXAMPLE_COUNT = 2
