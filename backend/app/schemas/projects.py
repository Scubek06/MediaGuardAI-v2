"""Project, analysis history, and background task schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

WorkflowStatus = Literal[
    "pending",
    "processing",
    "completed",
    "failed",
    "degraded",
    "requires_human_review",
]


class ProjectCreateRequest(BaseModel):
    """Create a new isolated MediaGuard project."""

    name: str = Field(min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    """Basic project representation."""

    id: str
    name: str
    description: str | None = None
    owner_id: str
    status: str
    created_at: datetime
    updated_at: datetime
    audience_summary: dict[str, Any] | None = None


class ProjectSummaryResponse(ProjectResponse):
    """Project list item including clearance status and audience summary (FR-M6-01)."""

    media_count: int = 0
    contract_count: int = 0
    open_flags_count: int = 0
    clearance_status: str = "Pending review"
    audience_summary: dict[str, Any] | None = None
    latest_historical: dict[str, Any] | None = None


class ProjectUpdateRequest(BaseModel):
    """Update project details."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class ProjectHistoryResponse(BaseModel):
    """Complete analysis history for a project (FR-M6-10)."""

    project_id: str
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    verifications: list[dict[str, Any]] = Field(default_factory=list)
    audience_insights: list[dict[str, Any]] = Field(default_factory=list)
    reports: list[dict[str, Any]] = Field(default_factory=list)


class TaskStatusResponse(BaseModel):
    """Async background task status response (NFR-P-04)."""

    id: str
    project_id: str
    task_type: str
    status: str
    workflow_status: WorkflowStatus
    progress: int
    status_message: str | None = None
    result_payload: dict[str, Any] = Field(default_factory=dict)
    source_asset_id: str | None = None
    contract_id: str | None = None
    content_id: str | None = None
    verification_id: str | None = None
    analysis_id: str | None = None
    report_id: str | None = None
    source_ids: list[str] = Field(default_factory=list)
    source_references: list[dict[str, Any]] = Field(default_factory=list)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
