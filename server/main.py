"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import get_settings
from db import close_pool, get_pool, init_pool
from logging_config import configure_logging
from routers import documents as documents_router
from routers import events as events_router
from routers import stats as stats_router
from services.events import broadcaster


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    await init_pool()
    await broadcaster.start()
    yield
    await broadcaster.stop()
    await close_pool()


app = FastAPI(title="Mercura Spec Extraction API", lifespan=lifespan)

settings = get_settings()
_cors_origins = settings.cors_origin_list
if not _cors_origins:
    raise RuntimeError(
        "CORS_ORIGINS must list at least one frontend origin "
        "(e.g. http://127.0.0.1:5173). Wildcard '*' is not allowed."
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents_router.router)
app.include_router(events_router.router)
app.include_router(stats_router.router)


@app.get("/health")
async def health_check():
    """Liveness + Postgres reachability. Returns 503 if the DB pool cannot answer."""
    try:
        pool = get_pool()
        async with pool.acquire() as conn:
            await conn.execute("SELECT 1")
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unhealthy", "database": "unreachable"},
        )
    return {"status": "ok", "database": "ok"}
