# n8n: Google Drive → Spec PDF Ingest

Automates the "upload a PDF" step of this app: drop a construction-spec PDF into a
watched Google Drive folder, and it's POSTed to `POST /api/documents` on your
behalf, then flows through the normal pipeline (Storage → `pending` row → pgmq →
worker → Gemini → `completed`/`error`) exactly as if it had been uploaded through
the React UI.

High-level setup also lives in the root [`README.md`](../README.md#optional-n8n-google-drive--ingest).

## Prerequisites

- FastAPI + worker running on the host (`uvicorn` on port 8000).
- An n8n instance reachable at `http://localhost:5678` (or your own URL).
- A **Google Drive OAuth2** credential configured in that n8n instance.
- Three Drive folders: inbox (watched), **Processed**, **Failed**.

The workflow export assumes these folder IDs (replace in the JSON / nodes if yours differ):

| Folder | Role | ID |
|---|---|---|
| `Spec PDF Ingest` | watched inbox | `14q6jz6Jo0MSjFFUcLYVIfMkYkQg_Pz2O` |
| `Processed` | success destination | `1ug6p8zYziJf_0s40T9kjiORg03xwuSDQ` |
| `Failed` | upload failure destination | `1pYBf7GddTFJl6F3ELJOWTrUhG4pNSOyi` |

## Import

1. Open n8n. If it looks unreachable, confirm with:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5678/
   ```
   Expect `200`. A Docker healthcheck may show "unhealthy" even when the UI works.
2. **Import from File** → `n8n/workflows/drive-to-upload.workflow.json`
   (workflow name: **Take-Home: Spec PDF Drive Ingest**).
3. Attach your Google Drive OAuth2 credential on the Drive HTTP Request nodes.

## Upload URL

`Upload to App` posts multipart field `files` and expects **HTTP 202**.

| n8n runs in | API runs on host | URL |
|---|---|---|
| Docker | host `uvicorn` | `http://host.docker.internal:8000/api/documents` |
| host / same network | host | `http://127.0.0.1:8000/api/documents` |
| Docker Compose with API service | compose network | e.g. `http://api:8000/api/documents` |

## Activate & test

1. Toggle **Active** (polls every minute). Inactive = manual **Execute workflow** only.
2. **Upload** a PDF into the inbox (a fresh upload bumps `modifiedTime`; a plain move may not, and the watermark can skip it).
3. Within ~1 minute: file → **Processed**; app / `GET /api/documents` shows `pending` → `processing` → `completed`.
4. Non-PDF → left alone (`mimeType='application/pdf'`).
5. Wrong API URL → file → **Failed** (execution log shows non-202).

## How reprocessing is prevented

- **Watermark** — static data `lastCheckedISO` so Drive only lists files with `modifiedTime` after the last run.
- **Move out of inbox** — success and failure both remove the file from the watched folder.
