from dataclasses import dataclass

import pymupdf

from app.modules.extraction.domain import (
    IMAGE_MIME_TYPES,
    PDF_MIME_TYPE,
    PageMode,
    clip_page_text,
    page_heading,
    page_mode,
    render_zoom,
)
from app.shared.llm import ContentPart, ImagePart, TextPart

RENDER_MIME_TYPE = "image/jpeg"
JPEG_QUALITY = 85


class DocumentContentError(Exception):
    """The file cannot be turned into LLM input; retrying will not help."""


@dataclass(frozen=True)
class DocumentContent:
    page_count: int
    page_modes: tuple[PageMode, ...]
    parts: tuple[ContentPart, ...]


def load_document_content(
    data: bytes, mime_type: str, *, max_pages: int, dpi: int, max_side_px: int
) -> DocumentContent:
    """CPU-bound: call via `asyncio.to_thread` from async code."""
    if mime_type in IMAGE_MIME_TYPES:
        return DocumentContent(
            page_count=1,
            page_modes=(PageMode.IMAGE,),
            parts=(ImagePart(data=data, mime_type=mime_type),),
        )
    if mime_type != PDF_MIME_TYPE:
        raise DocumentContentError(f"Unsupported file type: {mime_type}")

    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as e:
        raise DocumentContentError(f"Cannot open PDF: {e}") from e
    with pdf:
        if pdf.needs_pass:
            raise DocumentContentError("PDF is password-protected")
        page_count = pdf.page_count
        if page_count == 0:
            raise DocumentContentError("PDF has no pages")
        if page_count > max_pages:
            raise DocumentContentError(f"PDF has {page_count} pages, the limit is {max_pages}")

        modes: list[PageMode] = []
        parts: list[ContentPart] = []
        for index in range(page_count):
            page = pdf[index]
            heading = page_heading(index + 1, page_count)
            text = page.get_text(sort=False)
            mode = page_mode(text)
            modes.append(mode)
            if mode is PageMode.TEXT:
                parts.append(TextPart(f"{heading}\n{clip_page_text(text)}"))
                continue
            zoom = render_zoom(page.rect.width, page.rect.height, dpi=dpi, max_side_px=max_side_px)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            parts.append(TextPart(heading))
            parts.append(
                ImagePart(
                    data=pixmap.tobytes("jpeg", jpg_quality=JPEG_QUALITY),
                    mime_type=RENDER_MIME_TYPE,
                )
            )
    return DocumentContent(page_count=page_count, page_modes=tuple(modes), parts=tuple(parts))
