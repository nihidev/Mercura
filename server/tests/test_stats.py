"""Stats route and confidence enrichment tests."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from routers.documents import _extraction_confidence, _to_document_out
from schemas import DocumentStatus


def test_extraction_confidence_from_raw_final():
    row = {
        "id": uuid4(),
        "original_filename": "a.pdf",
        "status": DocumentStatus.completed,
        "project_id": "P",
        "project_name": "N",
        "error_message": None,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "raw_gemini_output": {"path": "agentic", "final": {"confidence": "Low"}},
    }
    assert _extraction_confidence(row) == "low"
    out = _to_document_out(row)
    assert out.extraction_confidence == "low"


def test_extraction_confidence_prefers_explicit_column():
    assert (
        _extraction_confidence(
            {
                "extraction_confidence": "high",
                "raw_gemini_output": {"final": {"confidence": "low"}},
            }
        )
        == "high"
    )


@pytest.mark.asyncio
async def test_stats_endpoint_shape():
    from routers import stats as stats_router

    app = FastAPI()
    app.include_router(stats_router.router)
    fake = {
        "total": 10,
        "pending": 1,
        "processing": 2,
        "completed": 6,
        "error": 1,
        "success_rate": 6 / 7,
        "avg_processing_ms": 12345.0,
        "by_path": {
            "agentic": 2,
            "file_api_fallback": 3,
            "openai": 1,
            "other": 0,
        },
    }
    conn = MagicMock()
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=conn),
            __aexit__=AsyncMock(return_value=None),
        )
    )

    with (
        patch("routers.stats.get_pool", return_value=pool),
        patch(
            "routers.stats.documents_repo.pipeline_stats",
            new_callable=AsyncMock,
            return_value=fake,
        ),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stats")

    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 10
    assert body["by_path"]["file_api_fallback"] == 3
    assert body["success_rate"] == pytest.approx(6 / 7)
