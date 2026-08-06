"""Document HTTP routes."""

from __future__ import annotations

import logging
import re
import uuid
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from config import get_settings
from db import get_pool
from repositories import comments as comments_repo
from repositories import documents as documents_repo
from schemas import (
    CommentIn,
    CommentOut,
    DocumentDetailOut,
    DocumentOut,
    DocumentUpdateIn,
    FileUrlOut,
    UploadResponse,
)
from services import queue as queue_service
from services import storage as storage_service
from services.pdf_validation import looks_like_pdf

router = APIRouter(prefix="/api/documents", tags=["documents"])
logger = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_filename(name: str) -> str:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = _SAFE_NAME.sub("_", base).strip("._") or "document.pdf"
    if cleaned.lower().endswith(".pdf"):
        cleaned = cleaned[: -4] + ".pdf"
    else:
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


def _maybe_json_object(value: object) -> object:
    """Postgres/asyncpg may return JSON/JSONB columns as already-decoded dicts or as strings."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in "{[":
        return value
    try:
        import json

        return json.loads(text)
    except json.JSONDecodeError:
        return value


def _extraction_confidence(row: dict) -> str | None:
    existing = row.get("extraction_confidence")
    if isinstance(existing, str) and existing.strip():
        return existing.strip().lower()
    raw = _maybe_json_object(row.get("raw_gemini_output"))
    if isinstance(raw, dict):
        final = raw.get("final")
        if isinstance(final, dict):
            conf = final.get("confidence")
            if isinstance(conf, str) and conf.strip():
                return conf.strip().lower()
    return None


def _to_document_out(row: dict) -> DocumentOut:
    payload = dict(row)
    if "progress_meta" in payload:
        payload["progress_meta"] = _maybe_json_object(payload.get("progress_meta"))
    if "raw_gemini_output" in payload:
        payload["raw_gemini_output"] = _maybe_json_object(payload.get("raw_gemini_output"))
    payload["extraction_confidence"] = _extraction_confidence(payload)
    return DocumentOut.model_validate(payload)


@router.post("", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(
    files: Annotated[list[UploadFile], File(...)],
) -> UploadResponse:
    settings = get_settings()
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    pool = get_pool()
    created: list[DocumentOut] = []

    for upload in files:
        filename = upload.filename or "document.pdf"
        content_type = (upload.content_type or "").lower()
        if content_type not in ("application/pdf", "application/x-pdf", "") and not filename.lower().endswith(
            ".pdf"
        ):
            raise HTTPException(status_code=400, detail=f"Only PDF files are allowed: {filename}")

        data = await upload.read()
        if len(data) == 0:
            raise HTTPException(status_code=400, detail=f"Empty file: {filename}")
        if len(data) > settings.max_upload_size_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds max size ({settings.max_upload_size_bytes} bytes): {filename}",
            )
        if not looks_like_pdf(data):
            raise HTTPException(
                status_code=400,
                detail=f"File is not a valid PDF (missing %PDF- header): {filename}",
            )

        document_id = uuid.uuid4()
        safe_name = _sanitize_filename(filename)
        storage_path = f"{document_id}/{safe_name}"

        from io import BytesIO

        try:
            await storage_service.upload_file(
                key=storage_path,
                fileobj=BytesIO(data),
                content_type="application/pdf",
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"Storage upload failed: {exc}") from exc

        async with pool.acquire() as conn:
            try:
                async with conn.transaction():
                    row = await documents_repo.insert_document(
                        conn,
                        document_id=document_id,
                        original_filename=filename,
                        storage_bucket=settings.supabase_storage_bucket,
                        storage_path=storage_path,
                    )
                    await queue_service.enqueue(conn, document_id)
            except Exception as exc:  # noqa: BLE001
                try:
                    await storage_service.delete_object(key=storage_path)
                except Exception:  # noqa: BLE001
                    pass
                raise HTTPException(status_code=500, detail=f"Failed to persist document: {exc}") from exc

        logger.info(
            "document_id=%s event=uploaded filename=%s bytes=%s",
            document_id,
            filename,
            len(data),
        )
        created.append(_to_document_out(row))

    return UploadResponse(documents=created)


@router.get("", response_model=list[DocumentOut])
async def list_documents() -> list[DocumentOut]:
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await documents_repo.list_documents(conn)
    return [_to_document_out(r) for r in rows]


@router.get("/{document_id}", response_model=DocumentDetailOut)
async def get_document(document_id: UUID) -> DocumentDetailOut:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await documents_repo.get_document(conn, document_id)
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        comment_rows = await comments_repo.list_comments(conn, document_id)
    payload = dict(row)
    if "progress_meta" in payload:
        payload["progress_meta"] = _maybe_json_object(payload.get("progress_meta"))
    if "raw_gemini_output" in payload:
        payload["raw_gemini_output"] = _maybe_json_object(payload.get("raw_gemini_output"))
    payload["extraction_confidence"] = _extraction_confidence(payload)
    payload["comments"] = [CommentOut.model_validate(c) for c in comment_rows]
    return DocumentDetailOut.model_validate(payload)


@router.patch("/{document_id}", response_model=DocumentOut)
async def update_document(document_id: UUID, body: DocumentUpdateIn) -> DocumentOut:
    # Null values clear fields (full replace). Reject only an empty body {}.
    if not body.model_fields_set:
        raise HTTPException(status_code=400, detail="No fields to update")
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await documents_repo.update_document_fields(
            conn,
            document_id,
            project_id=body.project_id,
            project_name=body.project_name,
        )
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    return _to_document_out(row)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: UUID) -> None:
    """Remove document metadata and best-effort delete the PDF from Storage.

    Comments cascade via FK. In-flight queue jobs archive themselves when the
    worker finds the row missing.
    """
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await documents_repo.delete_document(conn, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        await storage_service.delete_object(
            key=row["storage_path"],
            bucket=row["storage_bucket"],
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "document_id=%s event=storage_cleanup_failed path=%s",
            document_id,
            row["storage_path"],
            exc_info=True,
        )

    logger.info("document_id=%s event=deleted", document_id)


@router.get("/{document_id}/comments", response_model=list[CommentOut])
async def list_document_comments(document_id: UUID) -> list[CommentOut]:
    pool = get_pool()
    async with pool.acquire() as conn:
        if not await documents_repo.get_document(conn, document_id):
            raise HTTPException(status_code=404, detail="Document not found")
        rows = await comments_repo.list_comments(conn, document_id)
    return [CommentOut.model_validate(r) for r in rows]


@router.post(
    "/{document_id}/comments",
    response_model=CommentOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_document_comment(document_id: UUID, body: CommentIn) -> CommentOut:
    pool = get_pool()
    async with pool.acquire() as conn:
        if not await documents_repo.get_document(conn, document_id):
            raise HTTPException(status_code=404, detail="Document not found")
        row = await comments_repo.add_comment(conn, document_id, body.body.strip())
    return CommentOut.model_validate(row)


@router.get("/{document_id}/file", response_model=FileUrlOut)
async def get_document_file_url(document_id: UUID) -> FileUrlOut:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await documents_repo.get_document(conn, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    expires = 300
    url = await storage_service.generate_presigned_url(
        key=row["storage_path"],
        bucket=row["storage_bucket"],
        expires_in=expires,
    )
    return FileUrlOut(url=url, expires_in_seconds=expires)


@router.post("/{document_id}/retry", response_model=DocumentOut)
async def retry_document(document_id: UUID) -> DocumentOut:
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await documents_repo.prepare_retry(conn, document_id)
            if not row:
                existing = await documents_repo.get_document(conn, document_id)
                if not existing:
                    raise HTTPException(status_code=404, detail="Document not found")
                raise HTTPException(status_code=400, detail="Only error documents can be retried")
            await queue_service.enqueue(conn, document_id)
    return _to_document_out(row)
