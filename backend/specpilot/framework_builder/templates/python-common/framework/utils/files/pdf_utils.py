"""Read text from PDF files, for example a downloaded invoice."""

from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader


def read_pdf_text(file: str | Path) -> str:
    reader = PdfReader(str(file))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def pdf_page_count(file: str | Path) -> int:
    return len(PdfReader(str(file)).pages)


def pdf_contains(file: str | Path, expected: str) -> bool:
    flat = re.sub(r"\s+", " ", read_pdf_text(file))
    return re.sub(r"\s+", " ", expected) in flat
