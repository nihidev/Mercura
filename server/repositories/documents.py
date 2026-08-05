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
               progress_pct, progress_stage, progress_message, progress_meta
        FROM documents
        ORDER BY created_at DESC
        """
    )
    return [_row_to_dict(r) for r in rows]


async def get_document(conn: asyncpg.Connection, document_id: UUID) -> dict[str, Any] | None:
    row = await conn.fetchrow("SELECT * FROM documents WHERE id = $1", document_id)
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
          progress_pct = $2,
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
