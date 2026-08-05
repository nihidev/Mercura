"""Shared extraction rules + field normalization for stable project metadata."""

from __future__ import annotations

import re

from schemas import ExtractedFields

# Used by Gemini (agent + File API) and OpenAI backup so all paths agree.
FIELD_RULES = """
Selection rules (apply every time — consistency matters more than creativity):
- Prefer values next to explicit labels: Project Name, Project ID, Projektbezeichnung,
  Projektname, Bauvorhaben, Maßnahme, Vergabenummer, Projektnummer, Aktenzeichen.
- project_name: copy the full official designation from the cover / title block exactly
  as printed. If a short site name and a longer official title both appear, choose the
  longer official title when it is the labeled project name or the primary title line
  (include the work description if it is part of that same title).
- Do not paraphrase, translate, invent, or shorten. Do not drop work-package suffixes
  that belong to the official title.
- Ignore headers/footers, contractor/company letterheads, and generic document titles
  such as "Leistungsverzeichnis" / "Specification" unless that is the only titled name.
- project_id: prefer labeled project/tender numbers. Never use page numbers, dates,
  phone numbers, or postal codes.
- If a field cannot be found with reasonable confidence, use null.
""".strip()

_WS = re.compile(r"\s+")


def normalize_field(value: str | None) -> str | None:
    """Collapse whitespace; map blank strings to None."""
    if value is None:
        return None
    cleaned = _WS.sub(" ", str(value)).strip()
    return cleaned or None


def normalize_extracted_fields(fields: ExtractedFields) -> ExtractedFields:
    return ExtractedFields(
        project_id=normalize_field(fields.project_id),
        project_name=normalize_field(fields.project_name),
    )
