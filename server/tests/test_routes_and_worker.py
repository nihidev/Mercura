"""HTTP route and worker tests with Gemini/storage/DB mocked."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from repositories import documents as documents_repo
from schemas import DocumentStatus
from services import gemini as gemini_service
from services.events import EventBroadcaster, event_stream


def _doc_row(**overrides: Any) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    doc_id = overrides.pop("id", uuid4())
    base = {
        "id": doc_id,
        "original_filename": "spec.pdf",
        "status": "pending",
        "project_id": "P-1",
        "project_name": "Tower",
        "error_message": None,
        "created_at": now,
        "updated_at": now,
        "processing_started_at": None,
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
        self.acquire_count = 0

    def acquire(self) -> _FakeAcquire:
        self.acquire_count += 1
        return _FakeAcquire(self._conn)


class _FakeTx:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *args: Any) -> None:
        return None


def _fake_conn() -> MagicMock:
    conn = MagicMock()
    conn.transaction = MagicMock(return_value=_FakeTx())
    return conn


@pytest.fixture
def api_app() -> FastAPI:
    from routers import documents as documents_router

    app = FastAPI()
    app.include_router(documents_router.router)
    return app


@pytest.fixture
async def client(api_app: FastAPI):
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_upload_returns_202(client: AsyncClient):
    row = _doc_row()
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch("routers.documents.storage_service.upload_file", new_callable=AsyncMock) as upload,
        patch("routers.documents.documents_repo.insert_document", new_callable=AsyncMock) as insert,
        patch("routers.documents.queue_service.enqueue", new_callable=AsyncMock, return_value=1),
    ):
        insert.return_value = row
        files = {"files": ("spec.pdf", BytesIO(b"%PDF-1.7\ndata"), "application/pdf")}
        res = await client.post("/api/documents", files=files)

    assert res.status_code == 202
    body = res.json()
    assert len(body["documents"]) == 1
    assert body["documents"][0]["status"] == "pending"
    upload.assert_awaited_once()
    insert.assert_awaited_once()


@pytest.mark.asyncio
async def test_upload_rejects_non_pdf_magic(client: AsyncClient):
    with patch("routers.documents.get_pool"):
        files = {"files": ("spec.pdf", BytesIO(b"not-a-pdf"), "application/pdf")}
        res = await client.post("/api/documents", files=files)
    assert res.status_code == 400
    assert "valid PDF" in res.json()["detail"]


@pytest.mark.asyncio
async def test_patch_clears_fields_with_null(client: AsyncClient):
    doc_id = uuid4()
    cleared = _doc_row(id=doc_id, project_id=None, project_name=None)
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.update_document_fields",
            new_callable=AsyncMock,
            return_value=cleared,
        ) as update,
    ):
        res = await client.patch(
            f"/api/documents/{doc_id}",
            json={"project_id": None, "project_name": None},
        )

    assert res.status_code == 200
    assert res.json()["project_id"] is None
    assert res.json()["project_name"] is None
    update.assert_awaited_once_with(
        conn,
        doc_id,
        project_id=None,
        project_name=None,
    )


@pytest.mark.asyncio
async def test_delete_document_removes_row_and_storage(client: AsyncClient):
    doc_id = uuid4()
    row = _doc_row(id=doc_id)
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.delete_document",
            new_callable=AsyncMock,
            return_value=row,
        ) as delete_row,
        patch(
            "routers.documents.storage_service.delete_object",
            new_callable=AsyncMock,
        ) as delete_storage,
    ):
        res = await client.delete(f"/api/documents/{doc_id}")

    assert res.status_code == 204
    delete_row.assert_awaited_once_with(conn, doc_id)
    delete_storage.assert_awaited_once_with(
        key=row["storage_path"],
        bucket=row["storage_bucket"],
    )


@pytest.mark.asyncio
async def test_delete_document_not_found(client: AsyncClient):
    doc_id = uuid4()
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.delete_document",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch(
            "routers.documents.storage_service.delete_object",
            new_callable=AsyncMock,
        ) as delete_storage,
    ):
        res = await client.delete(f"/api/documents/{doc_id}")

    assert res.status_code == 404
    delete_storage.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_document_succeeds_if_storage_cleanup_fails(client: AsyncClient):
    doc_id = uuid4()
    row = _doc_row(id=doc_id)
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.delete_document",
            new_callable=AsyncMock,
            return_value=row,
        ),
        patch(
            "routers.documents.storage_service.delete_object",
            new_callable=AsyncMock,
            side_effect=RuntimeError("storage down"),
        ),
    ):
        res = await client.delete(f"/api/documents/{doc_id}")

    assert res.status_code == 204


@pytest.mark.asyncio
async def test_retry_only_on_error(client: AsyncClient):
    doc_id = uuid4()
    existing = _doc_row(id=doc_id, status="completed")
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.prepare_retry",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch(
            "routers.documents.documents_repo.get_document",
            new_callable=AsyncMock,
            return_value=existing,
        ),
    ):
        res = await client.post(f"/api/documents/{doc_id}/retry")

    assert res.status_code == 400
    assert "Only error documents" in res.json()["detail"]


@pytest.mark.asyncio
async def test_retry_on_error_enqueues(client: AsyncClient):
    doc_id = uuid4()
    retried = _doc_row(id=doc_id, status="pending", error_message=None)
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.prepare_retry",
            new_callable=AsyncMock,
            return_value=retried,
        ),
        patch("routers.documents.queue_service.enqueue", new_callable=AsyncMock, return_value=9) as enq,
    ):
        res = await client.post(f"/api/documents/{doc_id}/retry")

    assert res.status_code == 200
    assert res.json()["status"] == "pending"
    enq.assert_awaited_once()


@pytest.mark.asyncio
async def test_comments_crud(client: AsyncClient):
    doc_id = uuid4()
    now = datetime.now(timezone.utc)
    comment = {
        "id": uuid4(),
        "document_id": doc_id,
        "body": "Looks good",
        "created_at": now,
    }
    conn = _fake_conn()
    pool = _FakePool(conn)

    with (
        patch("routers.documents.get_pool", return_value=pool),
        patch(
            "routers.documents.documents_repo.get_document",
            new_callable=AsyncMock,
            return_value=_doc_row(id=doc_id),
        ),
        patch(
            "routers.documents.comments_repo.add_comment",
            new_callable=AsyncMock,
            return_value=comment,
        ),
        patch(
            "routers.documents.comments_repo.list_comments",
            new_callable=AsyncMock,
            return_value=[comment],
        ),
    ):
        create = await client.post(
            f"/api/documents/{doc_id}/comments",
            json={"body": "Looks good"},
        )
        listed = await client.get(f"/api/documents/{doc_id}/comments")

    assert create.status_code == 201
    assert create.json()["body"] == "Looks good"
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_update_document_fields_sql_is_full_replace():
    """Null means clear — assignment must not wrap values in COALESCE."""
    import inspect

    src = inspect.getsource(documents_repo.update_document_fields)
    assert "project_id = $2" in src
    assert "project_name = $3" in src
    assert "COALESCE($2" not in src
    assert "COALESCE($3" not in src


def test_gemini_malformed_json_attaches_raw_output():
    path = Path("/tmp/fake.pdf")
    uploaded = MagicMock(name="files/x", uri="files/x", state="ACTIVE")
    response = MagicMock(text="not-json{{{")

    client = MagicMock()
    client.files.upload.return_value = uploaded
    client.files.get.return_value = uploaded
    client.models.generate_content.return_value = response

    with (
        patch.object(gemini_service, "_client", return_value=client),
        patch.object(gemini_service, "extract_pages", return_value=["", ""]),
        patch.object(gemini_service, "_upload_and_wait", return_value=uploaded),
    ):
        with pytest.raises(gemini_service.GeminiExtractionError) as exc_info:
            gemini_service._extract_sync(path)

    assert exc_info.value.raw_output is not None
    assert exc_info.value.raw_output.get("path") == "file_api_fallback"
    assert exc_info.value.raw_output.get("raw_text") == "not-json{{{"
    client.files.delete.assert_called_once()


@pytest.mark.asyncio
async def test_worker_persists_raw_on_malformed_gemini():
    from services import extraction as extraction_service
    from worker.processor import process_message

    doc_id = uuid4()
    doc = _doc_row(id=doc_id, status="processing")
    conn = _fake_conn()
    pool = _FakePool(conn)
    message = {
        "msg_id": 42,
        "read_ct": 3,  # >= max attempts → permanent error
        "message": {"document_id": str(doc_id)},
    }
    err = extraction_service.ExtractionError(
        "gemini: Gemini returned non-JSON output",
        raw_output={"raw_text": "oops"},
    )

    with (
        patch("worker.processor.documents_repo.get_status", new_callable=AsyncMock) as get_status,
        patch(
            "worker.processor.documents_repo.mark_processing",
            new_callable=AsyncMock,
            return_value=doc,
        ),
        patch(
            "worker.processor.documents_repo.mark_error",
            new_callable=AsyncMock,
        ) as mark_error,
        patch("worker.processor.queue_service.archive", new_callable=AsyncMock) as archive,
        patch(
            "worker.processor.storage_service.download_file_to_path",
            new_callable=AsyncMock,
        ),
        patch(
            "worker.processor.extraction_service.extract_from_pdf",
            new_callable=AsyncMock,
            side_effect=err,
        ),
        patch("worker.processor.get_settings") as settings,
    ):
        get_status.return_value = DocumentStatus.pending
        settings.return_value = MagicMock(
            worker_max_attempts=3,
            worker_heartbeat_interval_seconds=40,
            worker_visibility_timeout_seconds=120,
        )
        await process_message(pool, message)

    mark_error.assert_awaited_once()
    kwargs = mark_error.await_args.kwargs
    assert kwargs["permanent"] is True
    assert json.loads(kwargs["raw_gemini_output"]) == {"raw_text": "oops"}
    archive.assert_awaited_once()
    assert pool.acquire_count >= 2


@pytest.mark.asyncio
async def test_worker_max_attempts_archives_without_gemini():
    from worker.processor import process_message

    doc_id = uuid4()
    conn = _fake_conn()
    pool = _FakePool(conn)
    message = {
        "msg_id": 7,
        "read_ct": 4,
        "message": {"document_id": str(doc_id)},
    }

    with (
        patch(
            "worker.processor.documents_repo.get_status",
            new_callable=AsyncMock,
            return_value=DocumentStatus.pending,
        ),
        patch("worker.processor.documents_repo.mark_error", new_callable=AsyncMock) as mark_error,
        patch("worker.processor.queue_service.archive", new_callable=AsyncMock) as archive,
        patch(
            "worker.processor.extraction_service.extract_from_pdf",
            new_callable=AsyncMock,
        ) as extract,
        patch("worker.processor.get_settings") as settings,
    ):
        settings.return_value = MagicMock(
            worker_max_attempts=3,
            worker_heartbeat_interval_seconds=40,
            worker_visibility_timeout_seconds=120,
        )
        await process_message(pool, message)

    mark_error.assert_awaited_once()
    assert mark_error.await_args.kwargs["permanent"] is True
    archive.assert_awaited_once()
    extract.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_vt_heartbeat_during_long_extraction():
    """Long extraction should extend pgmq VT multiple times via heartbeat."""
    import asyncio

    from schemas import ExtractedFields
    from worker.processor import process_message

    doc_id = uuid4()
    doc = _doc_row(id=doc_id, status="processing")
    conn = _fake_conn()
    pool = _FakePool(conn)
    message = {
        "msg_id": 99,
        "read_ct": 1,
        "message": {"document_id": str(doc_id)},
    }
    set_vt = AsyncMock()

    async def slow_extract(*_args, **_kwargs):
        await asyncio.sleep(0.35)
        return (
            ExtractedFields(project_id="P", project_name="N"),
            {"path": "agentic", "final": {}, "trace": []},
            None,
        )

    with (
        patch(
            "worker.processor.documents_repo.get_status",
            new_callable=AsyncMock,
            return_value=DocumentStatus.pending,
        ),
        patch(
            "worker.processor.documents_repo.mark_processing",
            new_callable=AsyncMock,
            return_value=doc,
        ),
        patch(
            "worker.processor.documents_repo.mark_completed",
            new_callable=AsyncMock,
        ) as mark_completed,
        patch(
            "worker.processor.documents_repo.update_progress",
            new_callable=AsyncMock,
        ),
        patch("worker.processor.queue_service.delete", new_callable=AsyncMock),
        patch("worker.processor.queue_service.set_vt", new=set_vt),
        patch(
            "worker.processor.storage_service.download_file_to_path",
            new_callable=AsyncMock,
        ),
        patch(
            "worker.processor.extraction_service.extract_from_pdf",
            new_callable=AsyncMock,
            side_effect=slow_extract,
        ),
        patch("worker.processor.get_settings") as settings,
    ):
        settings.return_value = MagicMock(
            worker_max_attempts=3,
            worker_heartbeat_interval_seconds=0.1,
            worker_visibility_timeout_seconds=120,
        )
        await process_message(pool, message)

    mark_completed.assert_awaited_once()
    assert set_vt.await_count >= 2
    for call in set_vt.await_args_list:
        assert call.args[1] == 99
        assert call.args[2] == 120


@pytest.mark.asyncio
async def test_sse_backpressure_signals_reconnect():
    broadcaster = EventBroadcaster()
    queue = broadcaster.subscribe()
    # Fill to capacity
    for i in range(100):
        queue.put_nowait(f'{{"id": "{i}"}}')

    broadcaster._fanout('{"id": "overflow"}')

    assert queue not in broadcaster._subscribers
    # Drain until reconnect sentinel
    sentinel = None
    while not queue.empty():
        item = queue.get_nowait()
        if item is None:
            sentinel = item
            break
    assert sentinel is None


@pytest.mark.asyncio
async def test_event_stream_exits_on_reconnect_sentinel():
    broadcaster = EventBroadcaster()

    with patch("services.events.broadcaster", broadcaster):
        agen = event_stream()
        first = await agen.__anext__()
        assert first == ": connected\n\n"
        assert len(broadcaster._subscribers) == 1
        sub = next(iter(broadcaster._subscribers))
        sub.put_nowait(None)
        with pytest.raises(StopAsyncIteration):
            await agen.__anext__()
        assert len(broadcaster._subscribers) == 0
