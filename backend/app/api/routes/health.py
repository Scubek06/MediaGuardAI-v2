"""System health and readiness endpoints (SRS Sec 7.3: GET /api/system/health)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.api.dependencies import get_app_settings, get_db_manager, get_llm_gateway
from app.core.config import Settings
from app.core.gateway.router import LLMGateway
from app.core.logging import request_id_ctx_var
from app.db.session import DatabaseManager
from app.schemas.health import DependencyStatus, SystemHealthResponse

router = APIRouter(prefix="/system", tags=["System"])


async def _build_health_payload(
    settings: Settings,
    db_manager: DatabaseManager,
    gateway: LLMGateway,
) -> SystemHealthResponse:
    storage_ready = settings.storage_root.exists()
    db_ok, db_detail = await db_manager.check_health()
    cap_health = gateway.get_health_summary()
    any_cap_ready = any(c.active_provider is not None for c in cap_health)
    any_cap_degraded = any(c.degraded for c in cap_health)

    if settings.degraded_mode:
        router_status: str = "degraded"
        router_detail = "Running in local degraded mode (cloud providers disabled)"
    elif any_cap_ready:
        router_status = "degraded" if any_cap_degraded else "healthy"
        router_detail = f"LLMGateway active across {len(cap_health)} capabilities"
    else:
        router_status = "unconfigured"
        router_detail = "No active providers configured"

    subsystems = [
        DependencyStatus(
            name="api",
            status="healthy",
            detail="FastAPI core operational",
        ),
        DependencyStatus(
            name="storage",
            status="healthy" if storage_ready else "degraded",
            detail="Storage available" if storage_ready else "Storage unavailable",
        ),
        DependencyStatus(
            name="database",
            status="healthy" if db_ok else "unavailable",
            detail=db_detail,
        ),
        DependencyStatus(
            name="provider_router",
            status=router_status,  # type: ignore[arg-type]
            detail=router_detail,
        ),
    ]

    overall: str = (
        "degraded" if not storage_ready or not db_ok or settings.degraded_mode else "healthy"
    )

    return SystemHealthResponse(
        status=overall,  # type: ignore[arg-type]
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        api_prefix=settings.api_prefix,
        degraded_mode=settings.degraded_mode,
        timestamp=datetime.now(UTC),
        request_id=request_id_ctx_var.get("-"),
        subsystems=subsystems,
        capabilities=[]
        if settings.app_env == "production"
        else [c.model_dump(mode="json") for c in cap_health],
    )


@router.get(
    "/health",
    response_model=SystemHealthResponse,
    summary="System health and subsystem readiness",
)
async def get_system_health(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
    gateway: LLMGateway = Depends(get_llm_gateway),
) -> SystemHealthResponse:
    """Return current application health, mode, and provider capability status."""
    return await _build_health_payload(settings, db_manager, gateway)


@router.get("/ready")
async def readiness(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> dict[str, bool]:
    from tempfile import TemporaryFile

    from fastapi import HTTPException
    from sqlalchemy import select

    from app.models.entities import ProjectShare

    try:
        with TemporaryFile(dir=settings.storage_root) as stream:
            stream.write(b"check")
            stream.flush()
        async with db_manager.engine.connect() as conn:
            await conn.execute(select(ProjectShare.user_id).limit(0))
        ready, _ = await db_manager.check_health()
    except Exception:
        ready = False
    if not ready:
        raise HTTPException(status_code=503, detail="Service dependencies unavailable.")
    return {"ready": True}
