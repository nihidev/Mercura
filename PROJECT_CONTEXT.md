# PROJECT_CONTEXT.md

# Product Vision

Build a production-minded web application that lets users upload one or more construction specification PDFs, extract Project ID and Project Name asynchronously with Google Gemini, review and correct results, and monitor processing progress live — demonstrating durable async architecture more than AI sophistication.

---

# Problem Statement

Construction specification PDFs can be hundreds or thousands of pages; Gemini extraction may take minutes. The system must never block the upload request or freeze the UI, must process multiple documents concurrently, persist files and metadata, surface processing state clearly, and allow users to correct AI output.

---

# Goals

- Upload one or more PDFs.
- Extract Project ID and Project Name via Gemini.
- Display, edit extracted metadata; attach comments.
- Process asynchronously and concurrently.
- Persist all application data.
- Keep API, worker, storage, and queue independently scalable.

---

# Non-Goals

- Authentication / authorization.
- OCR for scanned documents.
- Advanced search; extra construction metadata extraction.
- Collaboration features; custom WebSockets.
- Kubernetes / multi-cloud deployment.
- User-facing AI-provider selection/config (Gemini primary → OpenAI fallback is a fixed internal order, not user-selectable).
- Supabase client in the browser; Supabase Realtime (SSE used instead).

---

# Target Users

People working with construction specification documents who need reliable project metadata extraction with human oversight of AI results.

---

# Product Philosophy

This is an asynchronous systems design exercise. Extraction is intentionally bounded and observable: for text PDFs, Gemini uses a small tool-using agent over locally extracted page text (search/read) so cover-page metadata does not require full-document File API upload; scanned/image-only PDFs fall back to the existing full-PDF File API call. Prioritize responsiveness, durability, separation of responsibilities, and clear processing visibility. AI is one pipeline stage, not the center of the architecture.

---

# Engineering Principles

- Upload requests return immediately.
- AI never runs inside the FastAPI request lifecycle.
- Independent worker processes execute extraction.
- PostgreSQL is the source of truth; object storage holds PDFs.
- Durable queue (pgmq); jobs survive API restarts.
- Workers are horizontally scalable without API changes.
- Users are the final authority on extracted values.

---

# Core User Flow

1. User uploads one or more PDFs.
2. API stores PDF in Supabase Storage.
3. API creates a `documents` row (`pending`) and enqueues pgmq job.
4. API returns `202` immediately.
5. UI shows documents; SSE pushes status changes.
6. Worker consumes job, downloads PDF, extracts via Gemini (agentic text tools, or File API fallback for scans) then OpenAI if Gemini fails.
7. Worker persists structured fields + raw output; sets `completed` or `error`.
8. User edits fields and adds comments via API.

---

# Final Architecture

```
React (Vite + TS + React Query)
        │  upload / PATCH / DELETE / comments / retry
        │  SSE /api/events/stream
        ▼
   FastAPI API  ──LISTEN──► pg_notify(document_changes)
        │
   ┌────┴────┐
   ▼         ▼
 Storage   PostgreSQL (+ pgmq)
 (spec-pdfs)    │
                ▼
         Worker process(es)
                │
                ▼
   Gemini (agentic + File API fallback) → OpenAI (backup)
```

Critical rule: Gemini processing never executes inside the upload request.

---

# Component Responsibilities

## React

Upload UI; status display; edit metadata; comments; subscribe to SSE and invalidate React Query caches. Never talks to Supabase directly.

## FastAPI

Accept uploads; write Storage + DB + enqueue; serve list/detail/PATCH/DELETE/comments/retry/presigned file URL; fan out SSE from `LISTEN document_changes`. Never calls Gemini.

## Worker

Consume pgmq; VT heartbeat; download PDF; invoke Gemini service; persist results; delete/archive messages. Independently deployable (`python -m worker.main`).

## Supabase Storage

Private bucket `spec-pdfs` for original PDFs. DB stores paths only.

## PostgreSQL

Documents, comments, processing state, raw Gemini output. Triggers notify on document changes.

## pgmq

Queue `document_processing` for durable async jobs.

## Gemini service (`services/gemini.py`)

Only module that talks to `google-genai`. Fast path: local `pypdf` text + tool-using agent (`search_text` / `read_page` / `submit_extraction`). Fallback: File API upload + structured `generate_content` when extracted text is below threshold. Persists path/trace in `raw_gemini_output`.

---

# System Boundaries

**Inside:** uploads, storage, queue, extraction, persistence, editing, comments, SSE status.

**Outside:** Gemini implementation details, cloud infra ops, authentication.

---

# Technology Decisions

| Area | Choice |
|------|--------|
| Frontend | React, TypeScript, Vite, TanStack Query |
| API | FastAPI |
| DB access | asyncpg → Supabase Postgres |
| Object storage | Supabase Storage via boto3 (S3-compatible), bucket `spec-pdfs` |
| Queue | pgmq `document_processing` |
| Status push | SSE (`GET /api/events/stream`) via `pg_notify` |
| AI | Google Gemini agentic text tools (primary for text PDFs) + File API fallback for low-text/scanned PDFs; OpenAI Responses API (backup) |
| Worker | Separate Python process |
| Hosted project | `beysojsvwfqozxmrvaid` |

---

# Data Flow

Upload → FastAPI → Storage → document row `pending` → pgmq enqueue → 202 → Worker read → download → Gemini (agentic/File API) → OpenAI if Gemini fails → persist fields + `raw_gemini_output` → `completed`/`error` → NOTIFY → SSE → React Query invalidate → user PATCH/comments.

---

# External Dependencies

| Dependency | Capability | Status |
|------------|------------|--------|
| Google Gemini | Extract Project ID/Name from PDFs (agentic tools, primary) | VERIFIED |
| OpenAI | Backup extraction when Gemini fails/unconfigured | VERIFIED |
| Supabase Postgres | Persist documents/comments | ASSUMED |
| Supabase Storage | Store PDFs | ASSUMED |
| pgmq | Durable queue | ASSUMED |

---

# Constraints

- Upload endpoint stays fast; AI is async.
- Multiple PDFs process concurrently.
- PDFs not stored in PostgreSQL.
- Processing state always visible (SSE).
- Extracted metadata remains editable; persistence required.
- Max upload size enforced in API (`MAX_UPLOAD_SIZE_BYTES`).
- Browser uses FastAPI only (no Supabase keys in frontend).
- CORS must list explicit frontend origin(s); never `allow_origins=["*"]` beyond empty-dev mistakes.
- PDF acceptance requires magic-byte validation (`%PDF-`), not extension/MIME alone.
- Gemini File API accepts files up to ~2GB, but model context (~1M tokens) can still be exceeded by enormous PDFs — that surfaces as a visible `error`, not silent truncation. First-pages/chunking remains deferred.
- Burst uploads: pgmq absorbs backlog; `WORKER_CONCURRENCY` bounds parallel Gemini work. Extra jobs stay `pending` until a worker slot frees.
- Observability: every log line for a document journey includes `document_id` (and queue `msg_id` when present); workers log `job_duration_ms` on terminal outcomes.

---

# Architecture Decisions

- **Storage separated from metadata** — large binaries out of Postgres.
- **Durable pgmq** — not FastAPI BackgroundTasks.
- **Independent workers** — AI load isolated from API.
- **Gemini abstraction** — provider swap without rewriting business logic.
- **Persist raw Gemini output** — debug/eval without re-running AI.
- **Idempotent extraction** — one document row; retries update same row.
- **SSE over Realtime/polling** — event-driven UI without exposing DB to the browser.
- **Gemini File API** — fallback for scanned/low-text PDFs; agentic local-text tools are the primary path for text-extractable specs.
- **Agentic extraction** — bounded tool loop (max tool calls) with trace persisted in `raw_gemini_output`; avoids full-document Gemini upload for the common case.
- **VT heartbeat** — multi-minute jobs not falsely redelivered.

---

# Tradeoffs Accepted

- Supabase as integrated platform vs self-managed Postgres/S3/Redis.
- Entire PDF sent to Gemini File API only on low-text/scanned fallback; text PDFs use agentic page tools first.
- No auth → single global tenant; defense via deny-all RLS + server-only DB/S3 credentials.
- Last-write-wins on concurrent PATCH (no optimistic locking).
- CORS locked to configured frontend origins (local Vite defaults in `.env.example`).

---

# Alternatives Rejected

- **Synchronous Gemini in upload** — would block for minutes.
- **FastAPI BackgroundTasks as queue** — not durable / not independently scalable.
- **Local filesystem as primary store** — weaker production story.
- **SQLite** — rejected for Postgres.
- **Polling** — rejected for SSE.
- **Supabase Realtime in browser** — would require anon key + public SELECT RLS.
- **WebSockets** — unnecessary with SSE.
- **`Part.from_bytes` only** — too small for large scans.

---

# Things the implementation agent MUST NOT change

- Upload returns immediately; FastAPI never runs Gemini.
- Workers execute extraction; PDFs in object storage; Postgres is system of record.
- Queue is durable (pgmq); concurrent multi-document processing.
- Editable metadata; comments; AI extraction only via service abstraction (`services/extraction.py`).
- Raw Gemini responses persisted; extraction idempotent per document.
- UI receives live status via SSE (not Supabase Realtime, not polling-as-primary).

---

# Milestone Build Order

1. PROJECT_CONTEXT + Supabase schema/queue/storage.
2. Config, DB, storage, queue services; remove hardcoded API key.
3. Upload + list/detail APIs.
4. Worker + Gemini File API.
5. SSE events.
6. React Query UI + SSE invalidation.
7. Comments, edit, retry, presigned file URL.
8. Unit tests (Gemini/storage mocked) + concurrency test + sample PDF verification; CI runs pytest.
9. Frontend Vitest (progress/upload validation) + synthetic 1000-page agentic proof + VT heartbeat test.

---

# Definition of Success

Users can upload multiple PDFs, get an immediate response, see live status, process concurrently, view/edit Project ID and Name, add comments, delete documents (DB + Storage cleanup), retry errors, open a file link, and recover from worker retries without duplicate extraction rows. API stays responsive during long Gemini runs. Low agent confidence surfaces as an explicit review warning. Pipeline stats (`GET /api/stats`) expose success rate, avg duration, and extraction-path mix. Concurrent processing is proven by `tests/test_concurrency_e2e.py` and optional `python -m scripts.concurrency_proof`.

---

# Explicit Assumptions

- Gemini accepts PDFs via File API and returns structured Project ID/Name.
- Hosted Supabase project `beysojsvwfqozxmrvaid` provides Postgres, Storage, and pgmq.
- API and worker use direct DB URL + S3 credentials (service role path); frontend never does.
- **No auth means a single global tenant:** every document is visible/editable to anyone who can reach the API/UI. Isolation is intentionally out of scope.
- The Gemini API key that shipped hardcoded in the original scaffold was exposed in conversation/repo history and **must be rotated** in Google AI Studio — placing it in `.env` alone is not sufficient.

---

# Known Gaps (resolved for this build — recorded as locks)

| Topic | Lock |
|-------|------|
| Status vocabulary | `pending` \| `processing` \| `completed` \| `error` |
| Comments | Separate `comments` table (body + created_at) |
| Duplicates | Allowed — new document each upload |
| Invalid/oversize PDF | Reject before Storage (`400`/`413`); magic bytes `%PDF-` required |
| CORS | Explicit `CORS_ORIGINS` only; no `*` fallback |
| Correlation | `document_id` threads upload → queue → worker logs |
| Backpressure | Queue absorbs burst; `WORKER_CONCURRENCY` caps parallelism |
| Gemini failure | Retry until `WORKER_MAX_ATTEMPTS`, then permanent `error` + archive |
| Malformed Gemini JSON | Persist raw; partial usable → `completed` with nulls; else `error` |
| Concurrent edits | Last-write-wins; worker fills project fields only if still null |
| File preview | Presigned URL via `GET /api/documents/{id}/file` |
| Document delete | `DELETE /api/documents/{id}` removes row (+ comment cascade) and best-effort Storage object |
| Manual recovery | `POST /api/documents/{id}/retry` |
| Bucket / queue names | `spec-pdfs` / `document_processing` |

## Remaining open (acceptable deferrals)

- Dead-letter queue UI beyond `error` + archive.
- Job cancellation.
- Optimistic locking / ETags.
- First-pages-only optimization superseded by agentic text tools (File API fallback remains for scans).
- Confidence scores as a first-class DB/UI field (confidence may appear only inside agent `raw_gemini_output.final`).
- Live Gemini run against a real 1000-page scan (cost/time); scale is covered by synthetic 1000-page text PDF + VT heartbeat unit tests instead.
