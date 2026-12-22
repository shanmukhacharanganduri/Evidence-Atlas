import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import make_pdf

import pdf_pages

SENTENCE = "A minimum attendance of 75% in each registered course is mandatory for the examination."


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "a.pdf", [["A minimum attendance of 75% in each registered", "course is mandatory for the examination."], ["Library hours."]])


def test_the_cited_statement_is_marked_across_line_breaks(pdf):
    marked = pdf_pages.render(pdf, 1, SENTENCE, ["attendance"])
    assert marked.highlight == "statement" and marked.media_type == "image/png" and marked.data.startswith(b"\x89PNG")
    assert marked.data != pdf_pages.render(pdf, 1).data
    assert 0 < marked.position < 0.5  # the sentence is near the top of the page
    assert pdf_pages.render(pdf, 1).position == 0


def test_query_terms_are_the_fallback(pdf):
    assert pdf_pages.render(pdf, 1, "Something that is not printed on this page at all.", ["attendance"]).highlight == "terms"
    assert pdf_pages.render(pdf, 2, SENTENCE, ["attendance"]).highlight == "none"


def test_pages_with_images_are_sent_as_jpeg(tmp_path):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    buffer = io.BytesIO()
    Image.effect_noise((300, 300), 60).save(buffer, "PNG")
    pdf = canvas.Canvas(str(tmp_path / "scan.pdf"))
    pdf.drawImage(ImageReader(buffer), 0, 0, 500, 700)
    pdf.save()
    page = pdf_pages.render(tmp_path / "scan.pdf", 1)
    assert page.media_type == "image/jpeg" and page.data.startswith(b"\xff\xd8")


def test_missing_page_raises(pdf):
    with pytest.raises(IndexError):
        pdf_pages.render(pdf, 9)


def test_parallel_requests_are_safe(pdf):
    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(lambda _: pdf_pages.render(pdf, 1, SENTENCE).data, range(24)))) == 1
