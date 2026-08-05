"""Live concurrency proof against a running API + worker.

Usage (API on :8000, worker running, Gemini configured):

  cd server && source .venv/bin/activate
  MERCURA_LIVE_CONCURRENCY=1 python -m scripts.concurrency_proof

Uploads N copies of a sample PDF in parallel, waits for terminal status,
and asserts processing windows overlap (not fully serialized).
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PDF = ROOT / "specification_documents" / "specification_2.pdf"
API = os.environ.get("MERCURA_API_URL", "http://127.0.0.1:8000").rstrip("/")
N = int(os.environ.get("MERCURA_CONCURRENCY_N", "3"))
TIMEOUT_S = float(os.environ.get("MERCURA_CONCURRENCY_TIMEOUT", "600"))


async def upload_one(client: httpx.AsyncClient, pdf: Path, idx: int) -> str:
    data = pdf.read_bytes()
    files = [("files", (f"concurrent_{idx}_{pdf.name}", data, "application/pdf"))]
    res = await client.post(f"{API}/api/documents", files=files)
    res.raise_for_status()
    body = res.json()
    doc_id = body["documents"][0]["id"]
    print(f"uploaded[{idx}] {doc_id}")
    return doc_id


async def wait_terminal(client: httpx.AsyncClient, ids: list[str]) -> list[dict]:
    deadline = time.monotonic() + TIMEOUT_S
    pending = set(ids)
    latest: dict[str, dict] = {}
    while pending and time.monotonic() < deadline:
        res = await client.get(f"{API}/api/documents")
        res.raise_for_status()
        by_id = {d["id"]: d for d in res.json()}
        for doc_id in list(pending):
            doc = by_id.get(doc_id)
            if not doc:
                continue
            latest[doc_id] = doc
            if doc["status"] in ("completed", "error"):
                pending.discard(doc_id)
                print(f"terminal[{doc_id}] status={doc['status']}")
        if pending:
            await asyncio.sleep(2)
    if pending:
        raise TimeoutError(f"Still pending after {TIMEOUT_S}s: {pending}")
    return [latest[i] for i in ids]


def assert_overlap(docs: list[dict]) -> None:
    windows: list[tuple[float, float]] = []
    for doc in docs:
        if doc["status"] != "completed":
            raise AssertionError(f"{doc['id']} ended as {doc['status']}: {doc.get('error_message')}")
        start = doc.get("processing_started_at")
        end = doc.get("processing_completed_at")
        if not start or not end:
            raise AssertionError(f"{doc['id']} missing processing timestamps")
        # ISO timestamps → epoch via httpx/json already as strings
        from datetime import datetime

        s = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        e = datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp()
        windows.append((s, e))
        print(f"window[{doc['id']}] {e - s:.1f}s")

    # Overlap proof: earliest end must be after at least one other start
    # (i.e. not strictly sequential).
    windows.sort()
    sequential = True
    for i in range(1, len(windows)):
        prev_end = windows[i - 1][1]
        cur_start = windows[i][0]
        if cur_start < prev_end:
            sequential = False
            break
    if sequential and len(windows) > 1:
        # Fallback: wall span of all jobs << sum of durations
        span = max(e for _, e in windows) - min(s for s, _ in windows)
        total = sum(e - s for s, e in windows)
        if span >= total * 0.85:
            raise AssertionError(
                f"Jobs look serialized: span={span:.1f}s total={total:.1f}s windows={windows}"
            )
        print(f"overlap via span proof: span={span:.1f}s total_work={total:.1f}s")
    else:
        print("overlap via intersecting processing windows")


async def main() -> int:
    if os.environ.get("MERCURA_LIVE_CONCURRENCY") != "1":
        print("Set MERCURA_LIVE_CONCURRENCY=1 to run against a live stack.", file=sys.stderr)
        return 2
    pdf = Path(os.environ.get("MERCURA_PDF", str(DEFAULT_PDF)))
    if not pdf.exists():
        print(f"PDF not found: {pdf}", file=sys.stderr)
        return 1

    async with httpx.AsyncClient(timeout=120.0) as client:
        health = await client.get(f"{API}/health")
        health.raise_for_status()
        wall0 = time.perf_counter()
        ids = await asyncio.gather(*(upload_one(client, pdf, i) for i in range(N)))
        upload_s = time.perf_counter() - wall0
        print(f"all uploads accepted in {upload_s:.2f}s")
        docs = await wait_terminal(client, list(ids))
        wall = time.perf_counter() - wall0
        print(f"all terminal in {wall:.1f}s wall clock")
        assert_overlap(docs)
        stats = await client.get(f"{API}/api/stats")
        if stats.status_code == 200:
            print("stats:", stats.json())
    print("PASS: concurrency proof")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
