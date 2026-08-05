"""Pydantic request/response schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    error = "error"


class ExtractedFields(BaseModel):
    project_id: str | None = None
    project_name: str | None = None


class CommentOut(BaseModel):
    id: UUID
    document_id: UUID
    body: str
    created_at: datetime


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)


class DocumentOut(BaseModel):
    id: UUID
    original_filename: str
    status: DocumentStatus
    project_id: str | None
    project_name: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    processing_started_at: datetime | None = None
    processing_completed_at: datetime | None = None
    progress_pct: int = 0
    progress_stage: str | None = None
    progress_message: str | None = None
    progress_meta: dict[str, Any] | None = None
    extraction_confidence: str | None = None


class PipelineStatsOut(BaseModel):
    total: int
    pending: int
    processing: int
    completed: int
    error: int
    success_rate: float | None = None
    avg_processing_ms: float | None = None
    by_path: dict[str, int]


class DocumentDetailOut(DocumentOut):
    storage_bucket: str
    storage_path: str
    raw_gemini_output: Any | None = None
    comments: list[CommentOut] = Field(default_factory=list)


class DocumentUpdateIn(BaseModel):
    project_id: str | None = None
    project_name: str | None = None


class UploadResponse(BaseModel):
    documents: list[DocumentOut]


class DocumentEvent(BaseModel):
    id: UUID
    status: DocumentStatus | None = None
    op: str | None = None
    progress_pct: int | None = None
    progress_stage: str | None = None
    progress_message: str | None = None


class FileUrlOut(BaseModel):
    url: str
    expires_in_seconds: int
