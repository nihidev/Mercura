"""Helpers for building multi-page text PDFs in tests (no reportlab)."""

from __future__ import annotations

from pathlib import Path


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_text_pdf(path: Path, page_texts: list[str]) -> None:
    """Write a minimal multi-page PDF with one text line per page.

    Enough for pypdf extract_text / agentic path tests. Not a production PDF writer.
    """
    if not page_texts:
        raise ValueError("need at least one page")

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for raw in page_texts:
        # Keep content ASCII-ish for simple PDF strings; strip non-latin1.
        line = raw.replace("\n", " ").encode("latin-1", errors="replace").decode("latin-1")
        content = f"BT /F1 12 Tf 50 750 Td ({_pdf_escape(line[:400])}) Tj ET\n".encode("latin-1")
        stream = b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream"
        content_id = add_obj(stream)
        page_body = (
            b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 612 792] "
            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>" % (content_id, font_id)
        )
        page_ids.append(add_obj(page_body))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids).encode("ascii")
    pages_id = add_obj(
        b"<< /Type /Pages /Kids [ %s ] /Count %d >>" % (kids, len(page_ids))
    )
    # Patch Parent refs on pages (object numbers are 1-based index into objects).
    for pid in page_ids:
        objects[pid - 1] = objects[pid - 1].replace(b"/Parent 0 0 R", f"/Parent {pages_id} 0 R".encode())

    catalog_id = add_obj(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(out))


def large_spec_pages(n_pages: int = 1000) -> list[str]:
    """Cover page with project metadata + filler body pages."""
    pages = [
        "Cover sheet Project ID: LARGE-1000-PROOF Project Name: Megaproject Tower Spec"
    ]
    for i in range(2, n_pages + 1):
        pages.append(f"Section body page {i} lorem ipsum construction specification filler text.")
    return pages
