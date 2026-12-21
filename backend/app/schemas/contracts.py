"""Authoritative inter-module Pydantic v2 contracts derived from SRS Section 3.3."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["rights_officer", "producer", "audience_analyst", "admin"]

AssetType = Literal["music", "footage", "logo", "person", "artwork", "text"]
AssetSourceModule = Literal["transcript", "frame", "scene"]
DocumentType = Literal["licence", "contract", "release_form", "permission_email"]
ReviewStatus = Literal["extracted", "confirmed", "corrected"]
FlagType = Literal[
    "no_rights_found",
    "expired",
    "territory_mismatch",
    "media_not_permitted",
    "usage_restriction",
    "exclusivity_conflict",
    "ambiguous",
    "insufficient_evidence",
]
FlagDecisionStatus = Literal["open", "confirmed", "dismissed"]
OverallVerificationStatus = Literal[
    "Clear based on available records",
    "Potential conflict",
    "Restricted",
    "Expired licence",
    "Missing information",
    "Pending review",
]


class FallbackEvent(BaseModel):
    """Audit trace of any provider failover event (FR-G-14)."""

    from_provider: str
    to_provider: str
    reason: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AuditFields(BaseModel):
    """Mandatory audit fields attached to every agent/analysis output (SRS Sec 3.3, FR-G-09)."""

    provider: str
    model: str
    host: str
    degraded: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    confidence_note: str | None = None
    schema_version: str = "1.0"
    fallback_events: list[FallbackEvent] = Field(default_factory=list)


class IntendedUse(BaseModel):
    """Intended distribution and modification metadata (FR-M1-08)."""

    commercial: bool
    modification_planned: bool = False
    distribution_channels: list[str] = Field(default_factory=list)


class TechnicalMetadata(BaseModel):
    """Media file technical metadata extracted via ffprobe / ExifTool (FR-M1-03)."""

    duration_seconds: float | None = None
    codec: str | None = None
    resolution: str | None = None
    frame_rate: float | None = None
    audio_tracks: int | None = None
    creation_date: datetime | None = None


class ProjectMetadata(BaseModel):
    """Project-level release metadata (FR-M1-02)."""

    title: str
    producer: str | None = None
    territories: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    release_date: date | None = None
    intended_use_period: str | None = None


class ContentRecord(BaseModel):
    """Module 1 -> Modules 2, 3, 6 hand-off contract."""

    content_id: str
    project_id: str
    file_reference: str
    technical_metadata: TechnicalMetadata = Field(default_factory=TechnicalMetadata)
    project_metadata: ProjectMetadata
    intended_use: IntendedUse
    content_profile: dict[str, object] = Field(default_factory=dict)
    confidential: bool = False
    audit: AuditFields


class SimilarityMatch(BaseModel):
    """Reference-asset similarity indicator (FR-M2-08, FR-M2-09)."""

    reference_asset_id: str
    score: float = Field(ge=0.0, le=1.0)
    method: str
    indicator_only: bool = True
    disclaimer: str = "Review indicator only; not proof of ownership or infringement."


class DetectedMediaAsset(BaseModel):
    """Individual detected asset within a media item (FR-M2-04)."""

    asset_id: str
    asset_type: AssetType
    timestamp_range: str | None = None
    description: str
    source_module: AssetSourceModule
    confidence: float = Field(ge=0.0, le=1.0)
    similarity_matches: list[SimilarityMatch] = Field(default_factory=list)


class MediaAssetInventory(BaseModel):
    """Module 2 -> Module 3 hand-off contract."""

    content_id: str
    assets: list[DetectedMediaAsset] = Field(default_factory=list)
    audit: AuditFields


class ClauseRecord(BaseModel):
    """Module 3a -> Module 3b, 5 hand-off contract."""

    clause_id: str
    document_id: str
    document_type: DocumentType
    clause_type: str
    parties: list[str] = Field(default_factory=list)
    owner: str | None = None
    licence_type: str | None = None
    territory: str | None = None
    duration: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    exclusivity: str | None = None
    permitted_media: list[str] = Field(default_factory=list)
    commercial_rights: bool | None = None
    modification_rights: bool | None = None
    attribution: str | None = None
    restrictions: str | None = None
    renewal_termination: str | None = None
    source_page: int = Field(ge=1)
    text_span: str = Field(min_length=1)
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus = "extracted"
    audit: AuditFields


class FlagEvidence(BaseModel):
    """Source evidence citation for a verification flag (FR-M3-08)."""

    document_id: str | None = None
    page: int | None = None
    span: str | None = None
    media_timestamp: str | None = None
    source_timestamp: str | None = None  # For media-level timestamp evidence


class VerificationFlag(BaseModel):
    """Module 3b -> Modules 5, 6 hand-off contract."""

    flag_id: str
    request_id: str
    asset_id: str
    clause_ids: list[str] = Field(default_factory=list)
    flag_type: FlagType
    severity: Literal["low", "medium", "high", "critical"]
    evidence: FlagEvidence
    explanation: str
    status: FlagDecisionStatus = "open"
    reviewer: str | None = None
    decision_time: datetime | None = None
    overall_status: OverallVerificationStatus = "Pending review"
    audit: AuditFields
    resolved: bool = False
    resolution_timestamp: datetime | None = None
    resolution_note: str | None = None


class AudienceInsight(BaseModel):
    """Module 4 -> Modules 5, 6 hand-off contract."""

    insight_id: str
    content_id: str
    source: str
    period: str
    sentiment_distribution: dict[str, float] = Field(default_factory=dict)
    topics: list[str] = Field(default_factory=list)
    aspects: list[dict[str, object]] = Field(default_factory=list)
    trend: list[dict[str, object]] = Field(default_factory=list)
    sample_comment_ids: list[str] = Field(default_factory=list)
    language_mix: dict[str, float] = Field(default_factory=dict)
    limitations: str | None = None
    audit: AuditFields


class RecommendationRecord(BaseModel):
    """Module 5 -> Module 6 hand-off contract."""

    recommendation_id: str
    text: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    retrieval_scores: list[float] = Field(default_factory=list)
    insufficient_evidence: bool = False
    audit: AuditFields
