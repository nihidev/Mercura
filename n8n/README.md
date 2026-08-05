# n8n: Google Drive → Spec PDF Ingest

Automates the "upload a PDF" step of this app: drop a construction-spec PDF into a
watched Google Drive folder, and it's POSTed to `POST /api/documents` on your
behalf, then flows through the normal pipeline (Storage → `pending` row → pgmq →
worker → Gemini → `completed`/`error`) exactly as if it had been uploaded through
the React UI.

This reuses the **already-running** n8n instance at `http://localhost:5678`
(container `docker-n8n-1`, defined outside this repo at
`/Users/dev/Developer/landed/infra/docker/docker-compose.n8n.yml`) and its
existing **"Google Drive account"** OAuth2 credential (id `B4vHM5Bzhb78cUKm`).
No new n8n instance, no new Drive app/OAuth setup.

The workflow's node structure mirrors
`/Users/dev/Developer/BrainBridge/n8n-workflows/14-brainbridge-inbox-to-notebooklm.json`
(poll → list via raw Drive API v3 calls → download → POST to a local service →
move the file), rather than n8n's built-in Drive trigger node, to match the
existing house convention in this instance.

## 1. Drive folders (done)

Already created and baked into `drive-to-upload.workflow.json`:

| Folder | ID |
|---|---|
| `Spec PDF Ingest` (watched) | `14q6jz6Jo0MSjFFUcLYVIfMkYkQg_Pz2O` |
| `Processed` | `1ug6p8zYziJf_0s40T9kjiORg03xwuSDQ` |
| `Failed` | `1pYBf7GddTFJl6F3ELJOWTrUhG4pNSOyi` |

## 2. Import the workflow

1. Open `http://localhost:5678`.
   - If it looks unreachable, first confirm with
     `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5678/` — it should
     print `200`. Docker may show the container as "unhealthy"; that's a stale/
     misconfigured healthcheck script, not the actual service being down.
2. **Import from File** → select `n8n/workflows/drive-to-upload.workflow.json`.
3. The `googleDriveOAuth2Api` credential should resolve automatically (same
   instance, same credential id) — no re-authentication should be needed. If it
   does prompt, select the existing **"Google Drive account"** credential rather
   than creating a new one.

## 3. One thing still to confirm: `API_BASE_URL`

`Upload to App` is currently set to `http://host.docker.internal:8000/api/documents`,
assuming FastAPI runs on the host via `uvicorn` (not containerized) — same
pattern the reference workflow uses to reach its own host-run service on port
8811. **If Cursor's build containerizes the API instead**, edit that node's URL
to the compose service name (e.g. `http://api:8000/api/documents`) before
activating.

Also unverified until Cursor's build exists: that `POST /api/documents` actually
accepts a multipart field named `files` and returns `202`. Check `/docs` (FastAPI's
auto-generated OpenAPI page) once the endpoint is up — if the field name or status
code differs, `Upload to App`'s body parameter and `Upload Succeeded?`'s condition
need a matching one-line edit.

## 4. Activate

Toggle the workflow **Active** in the n8n UI (top right). It polls every minute.

## 5. Test

1. Drop `specification_documents/specification_1.pdf` into the watched inbox
   folder. Within ~1 minute, confirm:
   - The file moves into `Processed`.
   - `GET /api/documents` (or the app UI) shows a new row progressing
     `pending` → `processing` → `completed`.
2. Drop a non-PDF file into the same folder — confirm it's left alone (the
   Drive query's `mimeType='application/pdf'` filter excludes it entirely, so
   it's never listed or touched).
3. Temporarily set `Upload to App`'s URL to a wrong port (e.g.
   `http://host.docker.internal:9999`), re-run manually via **Execute workflow**
   with a file present, and confirm it lands in `Failed` with the non-202
   response visible in that execution's log. Revert the value afterward.

## How reprocessing is prevented

Two independent guards, both taken from the reference workflow's pattern:

- **Watermark** — `Get Last Check Time` / `Advance Watermark` track the last
  processed `modifiedTime` in the workflow's static data, so the Drive query
  only ever lists files modified after the last successful run.
- **Move out of the watched folder** — successful and failed uploads alike get
  moved out of the inbox folder, so they can't be listed again even if the
  watermark were somehow reset.

Either alone would be sufficient; both together match the existing convention
in this n8n instance rather than introducing a new pattern.
