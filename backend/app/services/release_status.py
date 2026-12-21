"""Shared verification snapshots for the dashboard and reports."""

from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.entities import (
    ConflictRecord,
    Contract,
    ContractClause,
    KBChunk,
    MediaAsset,
    MediaMetadata,
    VerificationRequest,
    VerificationResult,
)


def serialize_clause(c: ContractClause) -> dict[str, Any]:
    return {
        "clause_id": c.id,
        "document_id": c.contract_id,
        "clause_type": c.clause_type,
        "clause_text": c.clause_text,
        "parties": c.parties,
        "owner": c.owner,
        "licence_type": c.licence_type,
        "territory": c.territory,
        "duration": c.duration,
        "start_date": c.start_date.isoformat() if c.start_date else None,
        "end_date": c.end_date.isoformat() if c.end_date else None,
        "exclusivity": c.exclusivity,
        "permitted_media": c.permitted_media,
        "commercial_rights": c.commercial_rights,
        "modification_rights": c.modification_rights,
        "attribution": c.attribution,
        "restrictions": c.restrictions,
        "renewal_termination": c.renewal_termination,
        "source_page": c.page_number,
        "text_span": c.span,
        "extraction_confidence": c.extraction_confidence,
        "review_status": c.review_status,
        "provider": c.provider,
        "model": c.model,
        "degraded": c.degraded,
    }


def release_inputs(asset: MediaAsset, meta: MediaMetadata | None) -> dict[str, Any]:
    return {
        "checksum": asset.checksum_sha256,
        "analysis": (asset.content_profile or {}).get("analysis_status"),
        "territories": meta.territories if meta else [],
        "platforms": meta.platforms if meta else [],
        "date": meta.release_date.isoformat() if meta and meta.release_date else None,
        "period": meta.intended_use_period if meta else None,
        "use": meta.intended_use if meta else {},
    }


async def stale_requests(
    session: AsyncSession,
    project_id: str,
    assets: list[MediaAsset],
    requests: list[VerificationRequest],
) -> set[str]:
    """A previous assessment cannot clear a changed inventory or a revised grant."""
    media = {a.id: a for a in assets}
    ids = {g["clause_id"] for req in requests for g in req.intended_use.get("grants", [])}
    clauses = {}
    if ids:
        rows = await session.scalars(
            select(ContractClause)
            .join(Contract, Contract.id == ContractClause.contract_id)
            .where(Contract.project_id == project_id, ContractClause.id.in_(ids))
        )
        clauses = {c.id: serialize_clause(c) for c in rows}
    metas = {
        m.asset_id: m
        for m in await session.scalars(
            select(MediaMetadata).where(MediaMetadata.asset_id.in_(media.keys()))
        )
    }
    stale = set()
    for req in requests:
        plan = req.intended_use
        asset = media.get(req.asset_id)
        if (
            not asset
            or asset.status != "processed"
            or "grants" not in plan
            or plan.get("inputs") != release_inputs(asset, metas.get(req.asset_id))
            or plan.get("elements") != (asset.content_profile or {}).get("detected_elements", [])
            or any(g != clauses.get(g["clause_id"]) for g in plan.get("grants", []))
        ):
            stale.add(req.id)
    return stale


async def current_requests(session: AsyncSession, project_id: str) -> set[str]:
    """Exclude superseded runs even if the newest one has not been indexed."""
    assets = list(
        await session.scalars(select(MediaAsset).where(MediaAsset.project_id == project_id))
    )
    latest: dict[str, VerificationRequest] = {}
    for req in await session.scalars(
        select(VerificationRequest)
        .join(VerificationResult, VerificationResult.request_id == VerificationRequest.id)
        .where(VerificationRequest.project_id == project_id)
        .order_by(VerificationResult.created_at.desc(), VerificationResult.id.desc())
    ):
        latest.setdefault(req.asset_id, req)
    if not latest:
        return set()
    stale = await stale_requests(session, project_id, assets, list(latest.values()))
    return {req.id for req in latest.values()} - stale


async def current_evidence(session: AsyncSession, project_id: str) -> ColumnElement[bool]:
    valid = await current_requests(session, project_id)
    return and_(
        KBChunk.project_id == project_id,
        or_(KBChunk.source_type != "rights_verification", KBChunk.source_id.in_(valid)),
        or_(
            KBChunk.source_type != "contract_clause",
            exists(
                select(Contract.id).where(
                    Contract.id == KBChunk.source_id,
                    Contract.project_id == KBChunk.project_id,
                    Contract.kb_sync_status == "synced",
                )
            ),
        ),
    )


async def project_clearance(session: AsyncSession, project_id: str) -> tuple[str, int]:
    """Roll up one latest assessment per asset and count its outstanding flags once."""
    assets = list(
        await session.scalars(select(MediaAsset).where(MediaAsset.project_id == project_id))
    )
    latest: dict[str, tuple[VerificationRequest, VerificationResult]] = {}
    rows = await session.execute(
        select(VerificationRequest, VerificationResult)
        .join(VerificationResult, VerificationResult.request_id == VerificationRequest.id)
        .where(VerificationRequest.project_id == project_id)
        .order_by(VerificationResult.created_at.desc(), VerificationResult.id.desc())
    )
    for req, result in rows:
        latest.setdefault(req.asset_id, (req, result))
    if not latest:
        return "Pending review", 0
    stale = await stale_requests(session, project_id, assets, [req for req, _ in latest.values()])
    statuses = set()
    for asset in assets:
        if asset.id not in latest:
            statuses.add("Pending review")
            continue
        req, result = latest[asset.id]
        statuses.add("Pending review" if req.id in stale else result.overall_status)
    count = await session.scalar(
        select(func.count(ConflictRecord.id)).where(
            ConflictRecord.result_id.in_(
                [r.id for req, r in latest.values() if req.id not in stale]
            ),
            ConflictRecord.review_status == "open",
        )
    )
    for status in (
        "Expired licence",
        "Restricted",
        "Missing information",
        "Potential conflict",
        "Pending review",
    ):
        if status in statuses:
            return status, int(count or 0)
    clear = "Clear based on available records"
    return clear if statuses == {clear} else "Pending review", int(count or 0)
