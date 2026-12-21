"""Contract schema tests validating SRS Section 3.3 inter-module Pydantic models."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.contracts import (
    AuditFields,
    ClauseRecord,
    ContentRecord,
    FlagEvidence,
    IntendedUse,
    MediaAssetInventory,
    ProjectMetadata,
    RecommendationRecord,
    SimilarityMatch,
    VerificationFlag,
)


def _sample_audit() -> AuditFields:
    return AuditFields(provider="local", model="faster-whisper", host="localhost", degraded=True)


def test_inter_module_contracts_roundtrip() -> None:
    """All core SRS Section 3.3 Pydantic contracts instantiate and validate cleanly."""
    audit = _sample_audit()
    content = ContentRecord(
        content_id="c-1",
        project_id="p-1",
        file_reference="storage/p-1/video.mp4",
        project_metadata=ProjectMetadata(title="Launch Trailer", territories=["IN", "US"]),
        intended_use=IntendedUse(commercial=True, distribution_channels=["youtube"]),
        confidential=True,
        audit=audit,
    )
    assert content.confidential is True

    inventory = MediaAssetInventory(content_id="c-1", assets=[], audit=audit)
    assert inventory.content_id == "c-1"

    clause = ClauseRecord(
        clause_id="cl-1",
        document_id="doc-1",
        document_type="licence",
        clause_type="territory",
        source_page=2,
        text_span="Valid worldwide for non-commercial use only.",
        extraction_confidence=0.92,
        audit=audit,
    )
    assert clause.review_status == "extracted"

    flag = VerificationFlag(
        flag_id="fl-1",
        request_id="req-1",
        asset_id="a-1",
        clause_ids=["cl-1"],
        flag_type="territory_mismatch",
        severity="high",
        evidence=FlagEvidence(document_id="doc-1", page=2, span="non-commercial use only"),
        explanation="Intended commercial use conflicts with clause restriction.",
        audit=audit,
    )
    assert flag.status == "open"

    rec = RecommendationRecord(
        recommendation_id="rec-1",
        text="Confirm commercial sync license before publication.",
        supporting_evidence_ids=["fl-1"],
        retrieval_scores=[0.91],
        audit=audit,
    )
    assert rec.insufficient_evidence is False


def test_similarity_match_bounds_enforced() -> None:
    """Similarity scores outside [0, 1] are rejected by Pydantic validation."""
    with pytest.raises(ValidationError):
        SimilarityMatch(reference_asset_id="ref-1", score=1.25, method="imagehash")
