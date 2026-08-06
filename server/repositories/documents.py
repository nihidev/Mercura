"""Document repository (raw SQL)."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import asyncpg

from schemas import DocumentStatus


def _row_to_dict(row: asyncpg.Record) -> dict[str, Any]:
    return dict(row)


async def insert_document(
    conn: asyncpg.Connection,
    *,
    document_id: UUID,
    original_filename: str,
    storage_bucket: str,
    storage_path: str,
) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        INSERT INTO documents (
          id, original_filename, storage_bucket, storage_path, status,
          progress_pct, progress_stage, progress_message
        )
        VALUES ($1, $2, $3, $4, 'pending', 0, 'queued', 'Waiting in queue')
        RETURNING *
        """,
        document_id,
        original_filename,
        storage_bucket,
        storage_path,
    )
    assert row is not None
    return _row_to_dict(row)


async def list_documents(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT id, original_filename, status, project_id, project_name,
               error_message, created_at, updated_at,
               processing_started_at, processing_completed_at,
               progress_pct, progress_stage, progress_message, progress_meta,
               raw_gemini_output #>> '{final,confidence}' AS extraction_confidence
        FROM documents
        ORDER BY created_at DESC
        """
    )
    return [_row_to_dict(r) for r in rows]


async def pipeline_stats(conn: asyncpg.Connection) -> dict[str, Any]:
    """Aggregate processing outcomes for a lightweight ops view."""
    row = await conn.fetchrow(
        """
        SELECT
          count(*)::int AS total,
          count(*) FILTER (WHERE status = 'pending')::int AS pending,
          count(*) FILTER (WHERE status = 'processing')::int AS processing,
          count(*) FILTER (WHERE status = 'completed')::int AS completed,
          count(*) FILTER (WHERE status = 'error')::int AS error,
          avg(
            EXTRACT(EPOCH FROM (processing_completed_at - processing_started_at)) * 1000
          ) FILTER (
            WHERE status = 'completed'
              AND processing_started_at IS NOT NULL
              AND processing_completed_at IS NOT NULL
          ) AS avg_processing_ms,
          count(*) FILTER (
            WHERE coalesce(raw_gemini_output->>'path', '') = 'agentic'
          )::int AS path_agentic,
          count(*) FILTER (
            WHERE coalesce(raw_gemini_output->>'path', '') = 'file_api_fallback'
          )::int AS path_file_api,
          count(*) FILTER (
            WHERE coalesce(raw_gemini_output->>'_provider', '') = 'openai'
               OR coalesce(raw_gemini_output->>'path', '') = 'openai'
          )::int AS path_openai
        FROM documents
        """
    )
    assert row is not None
    total = int(row["total"] or 0)
    completed = int(row["completed"] or 0)
    error = int(row["error"] or 0)
    terminal = completed + error
    agentic = int(row["path_agentic"] or 0)
    file_api = int(row["path_file_api"] or 0)
    openai = int(row["path_openai"] or 0)
    classified = agentic + file_api + openai
    avg_ms = row["avg_processing_ms"]
    return {
        "total": total,
        "pending": int(row["pending"] or 0),
        "processing": int(row["processing"] or 0),
        "completed": completed,
        "error": error,
        "success_rate": (completed / terminal) if terminal else None,
        "avg_processing_ms": float(avg_ms) if avg_ms is not None else None,
        "by_path": {
            "agentic": agentic,
            "file_api_fallback": file_api,
            "openai": openai,
            "other": max(0, completed - classified),
        },
    }


async def get_document(conn: asyncpg.Connection, document_id: UUID) -> dict[str, Any] | None:
    row = await conn.fetchrow("SELECT * FROM documents WHERE id = $1", document_id)
    return _row_to_dict(row) if row else None


async def delete_document(conn: asyncpg.Connection, document_id: UUID) -> dict[str, Any] | None:
    """Delete the document row (comments cascade). Returns the deleted row, or None if missing."""
    row = await conn.fetchrow(
        "DELETE FROM documents WHERE id = $1 RETURNING *",
        document_id,
    )
    return _row_to_dict(row) if row else None


async def update_document_fields(
    conn: asyncpg.Connection,
    document_id: UUID,
    *,
    project_id: str | None,
    project_name: str | None,
) -> dict[str, Any] | None:
    # Full replace: null clears the field (unlike mark_completed's COALESCE fill-if-null).
    row = await conn.fetchrow(
        """
        UPDATE documents
        SET
          project_id = $2,
          project_name = $3
        WHERE id = $1
        RETURNING *
        """,
        document_id,
        project_id,
        project_name,
    )
    return _row_to_dict(row) if row else None


async def mark_processing(conn: asyncpg.Connection, document_id: UUID) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        """
        UPDATE documents
        SET status = 'processing',
            processing_started_at = COALESCE(processing_started_at, now()),
            error_message = NULL,
            progress_pct = 5,
            progress_stage = 'downloading',
            progress_message = 'Downloading PDF'
        WHERE id = $1
          AND status IN ('pending', 'processing')
        RETURNING *
        """,
        document_id,
    )
    return _row_to_dict(row) if row else None


async def update_progress(
    conn: asyncpg.Connection,
    document_id: UUID,
    *,
    progress_pct: int,
    progress_stage: str,
    progress_message: str,
    progress_meta: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    pct = max(0, min(100, int(progress_pct)))
    meta_json = json.dumps(progress_meta) if progress_meta is not None else None
    row = await conn.fetchrow(
        """
        UPDATE documents
        SET
          progress_pct = GREATEST(progress_pct, $2),
          progress_stage = $3,
          progress_message = $4,
          progress_meta = COALESCE($5::jsonb, progress_meta)
        WHERE id = $1
          AND status = 'processing'
        RETURNING *
        """,
        document_id,
        pct,
        progress_stage,
        progress_message,
        meta_json,
    )
    return _row_to_dict(row) if row else None


async def mark_completed(
    conn: asyncpg.Connection,
    document_id: UUID,
    *,
    project_id: str | None,
    project_name: str | None,
    raw_gemini_output: Any,
    gemini_file_uri: str | None,
) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        """
        UPDATE documents
        SET
          status = 'completed',
          project_id = COALESCE(project_id, $2),
          project_name = COALESCE(project_name, $3),
          raw_gemini_output = $4::jsonb,
          gemini_file_uri = $5,
          error_message = NULL,
          processing_completed_at = now(),
          progress_pct = 100,
          progress_stage = 'completed',
          progress_message = 'Complete'
        WHERE id = $1
        RETURNING *
        """,
        document_id,
        project_id,
        project_name,
        raw_gemini_output,
        gemini_file_uri,
    )
    return _row_to_dict(row) if row else None


async def mark_error(
    conn: asyncpg.Connection,
    document_id: UUID,
    error_message: str,
    *,
    permanent: bool = False,
    raw_gemini_output: Any | None = None,
) -> dict[str, Any] | None:
    if permanent:
        row = await conn.fetchrow(
            """
            UPDATE documents
            SET status = 'error',
                error_message = $2,
                raw_gemini_output = COALESCE($3::jsonb, raw_gemini_output),
                processing_completed_at = now(),
                progress_stage = 'error',
                progress_message = 'Failed'
            WHERE id = $1
            RETURNING *
            """,
            document_id,
            error_message,
            raw_gemini_output,
        )
    else:
        row = await conn.fetchrow(
            """
            UPDATE documents
            SET status = 'pending',
                error_message = $2,
                raw_gemini_output = COALESCE($3::jsonb, raw_gemini_output),
                progress_pct = 0,
                progress_stage = 'queued',
                progress_message = 'Waiting in queue (retry)'
            WHERE id = $1
            RETURNING *
            """,
            document_id,
            error_message,
            raw_gemini_output,
        )
    return _row_to_dict(row) if row else None


async def prepare_retry(conn: asyncpg.Connection, document_id: UUID) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        """
        UPDATE documents
        SET status = 'pending',
            error_message = NULL,
            processing_started_at = NULL,
            processing_completed_at = NULL,
            progress_pct = 0,
            progress_stage = 'queued',
            progress_message = 'Waiting in queue',
            progress_meta = NULL
        WHERE id = $1
          AND status = 'error'
        RETURNING *
        """,
        document_id,
    )
    return _row_to_dict(row) if row else None


async def get_status(conn: asyncpg.Connection, document_id: UUID) -> DocumentStatus | None:
    value = await conn.fetchval("SELECT status FROM documents WHERE id = $1", document_id)
    return DocumentStatus(value) if value else None
