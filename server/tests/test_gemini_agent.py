"""Tests for agentic Gemini extraction helpers and loop (no live Gemini)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from config import get_settings
from services import gemini as gemini_service

SPEC_DIR = Path(__file__).resolve().parents[2] / "specification_documents"
SPEC_1 = SPEC_DIR / "specification_1.pdf"
SPEC_2 = SPEC_DIR / "specification_2.pdf"


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_sample_pdfs_have_pages_but_may_lack_text_layer():
    """Real challenge PDFs are largely image-based; pypdf yields little/no text."""
    assert SPEC_1.exists() and SPEC_2.exists()
    pages1 = gemini_service.extract_pages(SPEC_1)
    pages2 = gemini_service.extract_pages(SPEC_2)
    assert len(pages1) >= 1
    assert len(pages2) >= 1
    # Documents used in the challenge are scanned/image-heavy → expect fallback threshold
    assert gemini_service.total_text_chars(pages1) < 200
    assert gemini_service.total_text_chars(pages2) < 200


def test_search_and_read_page_on_synthetic_text():
    pages = [
        "Cover\nProject ID: EQDD-2400061779\nStaatliche Kunsthalle, Karlsruhe\n",
        "Body page without identifiers\n",
    ]
    matches = gemini_service.search_text(pages, "EQDD")
    assert matches
    assert matches[0]["page"] == 1
    assert "EQDD" in matches[0]["snippet"]
    text = gemini_service.read_page(pages, 1)
    assert "Kunsthalle" in text
    assert gemini_service.read_page(pages, 99).startswith("Page 99 out of range")


def test_agent_loop_search_then_submit(monkeypatch):
    pages = ["Project ID: ABC-123\nProject Name: Demo Building\n"]

    search_fc = SimpleNamespace(name="search_text", args={"query": "Project"})
    submit_fc = SimpleNamespace(
        name="submit_extraction",
        args={
            "project_id": "ABC-123",
            "project_name": "Demo Building",
            "confidence": "high",
        },
    )

    turn1 = MagicMock()
    turn1.function_calls = [search_fc]
    turn1.candidates = [
        SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))
    ]

    turn2 = MagicMock()
    turn2.function_calls = [submit_fc]
    turn2.candidates = [
        SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))
    ]

    client = MagicMock()
    client.models.generate_content.side_effect = [turn1, turn2]

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    get_settings.cache_clear()

    fields, raw = gemini_service._agentic_extract(client, pages)
    assert fields.project_id == "ABC-123"
    assert fields.project_name == "Demo Building"
    assert raw["path"] == "agentic"
    assert len(raw["trace"]) == 2
    assert raw["trace"][0]["tool"] == "search_text"
    assert raw["trace"][1]["tool"] == "submit_extraction"
    assert client.models.generate_content.call_count == 2


def test_agent_loop_stops_at_max_calls_without_submit(monkeypatch):
    pages = ["some text about a project"]
    search_fc = SimpleNamespace(name="search_text", args={"query": "project"})

    def make_turn():
        turn = MagicMock()
        turn.function_calls = [search_fc]
        turn.candidates = [
            SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))
        ]
        return turn

    client = MagicMock()
    client.models.generate_content.side_effect = lambda **_kwargs: make_turn()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("EXTRACTION_MAX_TOOL_CALLS", "3")
    get_settings.cache_clear()

    fields, raw = gemini_service._agentic_extract(client, pages)
    assert fields.project_id is None
    assert fields.project_name is None
    assert raw["path"] == "agentic"
    assert len(raw["trace"]) == 3
    assert all(t["tool"] == "search_text" for t in raw["trace"])


def test_low_text_triggers_file_api_fallback(monkeypatch, tmp_path):
    called = {"file_api": False}

    def fake_pages(_path):
        return ["", "   "]

    def fake_file_api(client, path, on_progress=None):
        called["file_api"] = True
        from schemas import ExtractedFields

        return (
            ExtractedFields(project_id="X", project_name="Y"),
            {"path": "file_api_fallback", "final": {"project_id": "X"}, "trace": []},
            "files/abc",
        )

    monkeypatch.setattr(gemini_service, "extract_pages", fake_pages)
    monkeypatch.setattr(gemini_service, "_file_api_extract", fake_file_api)
    monkeypatch.setattr(gemini_service, "_client", lambda: MagicMock())
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("EXTRACTION_MIN_TEXT_CHARS", "200")
    get_settings.cache_clear()

    pdf = tmp_path / "emptyish.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    fields, raw, uri = gemini_service._extract_sync(pdf)
    assert called["file_api"] is True
    assert raw["path"] == "file_api_fallback"
    assert fields.project_id == "X"
    assert uri == "files/abc"
