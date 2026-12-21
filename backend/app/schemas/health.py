"""Health check and system status response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class DependencyStatus(BaseModel):
    """Status of an individual subsystem or external capability."""

    name: str
    status: Literal["healthy", "degraded", "unconfigured", "unavailable"]
    detail: str | None = None


class SystemHealthResponse(BaseModel):
    """Response payload for GET /api/system/health (FR-M6-04)."""

    status: Literal["healthy", "degraded", "unhealthy"]
    app_name: str
    version: str
    environment: str
    api_prefix: str
    degraded_mode: bool
    timestamp: datetime
    request_id: str
    decision_support_notice: str = (
        "MediaGuard AI provides decision support for human review only, not legal advice."
    )
    subsystems: list[DependencyStatus] = Field(default_factory=list)
    capabilities: list[dict[str, Any]] = Field(default_factory=list)
