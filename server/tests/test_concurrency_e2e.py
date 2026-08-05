"""End-to-end concurrency proof: N uploads process overlapping in wall time.

Default (always runs): mocked storage/Gemini pipeline via the worker processor —
proves concurrent process_message does not serialize.

Optional live run against a running API+worker:
  MERCURA_LIVE_CONCURRENCY=1 python -m scripts.concurrency_proof
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from schemas import DocumentStatus, ExtractedFields


class _FakeAcquire:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    async def __aenter__(self) -> Any:
        return self._conn

    async def __aexit__(self, *args: Any) -> None:
        return None


class _FakePool:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def acquire(self) -> _FakeAcquire:
        return _FakeAcquire(self._conn)


class _FakeTx:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *args: Any) -> None:
        return None


def _doc_row(doc_id: Any, **overrides: Any) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    base = {
        "id": doc_id,
        "original_filename": "spec.pdf",
        "status": "processing",
        "project_id": None,
        "project_name": None,
        "error_message": None,
        "created_at": now,
        "updated_at": now,
        "processing_started_at": now,
        "processing_completed_at": None,
        "storage_bucket": "spec-pdfs",
        "storage_path": f"{doc_id}/spec.pdf",
        "raw_gemini_output": None,
        "gemini_file_uri": None,
        "progress_pct": 0,
        "progress_stage": "queued",
        "progress_message": "Waiting in queue",
        "progress_meta": None,
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_n_documents_process_without_serializing():
    """N slow extractions overlap: wall time << N × single-job duration."""
    from worker.processor import process_message

    n = 4
    delay = 0.25
    in_flight = 0
    max_in_flight = 0
    lock = asyncio.Lock()
    conn = MagicMock()
    conn.transaction = MagicMock(return_value=_FakeTx())
    pool = _FakePool(conn)

    async def slow_extract(*_args, **_kwargs):
        nonlocal in_flight, max_in_flight
        async with lock:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
        try:
            await asyncio.sleep(delay)
            return (
                ExtractedFields(project_id="P", project_name="N"),
                {"path": "agentic", "final": {"confidence": "high"}, "_provider": "gemini"},
                None,
            )
        finally:
            async with lock:
                in_flight -= 1

    docs = [_doc_row(uuid4()) for _ in range(n)]
    messages = [
        {"msg_id": i + 1, "read_ct": 1, "message": {"document_id": str(doc["id"])}}
        for i, doc in enumerate(docs)
    ]

    status_map = {doc["id"]: DocumentStatus.pending for doc in docs}
    doc_map = {doc["id"]: doc for doc in docs}

    async def get_status(_conn, document_id):
        return status_map[document_id]

    async def mark_processing(_conn, document_id):
        status_map[document_id] = DocumentStatus.processing
        return doc_map[document_id]

    async def mark_completed(_conn, document_id, **_kwargs):
        status_map[document_id] = DocumentStatus.completed
        return doc_map[document_id]

    with (
        patch("worker.processor.documents_repo.get_status", new_callable=AsyncMock, side_effect=get_status),
        patch(
            "worker.processor.documents_repo.mark_processing",
            new_callable=AsyncMock,
            side_effect=mark_processing,
        ),
        patch(
            "worker.processor.documents_repo.mark_completed",
            new_callable=AsyncMock,
            side_effect=mark_completed,
        ),
        patch("worker.processor.documents_repo.update_progress", new_callable=AsyncMock),
        patch("worker.processor.queue_service.delete", new_callable=AsyncMock),
        patch("worker.processor.queue_service.set_vt", new_callable=AsyncMock),
        patch("worker.processor.storage_service.download_file_to_path", new_callable=AsyncMock),
        patch(
            "worker.processor.extraction_service.extract_from_pdf",
            new_callable=AsyncMock,
            side_effect=slow_extract,
        ),
        patch("worker.processor.get_settings") as settings,
    ):
        settings.return_value = MagicMock(
            worker_max_attempts=3,
            worker_heartbeat_interval_seconds=40,
            worker_visibility_timeout_seconds=120,
        )
        started = time.perf_counter()
        await asyncio.gather(*(process_message(pool, msg) for msg in messages))
        elapsed = time.perf_counter() - started

    assert max_in_flight == n
    # Serial would be ~n*delay; concurrent should finish near one delay (+overhead).
    assert elapsed < (n * delay) * 0.6
    assert all(s == DocumentStatus.completed for s in status_map.values())
