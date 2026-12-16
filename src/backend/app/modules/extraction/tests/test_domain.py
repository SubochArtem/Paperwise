from decimal import Decimal

import pytest

from app.modules.extraction.domain import (
    MAX_PAGE_TEXT_CHARS,
    MIN_TEXT_LAYER_CHARS,
    InputMode,
    PageMode,
    TokenPrices,
    clip_page_text,
    input_mode,
    llm_cost,
    normalize_amount,
    normalize_rate,
    page_heading,
    page_mode,
    render_zoom,
)
from app.shared.llm import LLMUsage


def test_page_with_enough_text_is_sent_as_text() -> None:
    assert page_mode("Invoice No 42 " * 10) is PageMode.TEXT


@pytest.mark.parametrize("text", ["", "   \n\t ", "Page 1", "x" * (MIN_TEXT_LAYER_CHARS - 1)])
def test_page_with_little_text_is_rendered(text: str) -> None:
    assert page_mode(text) is PageMode.IMAGE


def test_whitespace_does_not_count_as_text() -> None:
    assert page_mode(" ".join("x" * (MIN_TEXT_LAYER_CHARS - 1))) is PageMode.IMAGE


def test_page_with_unmapped_glyphs_is_rendered() -> None:
    assert page_mode("Invoice " * 10 + "�" * 20) is PageMode.IMAGE


def test_few_unmapped_glyphs_are_tolerated() -> None:
    assert page_mode("Invoice " * 10 + "�") is PageMode.TEXT


def test_zoom_follows_dpi_for_regular_pages() -> None:
    assert render_zoom(595, 842, dpi=144, max_side_px=2000) == 2.0


def test_zoom_is_capped_for_large_pages() -> None:
    zoom = render_zoom(2000, 4000, dpi=150, max_side_px=2000)
    assert zoom == 0.5


def test_zoom_for_degenerate_page() -> None:
    assert render_zoom(0, 0, dpi=72, max_side_px=2000) == 1.0


def test_page_heading() -> None:
    assert page_heading(2, 3) == "--- Page 2 of 3 ---"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1250.50", "1250.50"),
        ("1 250,50", "1250.50"),
        ("1\N{NO-BREAK SPACE}250,50", "1250.50"),
        ("1.250,50", "1250.50"),
        ("1,250.50", "1250.50"),
        ("1'250.50", "1250.50"),
        ("12,5", "12.5"),
        ("", None),
        (" ", None),
        (12.5, 12.5),
        (None, None),
    ],
)
def test_normalize_amount(value: object, expected: object) -> None:
    assert normalize_amount(value) == expected


@pytest.mark.parametrize(("value", "expected"), [("20%", "20"), (" 10 % ", "10"), ("0", "0")])
def test_normalize_rate(value: str, expected: str) -> None:
    assert normalize_rate(value) == expected


@pytest.mark.parametrize(
    ("modes", "expected"),
    [
        ([PageMode.TEXT, PageMode.TEXT], InputMode.TEXT),
        ([PageMode.IMAGE], InputMode.IMAGE),
        ([PageMode.TEXT, PageMode.IMAGE], InputMode.MIXED),
    ],
)
def test_input_mode(modes: list[PageMode], expected: InputMode) -> None:
    assert input_mode(modes) is expected


PRICES = TokenPrices(input=Decimal("0.30"), cached_input=Decimal("0.03"), output=Decimal("1.20"))


def test_llm_cost_bills_cached_input_at_its_own_rate() -> None:
    usage = LLMUsage(input_tokens=1000, cached_input_tokens=400, output_tokens=500)

    # 600 * 0.30 + 400 * 0.03 + 500 * 1.20 = 792 per million tokens
    assert llm_cost(usage, PRICES) == Decimal("0.000792")


def test_llm_cost_is_rounded_to_millionths() -> None:
    usage = LLMUsage(input_tokens=1, cached_input_tokens=0, output_tokens=0)

    assert llm_cost(usage, PRICES) == Decimal("0.000000")
    assert llm_cost(usage, PRICES).as_tuple().exponent == -6


def test_clip_page_text() -> None:
    assert clip_page_text("  Invoice 42\n") == "Invoice 42"
    assert clip_page_text("x" * (MAX_PAGE_TEXT_CHARS + 100)) == "x" * MAX_PAGE_TEXT_CHARS
