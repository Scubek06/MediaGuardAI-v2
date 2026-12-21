"""Request and response schemas for Modules 1 & 2 (Media Input & Processing)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.contracts import OverallVerificationStatus


class MediaUploadFormMeta(BaseModel):
    """Parsed metadata fields submitted alongside a media upload or URL."""

    project_id: str
    title: str = Field(min_length=1, max_length=512)
    producer: str | None = None
    territories: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    release_date: date | None = None
    intended_use_period: str | None = None
    commercial: bool = False
    modification_planned: bool = False
    distribution_channels: list[str] = Field(default_factory=list)
    confidential: bool = False
    source_url: str | None = None


class MediaAssetResponse(BaseModel):
    """Summary & full detail response for GET /api/media/{asset_id}."""

    id: str
    project_id: str
    filename: str
    file_type: str
    mime_type: str
    file_path: str
    source_url: str | None = None
    checksum_sha256: str
    file_size_bytes: int
    confidential: bool
    status: str
    technical_metadata: dict[str, Any] = Field(default_factory=dict)
    content_profile: dict[str, Any] = Field(default_factory=dict)
    project_metadata: dict[str, Any] = Field(default_factory=dict)
    transcripts: list[dict[str, Any]] = Field(default_factory=list)
    scenes: list[dict[str, Any]] = Field(default_factory=list)
    similarity_matches: list[dict[str, Any]] = Field(default_factory=list)
    audit: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
    summary_status: str | None = None
    analysis_status: str | None = None
    sampled_frames_notice: str | None = None
    task_id: str | None = None
    created_at: datetime


class ReferenceAssetResponse(BaseModel):
    """Stored reference asset for similarity comparison (FR-M2-08)."""

    id: str
    project_id: str
    name: str
    asset_type: str
    file_path: str
    perceptual_hash: str | None = None
    audio_fingerprint: str | None = None
    created_at: datetime


class VerificationSummaryHint(BaseModel):
    overall_status: OverallVerificationStatus = "Pending review"
