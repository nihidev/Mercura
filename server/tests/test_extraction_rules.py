"""Tests for shared extraction field rules / normalization."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from config import get_settings
from schemas import ExtractedFields
from services import gemini as gemini_service
from services.extraction_rules import (
    FIELD_RULES,
    normalize_extracted_fields,
    normalize_field,
)


def test_normalize_field_collapses_whitespace_and_blanks():
    assert normalize_field(None) is None
    assert normalize_field("") is None
    assert normalize_field("   ") is None
    assert normalize_field("  Staatliche   Kunsthalle,\nKarlsruhe  ") == (
        "Staatliche Kunsthalle, Karlsruhe"
    )


def test_normalize_extracted_fields():
    fields = normalize_extracted_fields(
        ExtractedFields(
            project_id="  EQDD-1  ",
            project_name="  A\nB  ",
        )
    )
    assert fields.project_id == "EQDD-1"
    assert fields.project_name == "A B"


def test_prompts_include_consistency_rules():
    assert "longer official title" in FIELD_RULES
    assert FIELD_RULES in gemini_service.AGENT_PROMPT
    assert FIELD_RULES in gemini_service.FILE_API_PROMPT


def test_agent_generate_content_uses_temperature_zero(monkeypatch):
    pages = ["Project ID: ABC\nProject Name: Demo\n"]
    submit_fc = SimpleNamespace(
        name="submit_extraction",
        args={
            "project_id": "  ABC  ",
            "project_name": "  Demo\nBuilding  ",
            "confidence": "high",
        },
    )
    turn = MagicMock()
    turn.function_calls = [submit_fc]
    turn.candidates = [
        SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))
    ]
    client = MagicMock()
    client.models.generate_content.return_value = turn

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    get_settings.cache_clear()

    fields, raw = gemini_service._agentic_extract(client, pages)
    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.temperature == 0.0
    assert fields.project_id == "ABC"
    assert fields.project_name == "Demo Building"
    assert raw["final"]["project_name"] == "Demo Building"
