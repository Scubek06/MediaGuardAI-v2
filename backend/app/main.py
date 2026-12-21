"""FastAPI application entrypoint and router assembly."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.admin import router as admin_router
from app.api.routes.audience import router as audience_router
from app.api.routes.auth import router as auth_router
from app.api.routes.health import router as health_router
from app.api.routes.media import recover_media_jobs
from app.api.routes.media import router as media_router
from app.api.routes.projects import router as projects_router
from app.api.routes.rag import router as rag_router
from app.api.routes.reports import router as reports_router
from app.api.routes.rights import router as rights_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.gateway.router import LLMGateway
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import DatabaseManager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize storage, database connection/schema, and LLMGateway."""
    settings: Settings = app.state.settings
    settings.storage_root.mkdir(parents=True, exist_ok=True)

    db_manager = DatabaseManager(settings.database_url, echo=False)
    app.state.db_manager = db_manager
    if settings.auto_init_db:
        try:
            await db_manager.init_models()
        except Exception as exc:
            logger.warning("Database initialization deferred (DB unreachable): %s", exc)

    app.state.llm_gateway = LLMGateway(settings=settings)
    worker = asyncio.create_task(recover_media_jobs(db_manager, settings, app.state.llm_gateway))
    try:
        yield
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await db_manager.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory creating a configured FastAPI instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description=(
            "Intelligent Media Rights & Audience Insights Platform. "
            "All rights findings provide decision support for human review only, not legal advice."
        ),
        lifespan=lifespan,
        openapi_url=None if resolved_settings.app_env == "production" else "/openapi.json",
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        RequestContextMiddleware,
        api_version=resolved_settings.app_version,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    # Primary SRS Section 7.3 prefix (/api) + versioned alias (/api/v1)
    api_router = APIRouter()
    api_router.include_router(health_router)
    api_router.include_router(auth_router)
    api_router.include_router(projects_router)
    api_router.include_router(media_router)
    api_router.include_router(rights_router)
    api_router.include_router(audience_router)
    api_router.include_router(rag_router)
    api_router.include_router(reports_router)
    api_router.include_router(admin_router)

    app.include_router(api_router, prefix=resolved_settings.api_prefix)
    app.include_router(api_router, prefix=resolved_settings.api_v1_prefix, include_in_schema=False)

    return app


app = create_app()
