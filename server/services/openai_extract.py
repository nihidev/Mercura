"""OpenAI PDF extraction (backup provider)."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from openai import OpenAI

from config import get_settings
from schemas import ExtractedFields
from services.extraction_rules import FIELD_RULES, normalize_extracted_fields
from services.progress import ProgressCallback, band_percent, default_message

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = f"""Extract project metadata from this construction specification PDF.

Return JSON with exactly these fields:
- project_id: the project ID / number if present, else null
- project_name: the project name / title if present, else null

{FIELD_RULES}
"""

EXTRACTED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "project_id": {"type": ["string", "null"]},
        "project_name": {"type": ["string", "null"]},
    },
    "required": ["project_id", "project_name"],
    "additionalProperties": False,
}


class OpenAIExtractionError(Exception):
    """Raised when OpenAI extraction fails."""


def _client() -> OpenAI:
    settings = get_settings()
    if not settings.openai_api_key:
        raise OpenAIExtractionError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=settings.openai_api_key)


def _extract_sync(
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    settings = get_settings()
    client = _client()
    uploaded = None
    try:
        if on_progress:
            on_progress(
                band_percent("uploading_to_gemini", 0.0),
                "uploading_to_gemini",
                "Uploading PDF to OpenAI",
                {"path": "openai"},
            )
        with path.open("rb") as handle:
            uploaded = client.files.create(file=handle, purpose="user_data")

        if on_progress:
            on_progress(
                band_percent("analyzing", 0.2),
                "analyzing",
                default_message("analyzing"),
                {"path": "openai"},
            )
        response = client.responses.create(
            model=settings.openai_model,
            temperature=0,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_file", "file_id": uploaded.id},
                        {"type": "input_text", "text": EXTRACTION_PROMPT},
                    ],
                }
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "extracted_fields",
                    "strict": True,
                    "schema": EXTRACTED_SCHEMA,
                }
            },
        )
        raw_text = getattr(response, "output_text", None) or ""
        if not raw_text:
            # Fallback: walk output items
            chunks: list[str] = []
            for item in getattr(response, "output", []) or []:
                for part in getattr(item, "content", []) or []:
                    text = getattr(part, "text", None)
                    if text:
                        chunks.append(text)
            raw_text = "".join(chunks) or "{}"

        try:
            raw_obj: dict[str, Any] = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise OpenAIExtractionError("OpenAI returned non-JSON output") from exc

        fields = normalize_extracted_fields(ExtractedFields.model_validate(raw_obj))
        raw_obj = {
            **raw_obj,
            "project_id": fields.project_id,
            "project_name": fields.project_name,
            "_provider": "openai",
            "_model": settings.openai_model,
        }
        if on_progress:
            on_progress(
                band_percent("analyzing", 1.0),
                "analyzing",
                default_message("analyzing"),
                {"path": "openai"},
            )
        return fields, raw_obj, uploaded.id
    finally:
        if uploaded is not None:
            try:
                client.files.delete(uploaded.id)
            except Exception:  # noqa: BLE001
                logger.warning("Failed to delete OpenAI file %s", uploaded.id, exc_info=True)


async def extract_from_pdf(
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    try:
        return await asyncio.to_thread(_extract_sync, path, on_progress)
    except OpenAIExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise OpenAIExtractionError(str(exc)) from exc
