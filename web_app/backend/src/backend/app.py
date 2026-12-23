"""FastAPI application factory for the ViSearch backend service layer."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .adapters.engine_loader import get_engine_runtime
from .config import get_settings
from .db import init_db
from .routers import admin, documents, eval as eval_router, search


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    settings.index_dir.mkdir(parents=True, exist_ok=True)
    init_db(settings.db_path, seed_eval=True)
    get_engine_runtime(settings)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="ViSearch Backend API",
        description="Vietnamese Document Search Engine Service Layer (Member #4)",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @application.get("/api/health", tags=["health"])
    def health_check() -> dict[str, object]:
        cur_settings = get_settings()
        runtime = get_engine_runtime(cur_settings)
        stats = runtime.get_stats_snapshot()
        return {
            "status": "ok",
            "engine_mode": "mock_fallback" if runtime.is_mock else "visearch_dev_external",
            "active_docs": stats.get("active_docs", 0),
            "deleted_docs": stats.get("deleted_docs", 0),
            "sqlite_path": str(cur_settings.db_path),
        }

    application.include_router(search.router)
    application.include_router(documents.router)
    application.include_router(admin.router)
    application.include_router(eval_router.router)
    return application


app = create_app()
