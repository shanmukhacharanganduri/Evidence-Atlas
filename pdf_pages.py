"""Reading and rendering single PDF pages for the source viewer.

MuPDF is not thread-safe while the web server handles requests on several threads, so every use of it goes
through one lock.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
SCALE = 1.65
WINDOW = 5  # words searched together when locating a statement
MAX_HITS_PER_TERM = 8
HIGHLIGHT = (1, 0.79, 0.15)


@dataclass(frozen=True)
class RenderedPage:
    data: bytes
    media_type: str
    highlight: str  # "statement" | "terms" | "none": what the yellow marks show
    position: float = 0.0  # how far down the page the first mark is, from 0 (top) to 1 (bottom)


def _open(source: Path | bytes) -> Any:
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    return pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(source)


def page_count(source: Path | bytes) -> int:
    with _LOCK, _open(source) as document:
        return document.page_count


def page_text(source: Path, page: int) -> str:
    with _LOCK, _open(source) as document:
        return document[page - 1].get_text()


def _statement_areas(page: Any, statement: str) -> list:
    """Areas covering `statement`, or [] when most of it cannot be found on the page.

    The text layer was extracted by another library, so spacing can differ; short word windows still match.
    """
    words = statement.split()
    windows = [" ".join(words[i:i + WINDOW]) for i in range(0, len(words), WINDOW)]
    if len(windows) > 1 and len(windows[-1].split()) < 3:  # a short tail would match all over the page
        windows[-2:] = [f"{windows[-2]} {windows[-1]}"]
    found = [page.search_for(window) for window in windows]
    located = [areas for areas in found if areas]
    if not windows or len(located) * 2 < len(windows):
        return []
    return [area for areas in located for area in areas]


def render(source: Path, page: int, statement: str = "", terms: Sequence[str] = ()) -> RenderedPage:
    """Render a page, marking the cited statement or, when it cannot be located, the query terms."""
    import pymupdf

    with _LOCK, _open(source) as document:
        pdf_page = document[page - 1]
        areas = _statement_areas(pdf_page, statement) if statement else []
        highlight = "statement" if areas else "none"
        if not areas:
            wanted = sorted({term for term in terms if len(re.sub(r"\W", "", term)) >= 4})
            areas = [area for term in wanted for area in pdf_page.search_for(term)[:MAX_HITS_PER_TERM]]
            highlight = "terms" if areas else "none"
        for area in areas:
            annotation = pdf_page.add_highlight_annot(area)
            annotation.set_colors(stroke=HIGHLIGHT)
            annotation.update()
        height = pdf_page.rect.height or 1
        position = round(min(1.0, max(0.0, min((area.y0 for area in areas), default=0.0) / height)), 3)
        has_images = bool(pdf_page.get_images())
        pixmap = pdf_page.get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), alpha=False, annots=True)
        # Scans and photographs are several times smaller as JPEG; plain text pages stay sharp as PNG.
        if has_images:
            return RenderedPage(pixmap.tobytes("jpeg", jpg_quality=85), "image/jpeg", highlight, position)
        return RenderedPage(pixmap.tobytes("png"), "image/png", highlight, position)
