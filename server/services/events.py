"""SSE broadcaster backed by Postgres LISTEN/NOTIFY."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import asyncpg

from config import get_settings

logger = logging.getLogger(__name__)

CHANNEL = "document_changes"

# Sentinel enqueued when a subscriber is dropped for backpressure — closes the SSE stream
# so the browser EventSource reconnects (keepalives alone would leave it silently stale).
_RECONNECT: None = None


class EventBroadcaster:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str | None]] = set()
        self._listen_conn: asyncpg.Connection | None = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lock:
            if self._task and not self._task.done():
                return
            self._task = asyncio.create_task(self._listen_loop(), name="document-events-listen")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._listen_conn is not None:
            try:
                await self._listen_conn.close()
            except Exception:  # noqa: BLE001
                pass
            self._listen_conn = None

    def subscribe(self) -> asyncio.Queue[str | None]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        self._subscribers.discard(queue)

    async def _listen_loop(self) -> None:
        settings = get_settings()
        while True:
            try:
                conn = await asyncpg.connect(dsn=settings.supabase_db_url)
                self._listen_conn = conn

                def _callback(
                    _connection: asyncpg.Connection,
                    _pid: int,
                    _channel: str,
                    payload: str,
                ) -> None:
                    self._fanout(payload)

                await conn.add_listener(CHANNEL, _callback)
                logger.info("Listening on NOTIFY channel %s", CHANNEL)
                while True:
                    await asyncio.sleep(3600)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("LISTEN loop error; reconnecting in 2s")
                if self._listen_conn is not None:
                    try:
                        await self._listen_conn.close()
                    except Exception:  # noqa: BLE001
                        pass
                    self._listen_conn = None
                await asyncio.sleep(2)

    def _fanout(self, payload: str) -> None:
        dead: list[asyncio.Queue[str | None]] = []
        for queue in self._subscribers:
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Drop oldest to free a slot, then signal reconnect so the client
                # closes and EventSource retries with a fresh invalidation.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(_RECONNECT)
                except asyncio.QueueFull:
                    pass
                dead.append(queue)
                logger.warning("SSE subscriber dropped due to backpressure; signaling reconnect")
        for queue in dead:
            self._subscribers.discard(queue)


broadcaster = EventBroadcaster()


async def event_stream() -> AsyncIterator[str]:
    queue = broadcaster.subscribe()
    try:
        # Initial comment keeps some proxies happy
        yield ": connected\n\n"
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=25)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            if payload is _RECONNECT:
                # Close stream so EventSource reconnects instead of going permanently stale.
                break
            try:
                data: dict[str, Any] = json.loads(payload)
            except json.JSONDecodeError:
                data = {"raw": payload}
            yield f"data: {json.dumps(data)}\n\n"
    finally:
        broadcaster.unsubscribe(queue)
