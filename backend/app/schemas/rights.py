"""Request and response schemas for Module 3 (Contracts & Rights Verification)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.contracts import FlagDecisionStatus, OverallVerificationStatus


class ClauseCorrectionInput(BaseModel):
    """Editable fields when a reviewer confirms or corrects an extracted clause (FR-M3-12)."""

    clause_id: str
    review_status: Literal["confirmed", "corrected"] = "confirmed"
    clause_type: str | None = None
    parties: list[str] | None = None
    owner: str | None = None
    licence_type: str | None = None
    duration: str | None = None
    territory: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    exclusivity: str | None = None
    permitted_media: list[str] | None = None
    commercial_rights: bool | None = None
    modification_rights: bool | None = None
    attribution: str | None = None
    restrictions: str | None = None
    renewal_termination: str | None = None
    text_span: str | None = None


class ContractConfirmRequest(BaseModel):
    """Human confirmation payload for POST /api/contracts/{contract_id}/confirm."""

    clauses: list[ClauseCorrectionInput] = Field(default_factory=list)
    confirm_all_remaining: bool = True


class ContractResponse(BaseModel):
    """Contract detail response including extracted clauses and parties."""

    id: str
    project_id: str
    title: str
    filename: str
    document_type: str
    extraction_method: str | None = None
    page_count: int
    confidential: bool
    status: str
    parties: list[dict[str, str]] = Field(default_factory=list)
    kb_sync_status: str = "pending_review"
    kb_sync_error: str | None = None
    kb_synced_at: datetime | None = None
    extracted_text_preview: str = ""
    clauses: list[dict[str, Any]] = Field(default_factory=list)
    audit: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class RightsVerifyRequest(BaseModel):
    """Request payload for POST /api/rights/verify (FR-M3-07)."""

    project_id: str
    asset_id: str
    element_clauses: dict[str, list[str]] = Field(default_factory=dict)
    territories: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    publication_date: date | None = None
    commercial: bool | None = None
    modification_planned: bool | None = None
    distribution_channels: list[str] = Field(default_factory=list)


class FlagDecisionRequest(BaseModel):
    """Single-click confirm/dismiss decision payload for POST /api/rights/{request_id}/decision."""

    conflict_id: str
    decision: FlagDecisionStatus
    note: str | None = Field(default=None, max_length=1000)


class VerificationResultResponse(BaseModel):
    """Complete rights verification result with flags and non-legal-advice notice."""

    request_id: str
    project_id: str
    asset_id: str
    outdated: bool = False
    original_status: str | None = None
    release_plan: dict[str, Any] = Field(default_factory=dict)
    overall_status: OverallVerificationStatus
    explanation: str
    confidence: float
    decision_support_notice: str = (
        "All rights verification findings provide decision support for human review only, "
        "not legal advice or an automated publishing decision."
    )
    flags: list[dict[str, Any]] = Field(default_factory=list)
    audit: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
