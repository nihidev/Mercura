"""pgmq helpers via asyncpg."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import asyncpg

from config import get_settings


async def enqueue(conn: asyncpg.Connection, document_id: UUID) -> int:
    settings = get_settings()
    payload = json.dumps({"document_id": str(document_id)})
    msg_id = await conn.fetchval(
        "SELECT pgmq.send($1::text, $2::jsonb)",
        settings.queue_name,
        payload,
    )
    return int(msg_id)


async def read_one(
    conn: asyncpg.Connection,
    *,
    vt: int | None = None,
) -> dict[str, Any] | None:
    settings = get_settings()
    visibility = vt if vt is not None else settings.worker_visibility_timeout_seconds
    rows = await conn.fetch(
        "SELECT * FROM pgmq.read($1::text, $2::int, 1)",
        settings.queue_name,
        visibility,
    )
    if not rows:
        return None
    row = dict(rows[0])
    message = row.get("message")
    if isinstance(message, str):
        message = json.loads(message)
    row["message"] = message
    return row


async def delete(conn: asyncpg.Connection, msg_id: int) -> bool:
    settings = get_settings()
    return bool(
        await conn.fetchval(
            "SELECT pgmq.delete($1::text, $2::bigint)",
            settings.queue_name,
            msg_id,
        )
    )


async def archive(conn: asyncpg.Connection, msg_id: int) -> bool:
    settings = get_settings()
    return bool(
        await conn.fetchval(
            "SELECT pgmq.archive($1::text, $2::bigint)",
            settings.queue_name,
            msg_id,
        )
    )


async def set_vt(conn: asyncpg.Connection, msg_id: int, vt_offset_seconds: int) -> None:
    settings = get_settings()
    await conn.execute(
        "SELECT pgmq.set_vt($1::text, $2::bigint, $3::int)",
        settings.queue_name,
        msg_id,
        vt_offset_seconds,
    )
