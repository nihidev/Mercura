"""Large-document extraction proofs (synthetic text PDF + mocked Gemini)."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from config import get_settings
from services import gemini as gemini_service
from pdf_fixtures import large_spec_pages, write_text_pdf


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_search_on_1000_pages_finds_cover_metadata_quickly():
    pages = large_spec_pages(1000)
    assert len(pages) == 1000
    started = time.perf_counter()
    matches = gemini_service.search_text(pages, "LARGE-1000-PROOF")
    elapsed = time.perf_counter() - started
    assert matches
    assert matches[0]["page"] == 1
    assert "Megaproject" in gemini_service.read_page(pages, 1)
    # Local search over 1000 pages should stay well under a second on CI.
    assert elapsed < 1.0


def test_large_text_pdf_uses_agentic_path_not_file_api(monkeypatch, tmp_path):
    """A ~1000-page text PDF clears the text threshold and stays on agentic tools."""
    pages = large_spec_pages(1000)
    pdf = tmp_path / "large_spec.pdf"
    write_text_pdf(pdf, pages)

    extracted = gemini_service.extract_pages(pdf)
    assert len(extracted) == 1000
    assert gemini_service.total_text_chars(extracted) >= 200
    assert "LARGE-1000-PROOF" in extracted[0]

    search_fc = SimpleNamespace(name="search_text", args={"query": "Project ID"})
    submit_fc = SimpleNamespace(
        name="submit_extraction",
        args={
            "project_id": "LARGE-1000-PROOF",
            "project_name": "Megaproject Tower Spec",
            "confidence": "high",
        },
    )
    turn1 = MagicMock()
    turn1.function_calls = [search_fc]
    turn1.candidates = [SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))]
    turn2 = MagicMock()
    turn2.function_calls = [submit_fc]
    turn2.candidates = [SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))]

    client = MagicMock()
    client.models.generate_content.side_effect = [turn1, turn2]
    file_api = MagicMock()

    monkeypatch.setattr(gemini_service, "_client", lambda: client)
    monkeypatch.setattr(gemini_service, "_file_api_extract", file_api)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("EXTRACTION_MIN_TEXT_CHARS", "200")
    get_settings.cache_clear()

    fields, raw, uri = gemini_service._extract_sync(pdf)
    assert file_api.call_count == 0
    assert uri is None
    assert raw["path"] == "agentic"
    assert fields.project_id == "LARGE-1000-PROOF"
    assert fields.project_name == "Megaproject Tower Spec"
    # Agent never needs to read all pages — search + submit only.
    assert [t["tool"] for t in raw["trace"]] == ["search_text", "submit_extraction"]
