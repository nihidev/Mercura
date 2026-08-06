"""Gemini extraction: agentic text tools (fast path) + File API fallback."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from pypdf import PdfReader

from config import get_settings
from schemas import ExtractedFields
from services.extraction_rules import FIELD_RULES, normalize_extracted_fields
from services.progress import (
    ProgressCallback,
    band_percent,
    default_message,
    tool_message,
)

logger = logging.getLogger(__name__)


def _emit(
    on_progress: ProgressCallback | None,
    stage: str,
    *,
    fraction: float = 0.0,
    message: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    if on_progress is None:
        return
    on_progress(
        band_percent(stage, fraction),
        stage,
        message or default_message(stage),
        meta,
    )

AGENT_PROMPT = f"""You extract Project ID and Project Name from a construction specification PDF.

The PDF text is available via tools — do NOT guess. Prefer search_text for identifiers
like project numbers / titles, then read_page if you need more context.
Start on early pages (cover / title block); only search deeper if needed.

When you have an answer (or are confident fields are missing), call submit_extraction.

{FIELD_RULES}
"""

FILE_API_PROMPT = f"""Extract project metadata from this construction specification PDF.

Return JSON with exactly these fields:
- project_id: the project ID / number if present, else null
- project_name: the project name / title if present, else null

{FIELD_RULES}
"""


class GeminiExtractionError(Exception):
    """Raised when Gemini upload or extraction fails."""

    def __init__(self, message: str, *, raw_output: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.raw_output = raw_output


def _client() -> genai.Client:
    settings = get_settings()
    if not settings.google_api_key:
        raise GeminiExtractionError("GOOGLE_API_KEY is not configured")
    return genai.Client(api_key=settings.google_api_key)


def extract_pages(path: Path) -> list[str]:
    """Return extracted text per page (0-indexed list)."""
    reader = PdfReader(str(path))
    pages: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            text = ""
        pages.append(text)
    return pages


def total_text_chars(pages: list[str]) -> int:
    return sum(len(p) for p in pages)


def search_text(pages: list[str], query: str, *, context: int = 80) -> list[dict[str, Any]]:
    """Case-insensitive substring search; page numbers are 1-based."""
    if not query.strip():
        return []
    needle = query.casefold()
    matches: list[dict[str, Any]] = []
    for idx, text in enumerate(pages):
        hay = text.casefold()
        start = 0
        while True:
            pos = hay.find(needle, start)
            if pos < 0:
                break
            left = max(0, pos - context)
            right = min(len(text), pos + len(query) + context)
            matches.append(
                {
                    "page": idx + 1,
                    "snippet": text[left:right].replace("\n", " ").strip(),
                }
            )
            start = pos + max(len(query), 1)
            if len(matches) >= 20:
                return matches
    return matches


def read_page(pages: list[str], page_number: int) -> str:
    """Return full text for a 1-based page number."""
    if page_number < 1 or page_number > len(pages):
        return f"Page {page_number} out of range (1..{len(pages)})"
    return pages[page_number - 1] or ""


def _tool_declarations() -> list[types.FunctionDeclaration]:
    return [
        types.FunctionDeclaration(
            name="search_text",
            description="Search all PDF pages for a substring. Returns matching page numbers and snippets.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Case-insensitive search string",
                    }
                },
                "required": ["query"],
            },
        ),
        types.FunctionDeclaration(
            name="read_page",
            description="Read the full extracted text of one PDF page (1-based page number).",
            parameters={
                "type": "object",
                "properties": {
                    "page_number": {
                        "type": "integer",
                        "description": "1-based page number",
                    }
                },
                "required": ["page_number"],
            },
        ),
        types.FunctionDeclaration(
            name="submit_extraction",
            description="Submit the final Project ID and Project Name. Call this to finish.",
            parameters={
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "string",
                        "nullable": True,
                        "description": "Project ID/number or null",
                    },
                    "project_name": {
                        "type": "string",
                        "nullable": True,
                        "description": (
                            "Full official project title from the cover/title block "
                            "(exact wording, including work description if part of that title)"
                        ),
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["high", "low"],
                        "description": "high only when the value is labeled or clearly the primary title",
                    },
                },
                "required": ["project_id", "project_name", "confidence"],
            },
        ),
    ]


def _execute_local_tool(
    name: str,
    args: dict[str, Any],
    pages: list[str],
) -> tuple[Any, str]:
    """Return (result_payload, result_summary)."""
    if name == "search_text":
        query = str(args.get("query") or "")
        matches = search_text(pages, query)
        summary = f"search_text q={query!r} matches={len(matches)}"
        return matches, summary
    if name == "read_page":
        page_number = int(args.get("page_number") or 0)
        text = read_page(pages, page_number)
        summary = f"read_page page={page_number} chars={len(text)}"
        return {"page": page_number, "text": text}, summary
    if name == "submit_extraction":
        payload = {
            "project_id": args.get("project_id"),
            "project_name": args.get("project_name"),
            "confidence": args.get("confidence") or "low",
        }
        return payload, "submit_extraction"
    return {"error": f"unknown tool {name}"}, f"unknown_tool {name}"


def _function_call_name(fc: Any) -> str:
    return str(getattr(fc, "name", None) or "")


def _function_call_args(fc: Any) -> dict[str, Any]:
    args = getattr(fc, "args", None)
    if args is None:
        return {}
    if isinstance(args, dict):
        return args
    try:
        return dict(args)
    except Exception:  # noqa: BLE001
        return {}


def _agentic_extract(
    client: genai.Client,
    pages: list[str],
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any]]:
    settings = get_settings()
    max_calls = settings.extraction_max_tool_calls
    tools = [types.Tool(function_declarations=_tool_declarations())]
    contents: list[Any] = [AGENT_PROMPT]
    trace: list[dict[str, Any]] = []
    calls_used = 0
    submitted: dict[str, Any] | None = None
    base_meta = {
        "path": "agentic",
        "pages": len(pages),
        "max_tool_calls": max_calls,
    }
    _emit(
        on_progress,
        "searching",
        fraction=0.0,
        meta={**base_meta, "tool_calls": 0},
    )

    while calls_used < max_calls and submitted is None:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                tools=tools,
                temperature=0.0,
            ),
        )

        function_calls = list(getattr(response, "function_calls", None) or [])
        if not function_calls:
            # Model stopped without submit — end with nulls
            break

        # Append model turn
        if response.candidates and response.candidates[0].content:
            contents.append(response.candidates[0].content)

        response_parts: list[types.Part] = []
        for fc in function_calls:
            if calls_used >= max_calls:
                break
            name = _function_call_name(fc)
            args = _function_call_args(fc)
            calls_used += 1
            result, summary = _execute_local_tool(name, args, pages)
            trace.append({"tool": name, "args": args, "result_summary": summary})
            frac = calls_used / max(max_calls, 1)
            meta = {**base_meta, "tool_calls": calls_used}

            if name == "submit_extraction":
                submitted = result if isinstance(result, dict) else {}
                _emit(
                    on_progress,
                    "submitting",
                    fraction=min(frac, 1.0),
                    message=tool_message(name, calls_used, max_calls, args=args),
                    meta=meta,
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=name,
                        response={"status": "accepted"},
                    )
                )
                break

            _emit(
                on_progress,
                "searching",
                fraction=frac,
                message=tool_message(name, calls_used, max_calls, args=args),
                meta=meta,
            )
            response_parts.append(
                types.Part.from_function_response(
                    name=name,
                    response={"result": result},
                )
            )

        if response_parts:
            contents.append(types.Content(role="user", parts=response_parts))

    if submitted is None:
        final = {"project_id": None, "project_name": None, "confidence": "low"}
    else:
        final = {
            "project_id": submitted.get("project_id"),
            "project_name": submitted.get("project_name"),
            "confidence": submitted.get("confidence") or "low",
        }

    fields = normalize_extracted_fields(
        ExtractedFields(
            project_id=final.get("project_id"),
            project_name=final.get("project_name"),
        )
    )
    final = {
        **final,
        "project_id": fields.project_id,
        "project_name": fields.project_name,
    }
    raw = {"path": "agentic", "final": final, "trace": trace}
    return fields, raw


def _upload_and_wait(
    client: genai.Client,
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> Any:
    _emit(
        on_progress,
        "uploading_to_gemini",
        fraction=0.15,
        meta={"path": "file_api_fallback"},
    )
    uploaded = client.files.upload(file=str(path))
    _emit(
        on_progress,
        "uploading_to_gemini",
        fraction=1.0,
        meta={"path": "file_api_fallback"},
    )
    _emit(on_progress, "waiting_gemini", fraction=0.0, meta={"path": "file_api_fallback"})
    deadline = time.time() + 300
    poll = 0
    while getattr(uploaded, "state", None) and str(uploaded.state).endswith("PROCESSING"):
        if time.time() > deadline:
            raise GeminiExtractionError("Timed out waiting for Gemini file to become ACTIVE")
        time.sleep(2)
        poll += 1
        # Indeterminate wait within band — nudge fraction slowly but never complete the band.
        _emit(
            on_progress,
            "waiting_gemini",
            fraction=min(0.9, poll * 0.05),
            meta={"path": "file_api_fallback"},
        )
        uploaded = client.files.get(name=uploaded.name)
    state = str(getattr(uploaded, "state", ""))
    if state and not state.endswith("ACTIVE"):
        raise GeminiExtractionError(f"Gemini file not ACTIVE: {state}")
    return uploaded


def _file_api_extract(
    client: genai.Client,
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    settings = get_settings()
    uploaded = _upload_and_wait(client, path, on_progress)
    file_uri = getattr(uploaded, "uri", None) or getattr(uploaded, "name", None)
    try:
        _emit(on_progress, "analyzing", fraction=0.0, meta={"path": "file_api_fallback"})
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[uploaded, FILE_API_PROMPT],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ExtractedFields,
                temperature=0.0,
            ),
        )
        raw_text = response.text or "{}"
        try:
            final_obj: dict[str, Any] = json.loads(raw_text)
        except json.JSONDecodeError:
            raise GeminiExtractionError(
                "Gemini returned non-JSON output",
                raw_output={
                    "path": "file_api_fallback",
                    "final": None,
                    "trace": [],
                    "raw_text": raw_text,
                },
            ) from None

        fields = normalize_extracted_fields(ExtractedFields.model_validate(final_obj))
        final_obj = {
            **final_obj,
            "project_id": fields.project_id,
            "project_name": fields.project_name,
        }
        raw = {"path": "file_api_fallback", "final": final_obj, "trace": []}
        _emit(on_progress, "analyzing", fraction=1.0, meta={"path": "file_api_fallback"})
        return fields, raw, file_uri
    finally:
        try:
            if getattr(uploaded, "name", None):
                client.files.delete(name=uploaded.name)
        except Exception:  # noqa: BLE001
            logger.warning("Failed to delete Gemini remote file", exc_info=True)


def _extract_sync(
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    settings = get_settings()
    client = _client()
    _emit(on_progress, "extracting_text", fraction=0.0)
    pages = extract_pages(path)
    chars = total_text_chars(pages)
    _emit(
        on_progress,
        "extracting_text",
        fraction=1.0,
        meta={"pages": len(pages), "chars": chars},
    )
    logger.info(
        "event=gemini_extract_start pages=%s text_chars=%s",
        len(pages),
        chars,
    )

    _emit(
        on_progress,
        "choosing_path",
        fraction=1.0,
        meta={"pages": len(pages), "chars": chars},
    )

    if chars >= settings.extraction_min_text_chars:
        fields, raw = _agentic_extract(client, pages, on_progress)
        logger.info(
            "event=gemini_extract_done path=agentic tool_calls=%s",
            len(raw.get("trace") or []),
        )
        return fields, raw, None

    logger.info("event=gemini_extract_fallback reason=low_text_chars chars=%s", chars)
    return _file_api_extract(client, path, on_progress)


async def extract_from_pdf(
    path: Path,
    on_progress: ProgressCallback | None = None,
) -> tuple[ExtractedFields, dict[str, Any], str | None]:
    try:
        return await asyncio.to_thread(_extract_sync, path, on_progress)
    except GeminiExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise GeminiExtractionError(str(exc)) from exc
