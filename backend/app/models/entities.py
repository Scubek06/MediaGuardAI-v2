"""Complete SQLAlchemy 2.x ORM data dictionary covering all 21+ SRS Section 3.6 tables."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONDictType, Vector1024Type, new_uuid, utc_now


class User(Base):
    """Platform user account with 4-role RBAC (SRS Sec 2.3, FR-M6-07)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="producer", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    otp_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    otp_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_resend_after: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    otp_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    otp_resend_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    otp_resend_window_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    projects: Mapped[list[Project]] = relationship(back_populates="owner")


class RefreshSession(Base):
    """One-time opaque refresh token; every rotation creates a new session row."""

    __tablename__ = "refresh_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Project(Base):
    """Primary isolation unit for all media, rights, audience, and RAG records."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    owner: Mapped[User] = relationship(back_populates="projects")
    media_assets: Mapped[list[MediaAsset]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    contracts: Mapped[list[Contract]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    audience_insights_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    open_conflicts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MediaAsset(Base):
    """Uploaded media file or public URL ingested in Module 1 (FR-M1-01..08)."""

    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confidential: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    technical_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    content_profile: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="ffprobe")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    fallback_events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    project: Mapped[Project] = relationship(back_populates="media_assets")
    media_meta: Mapped[MediaMetadata | None] = relationship(
        back_populates="asset", uselist=False, cascade="all, delete-orphan"
    )
    transcripts: Mapped[list[MediaTranscript]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )
    scenes: Mapped[list[MediaScene]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )


class MediaMetadata(Base):
    """Project-level release metadata and intended use for a media asset (FR-M1-02, FR-M1-08)."""

    __tablename__ = "media_metadata"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    producer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creator: Mapped[str | None] = mapped_column(String(255), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    territories: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    platforms: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    intended_use_period: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creation_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    intended_use: Mapped[dict[str, Any]] = mapped_column(JSONDictType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    asset: Mapped[MediaAsset] = relationship(back_populates="media_meta")


class MediaTranscript(Base):
    """Timestamped STT segments with per-segment provider provenance (FR-M2-02)."""

    __tablename__ = "media_transcripts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    asset: Mapped[MediaAsset] = relationship(back_populates="transcripts")


class MediaScene(Base):
    """Detected scenes, sampled frames, OCR text, and detected clearance elements (FR-M2-03..05)."""

    __tablename__ = "media_scenes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    frame_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_elements: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="pyscenedetect")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    asset: Mapped[MediaAsset] = relationship(back_populates="scenes")


class ReferenceAsset(Base):
    """User-supplied reference image/audio for similarity indicator matching (FR-M2-08)."""

    __tablename__ = "reference_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    perceptual_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    audio_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SimilarityMatch(Base):
    """Similarity match indicator between a media asset and reference asset (FR-M2-08, FR-M2-09)."""

    __tablename__ = "similarity_matches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_asset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("reference_assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp_range: Mapped[str | None] = mapped_column(String(64), nullable=True)
    indicator_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    disclaimer: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        default="Review indicator only; not proof of ownership or infringement.",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Contract(Base):
    """Uploaded rights document (PDF, DOCX, scan/image) in Module 3 (FR-M3-01..06)."""

    __tablename__ = "contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(64), nullable=False, default="contract")
    extraction_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    confidential: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    kb_sync_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_review", server_default="pending_review"
    )
    kb_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    kb_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="pymupdf")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verification_result_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("verification_results.id"), nullable=True
    )
    report_linkage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    project: Mapped[Project] = relationship(back_populates="contracts")
    parties: Mapped[list[ContractParty]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    licenses: Mapped[list[LicenseDetail]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    clauses: Mapped[list[ContractClause]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )


class ContractParty(Base):
    """Named party in a rights contract (licensor, licensee, witness, etc.)."""

    __tablename__ = "contract_parties"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    party_name: Mapped[str] = mapped_column(String(255), nullable=False)
    party_role: Mapped[str] = mapped_column(String(64), nullable=False, default="party")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    contract: Mapped[Contract] = relationship(back_populates="parties")


class LicenseDetail(Base):
    """Normalized license summary linked to a contract."""

    __tablename__ = "license_details"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    license_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    territory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration: Mapped[str | None] = mapped_column(String(128), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exclusivity: Mapped[str | None] = mapped_column(String(64), nullable=True)
    permitted_media: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    commercial: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    modification: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attribution: Mapped[str | None] = mapped_column(Text, nullable=True)
    restrictions: Mapped[str | None] = mapped_column(Text, nullable=True)
    renewal_termination: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    contract: Mapped[Contract] = relationship(back_populates="licenses")


class ContractClause(Base):
    """Extracted clause with source page/span, human review status, and BGE-M3 embedding."""

    __tablename__ = "contract_clauses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    clause_type: Mapped[str] = mapped_column(String(128), nullable=False)
    clause_text: Mapped[str] = mapped_column(Text, nullable=False)
    parties: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    licence_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    territory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration: Mapped[str | None] = mapped_column(String(128), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exclusivity: Mapped[str | None] = mapped_column(String(64), nullable=True)
    permitted_media: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    commercial_rights: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    modification_rights: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attribution: Mapped[str | None] = mapped_column(Text, nullable=True)
    restrictions: Mapped[str | None] = mapped_column(Text, nullable=True)
    renewal_termination: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    span: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="extracted")
    embedding: Mapped[list[float] | None] = mapped_column(Vector1024Type, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_host: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="rule-extractor")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    contract: Mapped[Contract] = relationship(back_populates="clauses")


class RightsRecord(Base):
    """Known ownership or clearance record attached to a media asset."""

    __tablename__ = "rights_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Pending review"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class VerificationRequest(Base):
    """Request to verify a media asset's detected elements against project contracts (FR-M3-07)."""

    __tablename__ = "verification_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    intended_use: Mapped[dict[str, Any]] = mapped_column(JSONDictType, nullable=False, default=dict)
    region: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    result: Mapped[VerificationResult | None] = relationship(
        back_populates="request", uselist=False, cascade="all, delete-orphan"
    )


class VerificationResult(Base):
    """Overall verification status outcome for a request (FR-M3-14)."""

    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("verification_requests.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    overall_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Pending review"
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="verifier")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    request: Mapped[VerificationRequest] = relationship(back_populates="result")
    conflicts: Mapped[list[ConflictRecord]] = relationship(
        back_populates="result", cascade="all, delete-orphan"
    )


class ConflictRecord(Base):
    """VerificationFlag raised during rights verification with human review (FR-M3-08..10)."""

    __tablename__ = "conflict_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    result_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("verification_results.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    asset_item_id: Mapped[str] = mapped_column(String(64), nullable=False)
    clause_ids: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    flag_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONDictType, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    reviewer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="verifier")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    result: Mapped[VerificationResult] = relationship(back_populates="conflicts")


class PublishedContent(Base):
    """Published content entity tracked for Module 4 audience intelligence."""

    __tablename__ = "published_content"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    asset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(64), nullable=False)
    external_content_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AudienceHistoricalRecord(Base):
    """Historical audience analytics tracking for trend analysis over time (TASK 6)."""

    __tablename__ = "audience_historical"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    content_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("published_content.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    record_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
    dataset_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sentiment_distribution: Mapped[dict[str, float]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    topics: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    aspects: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    complaints: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    suggestions: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    language_mix: Mapped[dict[str, float]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="xlm-r")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AudienceComment(Base):
    """Normalized audience comment with language & sentiment classification (FR-M4-02..05)."""

    __tablename__ = "audience_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    content_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("published_content.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_comment_id: Mapped[str] = mapped_column(String(255), nullable=False)
    author_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="en", index=True)
    sentiment: Mapped[str] = mapped_column(
        String(32), nullable=False, default="neutral", index=True
    )
    sentiment_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_spam: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    commented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EngagementMetric(Base):
    """Engagement snapshot metrics for published content."""

    __tablename__ = "engagement_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    content_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("published_content.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    views: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comments_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AudienceInsightRecord(Base):
    """Aggregated multilingual audience insight record (Module 4 output)."""

    __tablename__ = "audience_insights"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    content_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("published_content.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    period: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sentiment_distribution: Mapped[dict[str, float]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    topics: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    aspects: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    trend: Mapped[list[dict[str, Any]]] = mapped_column(JSONDictType, nullable=False, default=list)
    complaints: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    suggestions: Mapped[list[str]] = mapped_column(JSONDictType, nullable=False, default=list)
    sample_comment_ids: Mapped[list[str]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    language_mix: Mapped[dict[str, float]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="xlm-r")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class KBChunk(Base):
    """Unified RAG knowledge base chunk with pinned BGE-M3 vector(1024) (Module 5)."""

    __tablename__ = "kb_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    document_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    confidential: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    embedding: Mapped[list[float]] = mapped_column(Vector1024Type, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding_host: Mapped[str] = mapped_column(String(128), nullable=False)
    embedded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class Recommendation(Base):
    """Evidence-grounded recommendation generated by Insight & Recommendation Agent."""

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_ids: Mapped[list[str]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    retrieval_scores: Mapped[list[float]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    insufficient_evidence: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="rag")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AITask(Base):
    """Durable background task state supporting crash recovery and provider pause/resume."""

    __tablename__ = "ai_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="pending", index=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    result_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONDictType, nullable=False, default=dict
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class AIAgentLog(Base):
    """Per-call agent execution and provider audit log (FR-D-04)."""

    __tablename__ = "ai_agent_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    task_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai_tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    input_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    output_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fallback_events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONDictType, nullable=False, default=list
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ProviderUsageLedger(Base):
    """Daily usage and quota tracking per provider and capability (FR-G-06)."""

    __tablename__ = "provider_usage_ledger"
    __table_args__ = (
        UniqueConstraint("provider", "capability", "usage_date", name="uq_provider_cap_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    capability: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    usage_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    requests_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audio_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    neurons_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class Report(Base):
    """Generated PDF/DOCX report record with download audit trail (FR-M6-05, FR-M6-08)."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_type: Mapped[str] = mapped_column(String(32), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    generated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONDictType, nullable=False, default=dict)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="reportlab")
    host: Mapped[str] = mapped_column(String(128), nullable=False, default="localhost")
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditLog(Base):
    """Security and user-action audit trail (report downloads, flag decisions, admin actions)."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONDictType, nullable=False, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


Index("ix_kb_chunks_project_source", KBChunk.project_id, KBChunk.source_type)
Index("ix_kb_chunks_project_confidential", KBChunk.project_id, KBChunk.confidential)
Index("ix_conflict_records_result_status", ConflictRecord.result_id, ConflictRecord.review_status)


class ProjectShare(Base):
    __tablename__ = "project_shares"
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    note: Mapped[str | None] = mapped_column(String(1000))
