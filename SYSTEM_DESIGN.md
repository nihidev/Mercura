# System Design — Mercura Spec Extraction

## 1. Purpose

Users upload one or more construction-specification PDFs (potentially 100s–1000s of pages). The system extracts `Project ID` and `Project Name` using an LLM, lets users review/correct the result and attach comments, and keeps the UI responsive and informative — showing live progress — the entire time. The design optimizes for one thing above all: **the upload request and the browser never wait on AI work.**

## 2. Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite\nTanStack Query"]

    subgraph API["FastAPI (uvicorn)"]
        Upload["POST /api/documents"]
        Reads["GET list / detail / stats"]
        Writes["PATCH · comments · retry"]
        SSE["GET /api/events/stream"]
    end

    subgraph DB["Supabase Postgres"]
        Documents[("documents")]
        Comments[("comments")]
        Queue[("pgmq: document_processing")]
    end

    Storage[("Supabase Storage\nspec-pdfs bucket")]

    subgraph Worker["Worker process (N coroutines)"]
        Loop["poll pgmq.read"]
        Heartbeat["VT heartbeat\n(own connection)"]
        Extract["extraction facade"]
    end

    Gemini["Gemini\nagentic text tools\n+ File API fallback"]
    OpenAI["OpenAI\n(backup provider)"]

    UI -->|upload / edit / comment / retry| API
    UI <-->|live status| SSE
    Upload -->|INSERT pending + enqueue| Documents
    Upload --> Queue
    Upload -->|store PDF| Storage
    Documents -.->|pg_notify| SSE

    Loop -->|dequeue| Queue
    Loop -.-> Heartbeat
    Loop -->|download PDF| Storage
    Loop --> Extract
    Extract -->|primary| Gemini
    Extract -->|on failure| OpenAI
    Loop -->|persist result| Documents
    Loop -->|delete/archive msg| Queue
```

**The one rule everything else follows**: FastAPI never calls Gemini or OpenAI. It writes a `pending` row and a queue message, then returns `202` — full stop. All AI work, all multi-minute waiting, happens in a separate OS process (the worker) that the API doesn't know about and isn't blocked by.

## 3. Request Lifecycle

```mermaid
sequenceDiagram
    participant U as Browser
    participant API as FastAPI
    participant S as Storage
    participant DB as Postgres
    participant Q as pgmq
    participant W as Worker
    participant G as Gemini
    participant O as OpenAI

    U->>API: POST /api/documents (PDF)
    API->>S: upload PDF
    API->>DB: INSERT documents (pending)
    API->>Q: pgmq.send(document_id)
    API-->>U: 202 Accepted — immediately

    par live status push
        DB-->>API: pg_notify(document_changes)
        API-->>U: SSE: {id, status, progress_pct, stage}
    and worker picks it up
        W->>Q: pgmq.read()
        W->>DB: mark_processing (+ start VT heartbeat)
        W->>S: download PDF
        W->>W: extract local page text (pypdf)
        alt text-bearing PDF
            W->>G: agentic tools (search_text / read_page / submit_extraction)
        else scanned / low-text PDF
            W->>G: File API upload + structured output
        end
        opt Gemini fails or unconfigured
            W->>O: fallback extraction
        end
        W->>DB: mark_completed (fields + raw output) or mark_error
        W->>Q: delete / archive message
    end

    U->>API: PATCH /api/documents/:id (correct a field)
    U->>API: POST .../comments (add a comment)
```

Two details worth calling out because they're easy to get wrong:

- **The VT (visibility timeout) heartbeat runs on its own pooled connection**, acquired fresh on every tick — not the connection the main processing flow uses. Sharing one `asyncpg.Connection` across two concurrently-running coroutines (heartbeat + main flow) causes `InterfaceError: another operation is in progress` intermittently, and it's exactly the kind of bug that only shows up under real multi-minute load, not in a quick test. Keeping them on separate connections avoids it entirely.
- **The PATCH endpoint does a full-replace, not a `COALESCE`-guarded partial update.** A `null` in the request body means "clear this field." That's different from `mark_completed`'s intentional `COALESCE(project_id, $extracted)`, which means "only fill this in if the user hasn't already set it" — same table, two different null semantics for two different callers, and conflating them was a real bug caught and fixed during review.

## 4. Data Model

```mermaid
erDiagram
    DOCUMENTS ||--o{ COMMENTS : has
    DOCUMENTS {
        uuid id PK
        text original_filename
        text status "pending|processing|completed|error"
        text project_id
        text project_name
        text error_message
        jsonb raw_gemini_output "extraction trace + provider"
        text gemini_file_uri
        smallint progress_pct
        text progress_stage
        text progress_message
        jsonb progress_meta
        timestamptz created_at
        timestamptz updated_at
        timestamptz processing_started_at
        timestamptz processing_completed_at
    }
    COMMENTS {
        uuid id PK
        uuid document_id FK
        text body
        timestamptz created_at
    }
```

`extraction_confidence` (surfaced in the API and UI) is deliberately **not** a stored column — it's derived at query time from `raw_gemini_output->'final'->>'confidence'`. One less migration, one less place for it to drift out of sync with the data it's describing.

A Postgres trigger (`notify_document_change`) fires `pg_notify('document_changes', …)` on every insert/update/delete, carrying `{id, op, status, progress_pct, progress_stage, progress_message}`. That NOTIFY channel is the *only* thing the SSE endpoint listens to — the API never polls the database for status.

## 5. Key Design Decisions

| Decision | Why |
|---|---|
| **Supabase (Postgres + Storage + pgmq) instead of separate Postgres/S3/Redis** | One integrated platform instead of three services to stand up and keep in sync, with no loss of durability guarantees — pgmq gives the same visibility-timeout/redelivery semantics as Redis-backed queues, natively inside the same database already being used for everything else. |
| **Agentic extraction (local text tools) before falling back to the Gemini File API** | Most spec PDFs have their metadata on the cover page. Extracting page text locally (`pypdf`) and giving the model `search_text`/`read_page`/`submit_extraction` tools means the common case never uploads a multi-hundred-page file to Gemini at all — cheaper and faster. Scanned/image-only PDFs (no usable text layer) fall back cleanly to the original full-document File API call, so nothing regresses for that document class. |
| **Gemini → OpenAI provider fallback** | The extraction call is the single most likely thing to fail transiently (rate limits, provider outage). A second provider behind the same `ExtractedFields` contract turns a hard failure into a fallback attempt, at the cost of one extra API integration. |
| **SSE (not WebSockets, not polling-as-primary)** | One-directional server→client push is all that's needed here; SSE gets that with a plain HTTP response and automatic browser reconnect, no extra protocol. Falls back to short-interval polling client-side only if the SSE connection can't be re-established. |
| **Independent worker process, not FastAPI `BackgroundTasks`** | `BackgroundTasks` runs inside the API process and dies with it — not durable, not horizontally scalable independent of the API. A separate `python -m worker.main` process, with its own bounded coroutine pool (`WORKER_CONCURRENCY`), can be scaled or restarted without touching the API. |
| **No auth (explicit non-goal)** | Single global tenant by design for this scope. Defended in depth anyway: RLS enabled with deny-all policies on both tables, and the API/worker use server-only credentials the browser never sees. |

## 6. Scalability & Performance

- **Concurrent documents**: bounded by `WORKER_CONCURRENCY` (default 3) independent coroutines, each pulling one job at a time from pgmq. Uploads beyond that capacity simply queue as `pending` — nothing blocks, nothing is dropped. Proven, not just asserted: `server/tests/test_concurrency_e2e.py` and `server/scripts/concurrency_proof.py` (the latter runs against a live stack and asserts processing windows actually overlap in wall-clock time).
- **Large documents**: proven against a synthetic 1000-page PDF (`server/tests/test_large_document.py`) — local search across 1000 pages completes in well under a second, and the agentic path never touches the File API for a text-bearing document at that scale.
- **Horizontal scaling**: the worker is stateless between jobs and reads from a shared durable queue, so running more worker processes (more machines, not just more coroutines) requires no code change — pgmq is the coordination point.
- **Backpressure**: a burst of uploads just grows the pgmq backlog; `WORKER_CONCURRENCY` is the only throttle on how fast Gemini/OpenAI actually get called, which also protects against tripping provider rate limits.

## 7. Reliability & Failure Handling

- **Retries**: a failed extraction is requeued (short backoff) up to `WORKER_MAX_ATTEMPTS`, then marked a permanent `error` and archived off the queue — no infinite retry loops on a poison message.
- **Crash safety**: if a worker process dies mid-job, pgmq's visibility timeout expires and another worker (or the same one, restarted) picks the message back up. The VT heartbeat extends that timeout every `WORKER_HEARTBEAT_INTERVAL_SECONDS` while a job is genuinely still running, so a legitimately slow multi-minute extraction isn't mistaken for a dead worker.
- **Malformed model output**: the raw (even non-JSON) response is persisted alongside the error, not discarded — so a bad extraction is debuggable from the data itself, not just from logs.
- **SSE backpressure**: if a client falls behind and its event queue fills, it's dropped with an explicit reconnect signal rather than left silently stale — the alternative (drop and say nothing) leaves a browser tab that looks connected but never updates again.

## 8. Observability

Every log line in a document's journey — upload, enqueue, dequeue, each progress tick, completion or failure — carries `document_id` (and `msg_id` where relevant), so one document's path through the system is fully greppable. `GET /api/stats` aggregates outcome counts, success rate, average processing time, and which extraction path handled each completed document (agentic / File API fallback / OpenAI), which is the kind of thing you'd otherwise only get from a real metrics system. `GET /health` pings Postgres (`SELECT 1`) and returns `503` if the pool cannot answer — process-up is not enough.

**Known limitations (named, not unfinished work):**
- **Logs are keyed logfmt-in-message, not JSON.** Lines are consistently greppable (`document_id=… event=…`) via a plain formatter, but a log aggregator would need a regex rather than zero-config JSON ingestion. Converting properly means disciplined `extra=` at every call site, not just a formatter swap.
- **No worker liveness probe.** The worker is a separate process with no HTTP endpoint; aliveness is inferred from stdout or from whether pending documents progress (pgmq VT / status transitions).
- **`/api/stats` is a point-in-time snapshot**, not a time-series — no queue-depth-over-time, per-stage histograms, or error-rate trending.
## 9. Security

No authentication is in scope (documented non-goal), so the defenses are structural: RLS enabled with deny-all policies on every table (only server-held credentials, which bypass RLS, ever touch them), the browser never receives a Supabase key of any kind, CORS is locked to explicit configured origins (a wildcard `*` fails API startup outright), and uploaded files are validated by magic bytes (`%PDF-`), not just filename or declared content-type.

## 10. Testing Strategy

- **Backend** (35 tests): route-level tests with Storage/Gemini/DB mocked, the worker's success/failure/max-attempts/malformed-output paths, the agentic tool loop (including hitting its iteration cap without ever calling `submit_extraction`), SSE backpressure and reconnect behavior, and the concurrency/large-document proofs above.
- **Frontend** (23 tests, Vitest + React Testing Library): upload validation, confidence-flagging logic, progress-stage display logic, status badge rendering.
- **CI**: GitHub Actions runs both suites (and the frontend build) on every push touching `server/` or `app/`.

## 11. Known Limitations (accepted, not oversights)

- No document delete / storage cleanup, no job cancellation, no optimistic locking on concurrent edits (last-write-wins) — all explicitly deferred in `PROJECT_CONTEXT.md`.
- The agentic fast path only helps text-bearing PDFs; the two sample PDFs provided in this challenge are scanned/image-heavy and exercise the File API fallback path instead — both paths are real and tested, but the "smart" path isn't demoable against the provided fixtures.
- Single global tenant — no per-user data isolation, by design.
- Observability gaps called out in §8 (logfmt not JSON; no worker liveness probe; stats are snapshots) — accepted for this scope rather than half-implemented.