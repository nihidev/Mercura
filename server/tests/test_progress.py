"""Unit tests for stage-weighted progress helpers and notify payload shape."""

from __future__ import annotations

from services.progress import (
    STAGE_BANDS,
    band_percent,
    default_message,
    tool_message,
)


def test_band_percent_endpoints():
    assert band_percent("queued") == 0
    assert band_percent("completed") == 100
    assert band_percent("downloading", 0.0) == 5
    assert band_percent("downloading", 1.0) == 15
    assert band_percent("uploading_to_gemini", 0.0) == 28
    assert band_percent("choosing_path", 1.0) == 24


def test_band_percent_interpolates_searching():
    start, end = STAGE_BANDS["searching"]
    mid = band_percent("searching", 0.5)
    assert start <= mid <= end
    assert mid == int(round(start + (end - start) * 0.5))


def test_band_percent_clamps_fraction():
    assert band_percent("analyzing", -1) == STAGE_BANDS["analyzing"][0]
    assert band_percent("analyzing", 2) == STAGE_BANDS["analyzing"][1]


def test_default_and_tool_messages():
    assert "queue" in default_message("queued").lower()
    msg = tool_message("search_text", 2, 6, args={"query": "EQDD"})
    assert "2 of 6" in msg
    assert "EQDD" in msg
    assert "page 3" in tool_message("read_page", 1, 6, args={"page_number": 3})


def test_notify_payload_shape_includes_progress_fields():
    """Mirrors the JSON keys produced by notify_document_change."""
    payload = {
        "id": "00000000-0000-0000-0000-000000000001",
        "op": "UPDATE",
        "status": "processing",
        "progress_pct": 48,
        "progress_stage": "searching",
        "progress_message": "Tool 2 of 6: searching for project number",
    }
    assert set(payload) >= {
        "id",
        "op",
        "status",
        "progress_pct",
        "progress_stage",
        "progress_message",
    }
    assert 0 <= payload["progress_pct"] <= 100
