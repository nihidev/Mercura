# Mercura – Spec Extraction (Take-Home Submission)

Async web app for uploading construction-specification PDFs, extracting **Project ID** and **Project Name** with Google Gemini (OpenAI backup), reviewing/editing results, and commenting — without blocking the UI while large documents process.

Design locks: [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md) · Architecture write-up: [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md)

**Stack:** React (Vite) + TypeScript + React Query · FastAPI · separate Python worker · Supabase (Postgres + Storage + pgmq) · Gemini (agentic text tools + File API fallback) · SSE status stream

---

## Run end to end (local)

You need **three processes**: API, worker, frontend. Plus a configured Supabase project and API keys.

### 1. Supabase

```bash
supabase login
supabase link --project-ref <YOUR_PROJECT_REF>
supabase db push
```

Or paste the SQL from `supabase/migrations/` into the SQL editor.

Enable the **pgmq / Queues** integration if the extension is not already available. Create a Storage bucket named `spec-pdfs` (or match `SUPABASE_STORAGE_BUCKET`).

### 2. Environment

```bash
cp server/.env.example server/.env
cp app/.env.example app/.env
```

Fill `server/.env` with:

| Variable | Purpose |
|---|---|
| `GOOGLE_API_KEY` | Gemini (required for extraction) |
| `OPENAI_API_KEY` | Optional backup if Gemini fails |
| `SUPABASE_DB_URL` | Postgres connection string |
| `SUPABASE_URL` | Project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Storage + server DB access (never expose to the browser) |
| `CORS_ORIGINS` | Must include your Vite origin(s), e.g. `http://127.0.0.1:5173,http://localhost:5173` |

`app/.env` defaults to `VITE_API_BASE_URL=http://127.0.0.1:8000`.

**Security:** do not commit `.env`. Rotate any Gemini key that was ever hardcoded in source history.

### 3. Backend — API + worker (two terminals)

```bash
cd server
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Terminal A — API
uvicorn main:app --reload --host 127.0.0.1 --port 8000

# Terminal B — worker (required; extraction never runs inside the API)
python -m worker.main
```

Check: `curl -s http://127.0.0.1:8000/health` → `{"status":"ok","database":"ok"}` (returns **503** if Postgres is unreachable).

OpenAPI: http://127.0.0.1:8000/docs

### 4. Frontend

```bash
cd app
npm i
npm run dev
```

Open http://127.0.0.1:5173

### 5. Smoke test

1. Upload `specification_documents/specification_1.pdf` (and optionally `specification_2.pdf`).
2. UI should accept immediately; rows move `pending` → `processing` → `completed` (or `error`) via SSE.
3. Open a completed row: edit Project ID / Name, add a comment, open the file link.
4. Optional: `GET http://127.0.0.1:8000/api/stats` for pipeline snapshot counts.

Without the **worker**, uploads stay `pending` forever.

### Tests

```bash
cd server && source .venv/bin/activate && pytest
cd app && npm test -- --run
```

Optional live concurrency proof (needs a running stack + keys):

```bash
cd server && source .venv/bin/activate
MERCURA_LIVE_CONCURRENCY=1 python -m scripts.concurrency_proof
```

---

## Optional: n8n Google Drive → ingest

Automates the upload step: drop a PDF into a watched Drive folder → n8n `POST`s it to `/api/documents` → same pipeline as the UI.

Details and folder IDs: [`n8n/README.md`](n8n/README.md) · workflow export: [`n8n/workflows/drive-to-upload.workflow.json`](n8n/workflows/drive-to-upload.workflow.json)

### Prerequisites

1. App API + **worker** running on the host (`127.0.0.1:8000`) as above.
2. An n8n instance (e.g. Docker on port **5678**) with a **Google Drive OAuth2** credential connected.
3. Three Drive folders (inbox / Processed / Failed). Default IDs are baked into the workflow JSON; create your own and update the List / Move node URLs if needed.

### Setup

1. Open n8n (typically http://localhost:5678). Confirm it responds:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5678/
   # expect 200
   ```
2. **Import from File** → `n8n/workflows/drive-to-upload.workflow.json`  
   Workflow name: **Take-Home: Spec PDF Drive Ingest**
3. Bind the Google Drive credential on the Drive HTTP nodes (or select your existing OAuth credential when prompted).
4. Confirm **Upload to App** URL:
   - API on host, n8n in Docker: `http://host.docker.internal:8000/api/documents`
   - Both on host: `http://127.0.0.1:8000/api/documents`
5. Toggle the workflow **Active** (top right). It polls Drive every **1 minute**. Inactive = only manual **Test workflow** / **Execute**.

### Test

1. **Upload** (don’t only move) a PDF into the watched inbox so `modifiedTime` is fresh — the workflow’s watermark skips older `modifiedTime`s.
2. Within ~1 minute: file moves to **Processed**; the app shows a new document progressing to `completed`.
3. Non-PDFs are ignored (`mimeType='application/pdf'` filter).
4. If the API is down, the file should land in **Failed**.

---

## Original challenge brief

<details>
<summary>Mission, requirements, and evaluation criteria (from the take-home prompt)</summary>

Build a simple web application that uploads construction-spec PDFs and extracts project-related information with Google Gemini — emphasizing async workflows, scale, and maintainable architecture.

**Goals:** multi-PDF upload · extract Project ID / Name · edit + comments · responsive UI during processing · concurrent jobs · large documents (100s–1000s of pages).

**Must-haves:** clean code · clear type-safe UI · scalable processing.

**Nice-to-haves:** tests · observability · persistence · retry/error handling · PDF preview/download.

Example PDFs live in `specification_documents/`.

</details>
