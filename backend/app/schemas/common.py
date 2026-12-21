"""Shared Pydantic response, pagination, and error envelope schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["rights_officer", "producer", "audience_analyst", "admin"]


class ErrorDetail(BaseModel):
    """Structured error body returned by centralized exception handlers."""

    code: str
    message: str
    details: object = None
    request_id: str = "-"


class ErrorResponse(BaseModel):
    """Standard error envelope."""

    error: ErrorDetail


class PaginationParams(BaseModel):
    """Standard pagination parameters honoring NFR-P-05."""

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class PaginatedResponse[T](BaseModel):
    """Generic paginated response wrapper."""

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class TimestampMixin(BaseModel):
    """UTC timestamp helper."""

    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FlagDecisionRequest(BaseModel):
    """Request to confirm or dismiss a verification flag (FR-M3-10, NFR-U-01)."""

    conflict_id: str
    decision: Literal["confirmed", "dismissed"]
    note: str | None = None
