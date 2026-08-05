"""Comments repository."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg


async def list_comments(
    conn: asyncpg.Connection,
    document_id: UUID,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT id, document_id, body, created_at
        FROM comments
        WHERE document_id = $1
        ORDER BY created_at ASC
        LIMIT $2
        """,
        document_id,
        limit,
    )
    return [dict(r) for r in rows]


async def add_comment(
    conn: asyncpg.Connection,
    document_id: UUID,
    body: str,
) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        INSERT INTO comments (document_id, body)
        VALUES ($1, $2)
        RETURNING id, document_id, body, created_at
        """,
        document_id,
        body,
    )
    assert row is not None
    return dict(row)
