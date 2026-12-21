"""Module 6 routes: PDF/DOCX report generation, retrieval, and audited download."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.report_agent import ReportBuilderAgent
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
from app.core.gateway.router import LLMGateway
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import (
    AIAgentLog,
    AITask,
    AudienceInsightRecord,
    ConflictRecord,
    Contract,
    KBChunk,
    MediaAsset,
    PublishedContent,
    Recommendation,
    Report,
    User,
    VerificationRequest,
    VerificationResult,
)
from app.schemas.audience_rag_reports import ReportGenerateRequest, ReportResponse
from app.services.release_status import current_evidence, current_requests

router = APIRouter(tags=["Module 6: Reports"])


def _build_report_traceability(
    *,
    assets: Sequence[MediaAsset],
    contracts: Sequence[Contract],
    verification: VerificationResult | None,
    audience_analysis: AudienceInsightRecord | None,
    cited_chunks: Sequence[KBChunk],
) -> dict[str, Any]:
    """Build provenance only from records already scoped to the requested project."""
    return {
        "source_media_ids": [asset.id for asset in assets],
        "contract_ids": [contract.id for contract in contracts],
        "rights_verification_ids": [verification.id] if verification else [],
        "rights_verification_request_ids": [verification.request_id] if verification else [],
        "audience_analysis_ids": [audience_analysis.id] if audience_analysis else [],
        "rag_source_ids": [chunk.id for chunk in cited_chunks],
        "rag_sources": [
            {
                "chunk_id": chunk.id,
                "source_type": chunk.source_type,
                "source_id": chunk.source_id,
                "content_id": chunk.content_id,
                "clause_id": (
                    chunk.metadata_json.get("clause_id")
                    if isinstance(chunk.metadata_json, dict)
                    else None
                ),
            }
            for chunk in cited_chunks
        ],
    }


def _serialize_report(r: Report) -> ReportResponse:
    traceability = r.summary_json.get("traceability", {})
    if not isinstance(traceability, dict):
        traceability = {}
    return ReportResponse(
        id=r.id,
        project_id=r.project_id,
        task_id=traceability.get("task_id"),
        task_ids=traceability.get("task_ids", []),
        report_type=r.report_type,
        format=r.format,
        title=r.title,
        file_path=r.file_path,
        download_url=f"/api/reports/{r.id}/download",
        source_media_ids=traceability.get("source_media_ids", []),
        contract_ids=traceability.get("contract_ids", []),
        rights_verification_ids=traceability.get("rights_verification_ids", []),
        rights_verification_request_ids=traceability.get("rights_verification_request_ids", []),
        audience_analysis_ids=traceability.get("audience_analysis_ids", []),
        rag_source_ids=traceability.get("rag_source_ids", []),
        rag_sources=traceability.get("rag_sources", []),
        status="completed",
        summary_json=r.summary_json,
        audit={
            "provider": r.provider,
            "model": r.model,
            "host": r.host,
            "degraded": r.degraded,
        },
        created_at=r.created_at,
    )


@router.post(
    "/reports/generate",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a PDF or DOCX rights/audience report with audit appendix (FR-M6-05..12)",
)
async def generate_report(
    payload: ReportGenerateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> ReportResponse:
    project = await verify_project_access(payload.project_id, current_user, session)

    # Scope each snapshot before choosing a latest record. Never pair unrelated assets.
    media = list(
        await session.scalars(
            select(MediaAsset)
            .where(MediaAsset.project_id == project.id)
            .order_by(MediaAsset.created_at)
        )
    )
    by_id = {a.id: a for a in media}
    asset_id = payload.asset_id
    if asset_id is not None and asset_id not in by_id:
        raise NotFoundError("Media not found in project.")
    if payload.report_type == "audience" and payload.verification_request_id:
        raise ValidationAppError("Audience reports cannot select a verification.")
    if payload.report_type == "rights" and payload.insight_id:
        raise ValidationAppError("Rights reports cannot select an audience analysis.")

    runs: dict[str, tuple[VerificationRequest, VerificationResult]] = {}
    if payload.report_type != "audience":
        stmt = (
            select(VerificationRequest, VerificationResult)
            .join(VerificationResult, VerificationResult.request_id == VerificationRequest.id)
            .where(VerificationRequest.project_id == project.id)
            .order_by(VerificationResult.created_at.desc())
        )
        if payload.verification_request_id:
            stmt = stmt.where(VerificationRequest.id == payload.verification_request_id)
        for req, result in (await session.execute(stmt)).all():
            if req.asset_id in by_id and asset_id in (None, req.asset_id):
                runs.setdefault(req.asset_id, (req, result))
        if payload.verification_request_id:
            if not runs:
                raise NotFoundError("Verification not found for this selection.")
            asset_id = next(iter(runs))

    insights: dict[str | None, tuple[PublishedContent, AudienceInsightRecord]] = {}
    if payload.report_type != "rights":
        audience_stmt = (
            select(PublishedContent, AudienceInsightRecord)
            .join(AudienceInsightRecord, AudienceInsightRecord.content_id == PublishedContent.id)
            .where(PublishedContent.project_id == project.id)
            .order_by(AudienceInsightRecord.created_at.desc())
        )
        if payload.insight_id:
            audience_stmt = audience_stmt.where(AudienceInsightRecord.id == payload.insight_id)
        for content, insight in (await session.execute(audience_stmt)).all():
            if asset_id is not None and content.asset_id != asset_id:
                continue
            if content.asset_id is not None and content.asset_id not in by_id:
                continue
            insights.setdefault(content.asset_id, (content, insight))
        if payload.insight_id:
            if not insights:
                raise NotFoundError("Audience analysis not found for this selection.")
            asset_id = next(iter(insights))
            if asset_id is None and payload.report_type == "combined":
                raise ValidationAppError("Choose an audience-only report for unlinked feedback.")

    keys: list[str | None] = (
        [asset_id] if asset_id is not None or payload.insight_id else list(by_id)
    )
    if not payload.insight_id and not asset_id and None in insights:
        keys.append(None)
    if payload.report_type == "audience":
        keys = [k for k in keys if k in insights]
    if not keys:
        raise ValidationAppError("No matching media or audience analysis for this report.")
    assets = [by_id[k] for k in keys if k is not None]
    runs = {k: v for k, v in runs.items() if k in keys}
    insights = {k: v for k, v in insights.items() if k in keys}
    grants = {
        g["clause_id"]: g for req, _ in runs.values() for g in req.intended_use.get("grants", [])
    }
    contract_ids = {g["document_id"] for g in grants.values()}
    contracts = list(
        await session.scalars(
            select(Contract).where(Contract.project_id == project.id, Contract.id.in_(contract_ids))
        )
    )
    current = await current_requests(session, project.id)
    result_ids = [v.id for _, v in runs.values()]
    flags = list(
        await session.scalars(
            select(ConflictRecord)
            .where(ConflictRecord.result_id.in_(result_ids))
            .order_by(ConflictRecord.created_at)
        )
    )
    request_ids = [r.id for r, _ in runs.values()]
    insight_ids = [i.id for _, i in insights.values()]
    recs = (
        (
            await session.execute(
                select(Recommendation)
                .where(Recommendation.project_id == project.id)
                .order_by(Recommendation.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    cited_chunk_ids = {
        evidence_id
        for recommendation in recs
        for evidence_id in recommendation.supporting_evidence_ids
        if isinstance(evidence_id, str)
    }
    cited_chunks = (
        (
            await session.execute(
                select(KBChunk).where(
                    await current_evidence(session, project.id),
                    KBChunk.id.in_(cited_chunk_ids),
                )
            )
        )
        .scalars()
        .all()
        if cited_chunk_ids
        else []
    )

    def in_scope(chunk: KBChunk) -> bool:
        if chunk.source_type == "rights_verification":
            return chunk.source_id in request_ids
        if chunk.source_type == "media_transcript":
            return chunk.source_id in keys
        if chunk.source_type == "audience_insight":
            return chunk.source_id in insight_ids
        if chunk.source_type == "contract_clause":
            return chunk.metadata_json.get("clause_id") in grants
        return not (asset_id or payload.insight_id or payload.verification_request_id)

    allowed = {chunk.id for chunk in cited_chunks if in_scope(chunk)}
    recs = [
        r
        for r in recs
        if not r.insufficient_evidence
        and r.supporting_evidence_ids
        and set(r.supporting_evidence_ids) <= allowed
    ]
    used = {cid for r in recs for cid in r.supporting_evidence_ids}
    cited_chunks = [chunk for chunk in cited_chunks if chunk.id in used]
    traceability = _build_report_traceability(
        assets=assets,
        contracts=contracts,
        verification=None,
        audience_analysis=None,
        cited_chunks=cited_chunks,
    )

    traceability.update(
        rights_verification_ids=result_ids,
        rights_verification_request_ids=request_ids,
        audience_analysis_ids=insight_ids,
    )
    task = AITask(
        project_id=project.id,
        task_type="report_generation",
        status="running",
        progress=10,
        status_message="Generating report",
        input_payload=traceability,
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()
    traceability = {**traceability, "task_id": task.id, "task_ids": [task.id]}
    await session.commit()

    sections = []
    audit_appendix = []
    for key in keys:
        asset = by_id.get(key) if key is not None else None
        label = f"{asset.filename} ({asset.id})" if asset else "Unlinked audience feedback"
        rights: dict[str, Any] = {}
        audience: dict[str, Any] = {}
        sources = [asset] if asset else []
        if key is not None and key in runs:
            req, ver = runs[key]
            plan = req.intended_use
            current_flags = [f for f in flags if f.result_id == ver.id]
            open_count = sum(f.review_status == "open" for f in current_flags)
            rights = {
                "overall_status": ver.overall_status
                if req.id in current
                else "Evidence changed or unavailable - verify again",
                "request_id": req.id,
                "intended_use_summary": {
                    k: v
                    for k, v in plan.items()
                    if k not in ("elements", "grants", "index_status", "inputs")
                },
                "human_review_summary": f"{open_count} open of {len(current_flags)} findings",
                "clauses": plan.get("grants", []),
                "flags": [
                    dict(
                        flag_type=f.flag_type,
                        severity=f.severity,
                        status=f.review_status,
                        explanation=f.explanation,
                        evidence=f.evidence,
                        element=f.asset_item_id,
                        reviewer=f.reviewer_name,
                        note=f.decision_note,
                        decision_at=f.decision_at,
                    )
                    for f in current_flags
                ],
            }
            sources.append(ver)
        if key in insights:
            content, insight = insights[key]
            audience = {
                field: getattr(insight, field)
                for field in (
                    "source",
                    "period",
                    "dataset_size",
                    "sentiment_distribution",
                    "language_mix",
                    "topics",
                    "complaints",
                    "suggestions",
                    "summary",
                    "limitations",
                    "sample_comment_ids",
                )
            }
            audience.update(
                content_title=content.title or content.external_content_id,
                insight_id=insight.id,
                engagement=content.metadata_json.get("engagement"),
                actions=content.metadata_json.get("audience_report", {}).get("recommendations", []),
                positive_themes=content.metadata_json.get("audience_report", {}).get(
                    "positive_themes", []
                ),
                negative_themes=content.metadata_json.get("audience_report", {}).get(
                    "negative_themes", []
                ),
                common_questions=content.metadata_json.get("audience_report", {}).get(
                    "common_questions", []
                ),
                audience_interests=content.metadata_json.get("audience_report", {}).get(
                    "audience_interests", []
                ),
            )
            sources.append(insight)
        sections.append((label, rights, audience))
        for source in sources:
            audit_appendix.append(
                dict(
                    component=f"{label} / {type(source).__name__}",
                    provider=source.provider,
                    model=source.model,
                    host=source.host,
                    degraded=source.degraded,
                )
            )
    rights_data = sections[0][1] if len(sections) == 1 else {"overall_status": "See each asset"}
    audience_data = sections[0][2] if len(sections) == 1 else {}

    output_dir = settings.storage_root / "projects" / project.id / "reports"
    builder = ReportBuilderAgent(gateway=gateway)
    try:
        file_path, provider, model, host, degraded = await builder.generate_report(
            output_dir=output_dir,
            project_name=project.name,
            groups=sections,
            report_type=payload.report_type,
            fmt=payload.format,
            rights_data=rights_data,
            audience_data=audience_data,
            recommendations=[
                {
                    "text": r.text,
                    "supporting_evidence_ids": [
                        evidence_id
                        for evidence_id in r.supporting_evidence_ids
                        if evidence_id in traceability["rag_source_ids"]
                    ],
                }
                for r in recs
            ],
            audit_appendix=audit_appendix,
        )
    except Exception as exc:
        task.status = "failed"
        task.progress = 100
        task.status_message = "Report generation failed"
        task.error_message = f"Report generation failed ({type(exc).__name__})."
        task.completed_at = datetime.now(UTC)
        await session.commit()
        raise

    title = payload.title or f"{project.name} — {payload.report_type.title()} Report"
    report = Report(
        project_id=project.id,
        report_type=payload.report_type,
        format=payload.format,
        title=title,
        file_path=str(file_path),
        generated_by=current_user.id,
        summary_json={
            "overall_status": rights_data.get("overall_status", "Not assessed"),
            "flags_count": len(flags),
            "dataset_size": sum(i.dataset_size for _, i in insights.values()),
            "traceability": traceability,
        },
        provider=provider,
        model=model,
        host=host,
        degraded=degraded,
    )
    session.add(report)
    await session.flush()
    task.status = "completed"
    task.progress = 100
    task.status_message = "Report generated"
    task.result_payload = {
        "report_id": report.id,
        "rag_source_ids": traceability["rag_source_ids"],
        "rag_sources": traceability["rag_sources"],
        "degraded": degraded,
    }
    task.completed_at = datetime.now(UTC)

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="ReportAgent",
            action="generate_report",
            status="completed",
            provider=provider,
            model=model,
            host=host,
            degraded=degraded,
            input_ref=project.id,
            output_ref=report.id,
        )
    )
    await record_audit_log(
        session,
        action="report.generated",
        resource_type="report",
        resource_id=report.id,
        user_id=current_user.id,
        project_id=project.id,
        details={"format": payload.format, "report_type": payload.report_type},
        request=request,
    )
    await session.commit()
    await session.refresh(report)
    return _serialize_report(report)


@router.get(
    "/reports",
    response_model=list[ReportResponse],
    summary="List generated reports for a project",
)
async def list_reports(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ReportResponse]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(Report)
                .where(Report.project_id == project_id)
                .order_by(Report.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_report(r) for r in rows]


@router.get(
    "/reports/{report_id}",
    response_model=ReportResponse,
    summary="Retrieve report metadata (FR-M6-08)",
)
async def get_report(
    report_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ReportResponse:
    report = (
        await session.execute(select(Report).where(Report.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise NotFoundError(f"Report '{report_id}' not found.")
    await verify_project_access(report.project_id, current_user, session)
    return _serialize_report(report)


@router.get(
    "/reports/{report_id}/download",
    summary="Download generated PDF/DOCX report and log audit event (FR-M6-08)",
)
async def download_report(
    report_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> FileResponse:
    report = (
        await session.execute(select(Report).where(Report.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise NotFoundError(f"Report '{report_id}' not found.")
    await verify_project_access(report.project_id, current_user, session)

    file_path = Path(report.file_path)
    if not file_path.exists():
        raise NotFoundError("Report file missing from storage.")

    await record_audit_log(
        session,
        action="report.downloaded",
        resource_type="report",
        resource_id=report.id,
        user_id=current_user.id,
        project_id=report.project_id,
        details={"format": report.format},
        request=request,
    )
    await session.commit()

    media_type = (
        "application/pdf"
        if report.format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path=str(file_path), filename=file_path.name, media_type=media_type)
