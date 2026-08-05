"""Pipeline stats HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter

from db import get_pool
from repositories import documents as documents_repo
from schemas import PipelineStatsOut

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("", response_model=PipelineStatsOut)
async def get_pipeline_stats() -> PipelineStatsOut:
    pool = get_pool()
    async with pool.acquire() as conn:
        data = await documents_repo.pipeline_stats(conn)
    return PipelineStatsOut.model_validate(data)
