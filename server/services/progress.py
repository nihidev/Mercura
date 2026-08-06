"""Honest stage-weighted progress helpers for document extraction."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Mapping
from uuid import UUID

import asyncpg

from repositories import documents as documents_repo

logger = logging.getLogger(__name__)

# Stage key → (band_start, band_end) for interpolate within the stage.
STAGE_BANDS: Mapping[str, tuple[int, int]] = {
    "queued": (0, 0),
    "downloading": (5, 15),
    "extracting_text": (15, 22),
    "choosing_path": (22, 24),
    "searching": (24, 70),
    "submitting": (70, 85),
    "uploading_to_gemini": (28, 50),
    "waiting_gemini": (50, 70),
    "analyzing": (70, 90),
    "saving": (90, 99),
    "completed": (100, 100),
    "error": (0, 0),  # keep last pct — callers pass explicit pct
}

STAGE_MESSAGES: Mapping[str, str] = {
    "queued": "Waiting in queue",
    "downloading": "Downloading PDF",
    "extracting_text": "Reading PDF text",
    "choosing_path": "Choosing extraction path",
    "searching": "Searching for project metadata",
    "submitting": "Finalizing extraction",
    "uploading_to_gemini": "Uploading scan to Gemini",
    "waiting_gemini": "Gemini preparing file",
    "analyzing": "Analyzing document with Gemini",
    "saving": "Saving results",
    "completed": "Complete",
    "error": "Failed",
}

# Sync callback signature used inside worker threads (gemini/openai).
ProgressCallback = Callable[[int, str, str, dict[str, Any] | None], None]


def band_percent(stage: str, fraction: float = 0.0) -> int:
    """Map a stage (+ optional 0..1 fraction within band) to an honest percent."""
    start, end = STAGE_BANDS.get(stage, (0, 0))
    if start == end:
        return start
    frac = max(0.0, min(1.0, fraction))
    return int(round(start + (end - start) * frac))


def default_message(stage: str) -> str:
    return STAGE_MESSAGES.get(stage, stage)


def tool_message(
    tool: str,
    calls_used: int,
    max_calls: int,
    *,
    args: dict[str, Any] | None = None,
) -> str:
    args = args or {}
    if tool == "search_text":
        query = str(args.get("query") or "").strip()
        detail = f"searching for {query!r}" if query else "searching document text"
    elif tool == "read_page":
        page = args.get("page_number") or args.get("page")
        detail = f"reading page {page}" if page else "reading a page"
    elif tool == "submit_extraction":
        detail = "submitting extraction"
    else:
        detail = tool
    return f"Tool {calls_used} of {max_calls}: {detail}"


class ProgressReporter:
    """Throttled progress writer safe to call from worker threads."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        document_id: UUID,
        loop: asyncio.AbstractEventLoop,
        *,
        min_interval_seconds: float = 1.0,
    ) -> None:
        self._pool = pool
        self._document_id = document_id
        self._loop = loop
        self._min_interval = min_interval_seconds
        self._last_emit = 0.0
        self._last_stage: str | None = None
        self._last_pct = -1
        self._futures: list[asyncio.Future[Any]] = []
        self._write_lock = asyncio.Lock()

    def report(
        self,
        progress_pct: int,
        progress_stage: str,
        progress_message: str,
        progress_meta: dict[str, Any] | None = None,
        *,
        force: bool = False,
    ) -> None:
        now = time.monotonic()
        stage_changed = progress_stage != self._last_stage
        if not force and not stage_changed and (now - self._last_emit) < self._min_interval:
            return
        # Keep DB/SSE monotonic even if callers emit overlapping bands.
        pct = max(int(progress_pct), self._last_pct if self._last_pct >= 0 else 0)
        self._last_emit = now
        self._last_stage = progress_stage
        self._last_pct = pct
        fut = asyncio.run_coroutine_threadsafe(
            self._write(pct, progress_stage, progress_message, progress_meta),
            self._loop,
        )
        self._futures.append(fut)

    def emit_stage(
        self,
        stage: str,
        *,
        fraction: float = 0.0,
        message: str | None = None,
        meta: dict[str, Any] | None = None,
        force: bool = False,
    ) -> None:
        self.report(
            band_percent(stage, fraction),
            stage,
            message or default_message(stage),
            meta,
            force=force,
        )

    async def _write(
        self,
        progress_pct: int,
        progress_stage: str,
        progress_message: str,
        progress_meta: dict[str, Any] | None,
    ) -> None:
        try:
            async with self._write_lock:
                async with self._pool.acquire() as conn:
                    await documents_repo.update_progress(
                        conn,
                        self._document_id,
                        progress_pct=progress_pct,
                        progress_stage=progress_stage,
                        progress_message=progress_message,
                        progress_meta=progress_meta,
                    )
        except Exception:  # noqa: BLE001
            logger.exception(
                "document_id=%s event=progress_write_failed stage=%s",
                self._document_id,
                progress_stage,
            )

    async def drain(self) -> None:
        """Wait for in-flight progress writes (call from async worker)."""
        pending = list(self._futures)
        self._futures.clear()
        for fut in pending:
            try:
                await asyncio.wait_for(asyncio.wrap_future(fut), timeout=15)
            except TimeoutError:
                logger.warning(
                    "document_id=%s event=progress_future_timeout",
                    self._document_id,
                )
            except Exception:  # noqa: BLE001
                logger.exception(
                    "document_id=%s event=progress_future_failed",
                    self._document_id,
                )

    def as_callback(self) -> ProgressCallback:
        def _cb(
            pct: int,
            stage: str,
            message: str,
            meta: dict[str, Any] | None,
        ) -> None:
            self.report(pct, stage, message, meta)

        return _cb
