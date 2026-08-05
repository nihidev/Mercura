"""Shared PDF validation helpers."""

from __future__ import annotations

PDF_MAGIC = b"%PDF-"


def looks_like_pdf(data: bytes) -> bool:
    """Return True if bytes start with the PDF magic number."""
    return data[:5] == PDF_MAGIC
