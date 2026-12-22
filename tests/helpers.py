"""Helpers shared by the test modules."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def make_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Write a small text PDF; each page is a list of lines (an empty list gives a blank page)."""
    from reportlab.pdfgen import canvas
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path))
    for lines in pages:
        for number, line in enumerate(lines):
            pdf.drawString(50, 800 - 16 * number, line)
        pdf.showPage()
    pdf.save()
    return path


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)
