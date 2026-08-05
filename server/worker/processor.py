"""Worker job processor."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import time
from pathlib import Path
from typing import Any
from uuid import UUID

import asyncpg

from config import get_settings
from repositories import documents as documents_repo
from schemas import DocumentStatus
from services import extraction as extraction_service
from services import queue as queue_service
from services import storage as storage_service
from services.progress import ProgressReporter, band_percent, default_message

logger = logging.getLogger(__name__)


async def _heartbeat(
    pool: asyncpg.Pool,
    msg_id: int,
    stop: asyncio.Event,
    document_id: UUID,
) -> None:
    """Extend VT on a short-lived connection each tick (never share conn with main flow)."""
    settings = get_settings()
    while not stop.is_set():
        try:
            await asyncio.wait_for(
                stop.wait(),
                timeout=settings.worker_heartbeat_interval_seconds,
            )
            return
        except TimeoutError:
            try:
                async with pool.acquire() as conn:
                    await queue_service.set_vt(
                        conn,
                        msg_id,
                        settings.worker_visibility_timeout_seconds,
                    )
            except Exception:  # noqa: BLE001
                logger.exception(
                    "document_id=%s msg_id=%s event=vt_extend_failed",
                    document_id,
                    msg_id,
                )


async def process_message(pool: asyncpg.Pool, message: dict[str, Any]) -> None:
    settings = get_settings()
    msg_id = int(message["msg_id"])
    read_ct = int(message.get("read_ct") or 1)
    payload = message.get("message") or {}
    if isinstance(payload, str):
        payload = json.loads(payload)

    document_id = UUID(str(payload["document_id"]))
    started = time.perf_counter()
    logger.info(
        "document_id=%s msg_id=%s read_ct=%s event=processing_start",
        document_id,
        msg_id,
        read_ct,
    )

    async with pool.acquire() as conn:
        status = await documents_repo.get_status(conn, document_id)
        if status is None:
            logger.warning(
                "document_id=%s msg_id=%s event=missing_document action=archive",
                document_id,
                msg_id,
            )
            await queue_service.archive(conn, msg_id)
            return
        if status in (DocumentStatus.completed, DocumentStatus.error):
            logger.info(
                "document_id=%s msg_id=%s event=already_terminal status=%s action=delete",
                document_id,
                msg_id,
                status.value,
            )
            await queue_service.delete(conn, msg_id)
            return

        if read_ct > settings.worker_max_attempts:
            await documents_repo.mark_error(
                conn,
                document_id,
                f"Exceeded max attempts ({settings.worker_max_attempts})",
                permanent=True,
            )
            await queue_service.archive(conn, msg_id)
            duration_ms = int((time.perf_counter() - started) * 1000)
            logger.warning(
                "document_id=%s msg_id=%s event=max_attempts job_duration_ms=%s",
                document_id,
                msg_id,
                duration_ms,
            )
            return

        doc = await documents_repo.mark_processing(conn, document_id)
        if not doc:
            status = await documents_repo.get_status(conn, document_id)
            if status in (DocumentStatus.completed, DocumentStatus.error):
                await queue_service.delete(conn, msg_id)
            return
        storage_path = doc["storage_path"]
        storage_bucket = doc["storage_bucket"]

    # Connection released before long Gemini work; heartbeat uses its own acquires.
    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_heartbeat(pool, msg_id, stop, document_id))
    loop = asyncio.get_running_loop()
    reporter = ProgressReporter(pool, document_id, loop)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        reporter.emit_stage("downloading", fraction=0.5, force=True)
        await storage_service.download_file_to_path(
            key=storage_path,
            bucket=storage_bucket,
            dest_path=str(tmp_path),
        )
        reporter.emit_stage("downloading", fraction=1.0, force=True)
        await reporter.drain()

        fields, raw_obj, file_uri = await extraction_service.extract_from_pdf(
            tmp_path,
            on_progress=reporter.as_callback(),
        )
        await reporter.drain()

        reporter.report(
            band_percent("saving", 0.5),
            "saving",
            default_message("saving"),
            None,
            force=True,
        )
        await reporter.drain()

        async with pool.acquire() as conn:
            await documents_repo.mark_completed(
                conn,
                document_id,
                project_id=fields.project_id,
                project_name=fields.project_name,
                raw_gemini_output=json.dumps(raw_obj),
                gemini_file_uri=file_uri,
            )
            await queue_service.delete(conn, msg_id)
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "document_id=%s msg_id=%s event=completed provider=%s job_duration_ms=%s",
            document_id,
            msg_id,
            (raw_obj or {}).get("_provider"),
            duration_ms,
        )
    except extraction_service.ExtractionError as exc:
        await reporter.drain()
        permanent = read_ct >= settings.worker_max_attempts
        async with pool.acquire() as conn:
            await documents_repo.mark_error(
                conn,
                document_id,
                str(exc),
                permanent=permanent,
                raw_gemini_output=json.dumps(exc.raw_output) if exc.raw_output is not None else None,
            )
            if permanent:
                await queue_service.archive(conn, msg_id)
            else:
                await queue_service.set_vt(conn, msg_id, 15)
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.warning(
            "document_id=%s msg_id=%s event=extraction_failed permanent=%s "
            "job_duration_ms=%s error=%s",
            document_id,
            msg_id,
            permanent,
            duration_ms,
            exc,
        )
    except Exception as exc:  # noqa: BLE001
        await reporter.drain()
        permanent = read_ct >= settings.worker_max_attempts
        async with pool.acquire() as conn:
            await documents_repo.mark_error(
                conn,
                document_id,
                str(exc),
                permanent=permanent,
            )
            if permanent:
                await queue_service.archive(conn, msg_id)
            else:
                await queue_service.set_vt(conn, msg_id, 15)
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.exception(
            "document_id=%s msg_id=%s event=unexpected_failure permanent=%s "
            "job_duration_ms=%s",
            document_id,
            msg_id,
            permanent,
            duration_ms,
        )
    finally:
        stop.set()
        await heartbeat
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
