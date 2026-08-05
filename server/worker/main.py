"""Independent worker process entrypoint.

Run from server/: python -m worker.main
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# Allow imports when run as python -m worker.main from server/
_SERVER_ROOT = Path(__file__).resolve().parent.parent
if str(_SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVER_ROOT))

from config import get_settings
from db import close_pool, init_pool
from logging_config import configure_logging
from services import queue as queue_service
from worker.processor import process_message

logger = logging.getLogger(__name__)


async def worker_loop(worker_id: int) -> None:
    settings = get_settings()
    pool = await init_pool()
    logger.info("Worker coroutine %s started", worker_id)
    while True:
        try:
            async with pool.acquire() as conn:
                message = await queue_service.read_one(conn)
            if not message:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue
            await process_message(pool, message)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("Worker %s loop error", worker_id)
            await asyncio.sleep(2)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.supabase_db_url:
        raise SystemExit("SUPABASE_DB_URL is required")
    if not settings.google_api_key and not settings.openai_api_key:
        logger.warning("No GOOGLE_API_KEY or OPENAI_API_KEY configured — extractions will fail")
    elif not settings.google_api_key:
        logger.info("GOOGLE_API_KEY empty — using OpenAI as extraction provider")
    elif not settings.openai_api_key:
        logger.info("OPENAI_API_KEY empty — Gemini only (no backup provider)")

    await init_pool()
    tasks = [
        asyncio.create_task(worker_loop(i), name=f"worker-{i}")
        for i in range(settings.worker_concurrency)
    ]
    logger.info("Started %s worker coroutines", settings.worker_concurrency)
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
