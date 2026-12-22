import csv
import io
import zipfile

import pymupdf
import pytest
from helpers import squash

from exports import csv_cell, export_csv, export_docx, export_pdf

ROWS = [
    {"Criterion": "Attendance <b>Policy", "Evidence strength": "Located", "Color": "strong", "source": "a.pdf", "page": "2",
     "Finding": "Minimum attendance\x01 is 75% & \u20b95,00,000 <i>unclosed", "Citation": "[Source: a.pdf, Page: 2]", "synthetic": True,
     "Review": "Verified", "reviewer": "Asha", "reviewed_at": "2026-12-22T10:00:00+00:00", "review_note": "Read in full", "review_stale": True},
    {"Criterion": "Library", "Evidence strength": "No evidence located", "Review": "Not reviewed", "Color": "none",
     "Finding": "None found.", "Citation": "\u2014", "synthetic": False},
]
REVIEW = "Verified by Asha on 2026-12-22 (the located evidence has changed since this review). Read in full"


def docx_text(rows, scope):
    return zipfile.ZipFile(io.BytesIO(export_docx(rows, scope))).read("word/document.xml").decode("utf-8")


def test_docx_survives_control_characters_and_carries_the_review():
    text = docx_text(ROWS, "KMIT")
    assert "Scope: KMIT" in text and "Minimum attendance is 75%" in text
    assert "synthetic demonstration source" in text and REVIEW in text


def test_pdf_contains_markup_like_text_literally_and_the_review():
    with pymupdf.open(stream=export_pdf(ROWS, "KMIT"), filetype="pdf") as document:
        text = squash(" ".join(str(page.get_text()) for page in document))
    assert "Attendance <b>Policy" in text and REVIEW in text


def test_csv_is_readable_by_spreadsheets():
    data = export_csv(ROWS, "KMIT")
    assert data.startswith(b"\xef\xbb\xbf")
    first, second = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    assert first["Scope"] == "KMIT" and "\u20b95,00,000" in first["Finding"] and first["Synthetic"] == "yes"
    assert second["Review"] == "Not reviewed" and second["Reviewer"] == ""


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "  =cmd()"])
def test_document_text_cannot_become_a_spreadsheet_formula(text):
    assert csv_cell(text) == f"'{text}"


@pytest.mark.parametrize("export", [export_docx, export_pdf, export_csv])
def test_empty_coverage_exports(export):
    assert export([], "All institutions")
