import pytest
from helpers import make_pdf

import uploads
from uploads import UploadError, safe_filename, save_pdf


@pytest.fixture
def data(tmp_path):
    return make_pdf(tmp_path / "source.pdf", [["Text."]]).read_bytes()


@pytest.mark.parametrize(("name", "expected"), [
    ("Policy 2026.PDF", "Policy 2026.pdf"), ("../../etc/evil.pdf", "evil.pdf"), ("C:\\temp\\a.pdf", "a.pdf"),
    ('we"ird<>|?.pdf', "weird.pdf"), ("नीति.pdf", "नीति.pdf"), ("x" * 400 + ".pdf", "x" * 150 + ".pdf")])
def test_file_names_are_made_safe(name, expected):
    assert safe_filename(name) == expected


@pytest.mark.parametrize("name", ["", ".pdf", "notes.txt", "pdf", "CON.pdf", "a.pdf.exe", "..pdf"])
def test_unusable_file_names_are_refused(name):
    with pytest.raises(UploadError):
        safe_filename(name)


def test_file_is_stored_under_its_institution(tmp_path, data):
    assert save_pdf(tmp_path / "docs", "a.pdf", "KMIT", data) == "kmec_archive/kmit/a.pdf"
    assert save_pdf(tmp_path / "docs", "a.pdf", "Unspecified", data) == "a.pdf"
    assert (tmp_path / "docs" / "a.pdf").read_bytes() == data and not list((tmp_path / "docs").rglob("*.part"))


def test_existing_documents_are_never_overwritten(tmp_path, data):
    save_pdf(tmp_path, "a.pdf", "KMIT", data)
    with pytest.raises(FileExistsError, match="already in the corpus"):
        save_pdf(tmp_path, "a.pdf", "KMIT", data + b"\n")
    assert (tmp_path / "kmec_archive" / "kmit" / "a.pdf").read_bytes() == data


@pytest.mark.parametrize("content", [b"", b"plain text", b"%PDF-1.4 but nothing else"])
def test_unreadable_content_is_refused_without_writing(tmp_path, content):
    with pytest.raises(UploadError, match="not a readable PDF"):
        save_pdf(tmp_path / "docs", "a.pdf", "KMIT", content)
    assert not (tmp_path / "docs").exists()


def test_size_and_institution_are_checked(tmp_path, data, monkeypatch):
    with pytest.raises(UploadError, match="institution"):
        save_pdf(tmp_path, "a.pdf", "../elsewhere", data)
    monkeypatch.setattr(uploads, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(UploadError, match="larger"):
        save_pdf(tmp_path, "a.pdf", "KMIT", data)
