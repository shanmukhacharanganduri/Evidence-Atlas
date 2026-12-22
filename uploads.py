"""Adding a PDF to the corpus folder from the web UI, with validation before anything is written."""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

import pdf_pages
from corpus import INSTITUTION_LABELS, UNSPECIFIED_INSTITUTION

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_FOLDERS = {label: folder for folder, label in INSTITUTION_LABELS.items()}
UPLOAD_INSTITUTIONS = [UNSPECIFIED_INSTITUTION, *_FOLDERS]
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


class UploadError(ValueError):
    """The file was refused; the message is safe to show to the user."""


def safe_filename(name: str) -> str:
    base = re.split(r"[\\/]", name)[-1]
    base = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "", base).strip(" .")
    stem, dot, extension = base.rpartition(".")
    if not dot or extension.lower() != "pdf" or not stem.strip(" ."):
        raise UploadError("Choose a file whose name ends in .pdf.")
    if _RESERVED.match(base):
        raise UploadError("This file name is reserved by the operating system. Rename the file and try again.")
    return f"{stem.strip()[:150]}.pdf"


def save_pdf(docs_dir: Path, name: str, institution: str, data: bytes) -> str:
    """Validate and store a PDF, returning its source name. An existing document is never overwritten."""
    filename = safe_filename(name)
    if institution not in UPLOAD_INSTITUTIONS:
        raise UploadError("Choose an institution from the list.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    try:
        if b"%PDF-" not in data[:1024] or pdf_pages.page_count(data) < 1:
            raise ValueError("no pages")
    except Exception as error:
        raise UploadError("This file is not a readable PDF.") from error

    folder = docs_dir / "kmec_archive" / _FOLDERS[institution] if institution in _FOLDERS else docs_dir
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    temporary = folder / f".{uuid.uuid4().hex}.part"
    try:
        temporary.write_bytes(data)
        os.link(temporary, target)  # fails if the target exists, so two uploads cannot overwrite each other
    except FileExistsError as error:
        raise FileExistsError(f'"{filename}" is already in the corpus for this institution.') from error
    except OSError as error:  # file systems without hard links
        if target.exists():
            raise FileExistsError(f'"{filename}" is already in the corpus for this institution.') from error
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target.relative_to(docs_dir).as_posix()
