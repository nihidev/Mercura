"""Unit tests that do not require live Supabase/Gemini."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import patch
from uuid import uuid4

import pytest

from routers.documents import _sanitize_filename
from schemas import ExtractedFields
from services.pdf_validation import looks_like_pdf


def test_sanitize_filename_strips_paths_and_forces_pdf():
    cleaned = _sanitize_filename("../../weird name!.PDF")
    assert cleaned.endswith(".pdf")
    assert "/" not in cleaned
    assert ".." not in cleaned


def test_sanitize_plain_pdf():
    assert _sanitize_filename("spec.pdf") == "spec.pdf"


def test_looks_like_pdf_magic_bytes():
    assert looks_like_pdf(b"%PDF-1.7\nrest")
    assert not looks_like_pdf(b"MZ\x90\x00fake-exe-as.pdf")
    assert not looks_like_pdf(b"")


def test_extracted_fields_partial():
    fields = ExtractedFields.model_validate({"project_id": "P-1", "project_name": None})
    assert fields.project_id == "P-1"
    assert fields.project_name is None


@pytest.mark.asyncio
async def test_health_handler_ok(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    import main

    conn = AsyncMock()
    conn.execute = AsyncMock(return_value="SELECT 1")
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=conn),
            __aexit__=AsyncMock(return_value=None),
        )
    )
    monkeypatch.setattr(main, "get_pool", lambda: pool)

    result = await main.health_check()
    assert result == {"status": "ok", "database": "ok"}
    conn.execute.assert_awaited_once_with("SELECT 1")


@pytest.mark.asyncio
async def test_health_handler_db_down(monkeypatch):
    from fastapi.responses import JSONResponse
    import json

    import main

    def boom():
        raise RuntimeError("Database pool is not initialized")

    monkeypatch.setattr(main, "get_pool", boom)

    result = await main.health_check()
    assert isinstance(result, JSONResponse)
    assert result.status_code == 503
    assert json.loads(result.body) == {
        "status": "unhealthy",
        "database": "unreachable",
    }

@pytest.mark.asyncio
async def test_worker_concurrency_processes_in_parallel():
    """N slow extraction tasks overlap in wall time (same pattern as worker gather)."""
    n = 3
    delay = 0.2
    in_flight = 0
    max_in_flight = 0
    lock = asyncio.Lock()

    async def slow_extract(_path: str):
        nonlocal in_flight, max_in_flight
        async with lock:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
        try:
            await asyncio.sleep(delay)
            return ExtractedFields(project_id="X", project_name="Y"), {"ok": True}, None
        finally:
            async with lock:
                in_flight -= 1

    from services import extraction as extraction_service

    started = time.perf_counter()
    with patch.object(extraction_service, "extract_from_pdf", slow_extract):
        await asyncio.gather(
            *[extraction_service.extract_from_pdf(f"/tmp/{uuid4()}.pdf") for _ in range(n)]
        )
    elapsed = time.perf_counter() - started

    assert max_in_flight == n
    assert elapsed < (n * delay) * 0.75
