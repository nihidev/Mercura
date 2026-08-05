"""Extraction facade: Gemini primary, OpenAI backup."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from config import get_settings
from schemas import ExtractedFields
from services import gemini as gemini_service
from services import openai_extract as openai_service
from services.progress import ProgressCallback, band_percent, default_message

logger = logging.getLogger(__name__)


class ExtractionError(Exception):
    """Raised when all configured providers fail."""

    def __init__(self, message: str, *, raw_output: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.raw_output = raw_output


async def extract_from_pdf(
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    """Try Gemini first (if configured), then OpenAI."""
    settings = get_settings()
    errors: list[str] = []
    last_raw: dict[str, Any] | None = None

    if settings.google_api_key:
        try:
            fields, raw, uri = await gemini_service.extract_from_pdf(path, on_progress)
            raw = {**raw, "_provider": "gemini", "_model": settings.gemini_model}
            logger.info("event=extraction_ok provider=gemini")
            return fields, raw, uri
        except gemini_service.GeminiExtractionError as exc:
            errors.append(f"gemini: {exc}")
            last_raw = exc.raw_output
            logger.warning("event=extraction_fallback provider=gemini error=%s", exc)
    else:
        errors.append("gemini: GOOGLE_API_KEY not configured")
        logger.info("event=extraction_skip provider=gemini reason=missing_key")

    if settings.openai_api_key:
        try:
            if on_progress:
                on_progress(
                    band_percent("analyzing", 0.0),
                    "analyzing",
                    default_message("analyzing"),
                    {"path": "openai"},
                )
            fields, raw, uri = await openai_service.extract_from_pdf(path, on_progress)
            logger.info("event=extraction_ok provider=openai")
            return fields, raw, uri
        except openai_service.OpenAIExtractionError as exc:
            errors.append(f"openai: {exc}")
            logger.warning("event=extraction_failed provider=openai error=%s", exc)
    else:
        errors.append("openai: OPENAI_API_KEY not configured")

    raise ExtractionError("; ".join(errors), raw_output=last_raw)
