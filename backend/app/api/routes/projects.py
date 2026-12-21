"""Project management, summary dashboard, history, and async task polling."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import (
    AITask,
    AudienceHistoricalRecord,
    AudienceInsightRecord,
    Contract,
    MediaAsset,
    Project,
    ProjectShare,
    PublishedContent,
    Report,
    User,
    VerificationRequest,
    VerificationResult,
)
from app.schemas.common import PaginatedResponse
from app.schemas.projects import (
    ProjectCreateRequest,
    ProjectHistoryResponse,
    ProjectResponse,
    ProjectSummaryResponse,
    ProjectUpdateRequest,
    TaskStatusResponse,
)
from app.services.release_status import current_requests, project_clearance

router = APIRouter(tags=["Projects & Tasks"])

_PUBLIC_TASK_RESULT_KEYS = {
    "asset_id",
    "contract_id",
    "content_id",
    "insight_id",
    "request_id",
    "report_id",
    "rag_source_ids",
    "rag_sources",
    "insufficient_evidence",
    "clauses_count",
    "overall_status",
    "degraded",
    "requires_human_review",
}
_PUBLIC_RAG_REFERENCE_KEYS = {
    "project_id",
    "chunk_id",
    "source_type",
    "source_id",
    "content_id",
    "clause_id",
}


def _task_traceability(task: AITask) -> dict[str, Any]:
    """Return stable source IDs and a normalized status without exposing task internals."""
    inputs = task.input_payload if isinstance(task.input_payload, dict) else {}
    results = task.result_payload if isinstance(task.result_payload, dict) else {}
    public_result: dict[str, Any] = {
        key: results[key] for key in _PUBLIC_TASK_RESULT_KEYS if key in results
    }

    def first_id(*keys: str) -> str | None:
        for source in (results, inputs):
            for key in keys:
                value = source.get(key)
                if isinstance(value, str) and value:
                    return value
        return None

    source_asset_id = first_id("asset_id", "source_asset_id")
    contract_id = first_id("contract_id")
    content_id = first_id("content_id")
    verification_id = first_id("request_id", "verification_id")
    analysis_id = first_id("insight_id", "analysis_id")
    report_id = first_id("report_id")
    rag_source_ids = results.get("rag_source_ids", [])
    if not isinstance(rag_source_ids, list):
        rag_source_ids = []
    rag_source_ids = [value for value in rag_source_ids if isinstance(value, str)]
    raw_source_references = results.get("rag_sources", [])
    source_references = (
        [
            {
                key: value
                for key, value in reference.items()
                if key in _PUBLIC_RAG_REFERENCE_KEYS and (value is None or isinstance(value, str))
            }
            for reference in raw_source_references
            if isinstance(reference, dict)
        ]
        if isinstance(raw_source_references, list)
        else []
    )
    if "rag_source_ids" in public_result:
        public_result["rag_source_ids"] = rag_source_ids
    if "rag_sources" in public_result:
        public_result["rag_sources"] = source_references

    if task.status in {"failed", "cancelled", "canceled"}:
        workflow_status = "failed"
    elif task.status in {"pending", "queued"}:
        workflow_status = "pending"
    elif task.status in {"running", "processing"}:
        workflow_status = "processing"
    elif results.get("requires_human_review") is True:
        workflow_status = "requires_human_review"
    elif results.get("degraded") is True or task.status == "degraded":
        workflow_status = "degraded"
    elif task.status in {"completed", "complete", "succeeded"}:
        workflow_status = "completed"
    else:
        workflow_status = task.status

    source_ids = [
        value
        for value in (
            source_asset_id,
            contract_id,
            content_id,
            verification_id,
            analysis_id,
            report_id,
            *rag_source_ids,
            *(
                value
                for reference in source_references
                for value in (
                    reference.get("chunk_id"),
                    reference.get("source_id"),
                    reference.get("content_id"),
                    reference.get("clause_id"),
                )
                if isinstance(value, str)
            ),
        )
        if value is not None
    ]
    for source in (inputs, results):
        for key in (
            "source_media_ids",
            "contract_ids",
            "rights_verification_ids",
            "rights_verification_request_ids",
            "audience_analysis_ids",
            "rag_source_ids",
        ):
            values = source.get(key, [])
            if isinstance(values, list):
                source_ids.extend(value for value in values if isinstance(value, str))
    return {
        "workflow_status": workflow_status,
        "result_payload": public_result,
        "source_asset_id": source_asset_id,
        "contract_id": contract_id,
        "content_id": content_id,
        "verification_id": verification_id,
        "analysis_id": analysis_id,
        "report_id": report_id,
        "source_ids": list(dict.fromkeys(source_ids)),
        "source_references": source_references,
    }


@router.get(
    "/projects",
    response_model=PaginatedResponse[ProjectSummaryResponse],
    summary="List projects with clearance status and audience summary (FR-M6-01)",
)
async def list_projects(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> PaginatedResponse[ProjectSummaryResponse]:
    """List projects accessible to the current user with pagination (NFR-P-05)."""
    count_stmt = select(func.count(Project.id))
    list_stmt = select(Project)
    if current_user.role != "admin":
        count_stmt = count_stmt.where(Project.owner_id == current_user.id)
        list_stmt = list_stmt.where(Project.owner_id == current_user.id)

    total = (await session.execute(count_stmt)).scalar_one()
    projects = (
        (
            await session.execute(
                list_stmt.order_by(Project.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )

    items: list[ProjectSummaryResponse] = []
    for proj in projects:
        media_count = (
            await session.execute(
                select(func.count(MediaAsset.id)).where(MediaAsset.project_id == proj.id)
            )
        ).scalar_one()
        contract_count = (
            await session.execute(
                select(func.count(Contract.id)).where(Contract.project_id == proj.id)
            )
        ).scalar_one()

        clearance, open_flags = await project_clearance(session, proj.id)

        latest_insight = (
            await session.execute(
                select(AudienceInsightRecord)
                .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
                .where(PublishedContent.project_id == proj.id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        audience_summary: dict[str, Any] | None = None
        if latest_insight is not None:
            audience_summary = {
                "dataset_size": latest_insight.dataset_size,
                "sentiment_distribution": latest_insight.sentiment_distribution,
                "top_topics": latest_insight.topics[:3],
                "degraded": latest_insight.degraded,
            }

        # Include latest historical record if available
        latest_historical = (
            await session.execute(
                select(AudienceHistoricalRecord)
                .where(
                    AudienceHistoricalRecord.content_id.in_(
                        select(PublishedContent.id).where(PublishedContent.project_id == proj.id)
                    )
                )
                .order_by(AudienceHistoricalRecord.record_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        items.append(
            ProjectSummaryResponse(
                id=proj.id,
                name=proj.name,
                description=proj.description,
                owner_id=proj.owner_id,
                status=proj.status,
                created_at=proj.created_at,
                updated_at=proj.updated_at,
                media_count=media_count,
                contract_count=contract_count,
                open_flags_count=open_flags,
                clearance_status=clearance,
                audience_summary=audience_summary,
                latest_historical=(
                    {
                        "dataset_size": latest_historical.dataset_size,
                        "sentiment_distribution": latest_historical.sentiment_distribution,
                        "top_topics": latest_historical.topics[:3] if latest_historical else [],
                        "record_date": (
                            latest_historical.record_date.isoformat() if latest_historical else None
                        ),
                    }
                    if latest_historical
                    else None
                ),
            )
        )

    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project",
)
async def create_project(
    payload: ProjectCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectResponse:
    """Create a project owned by the authenticated user."""
    project = Project(
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        owner_id=current_user.id,
        status="active",
    )
    session.add(project)
    await session.flush()
    await record_audit_log(
        session,
        action="project.created",
        resource_type="project",
        resource_id=project.id,
        user_id=current_user.id,
        project_id=project.id,
        details={"name": project.name},
        request=request,
    )
    await session.commit()
    await session.refresh(project)
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.patch(
    "/projects/{project_id}",
    response_model=ProjectResponse,
    summary="Update a project's name and description",
)
async def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectResponse:
    """Update a project after ownership verification."""
    project = await verify_project_access(project_id, current_user, session)

    changed = False
    if payload.name is not None:
        project.name = payload.name.strip()
        changed = True
    if payload.description is not None:
        project.description = payload.description.strip() if payload.description else None
        changed = True

    if changed:
        await record_audit_log(
            session,
            action="project.updated",
            resource_type="project",
            resource_id=project.id,
            user_id=current_user.id,
            project_id=project.id,
            details={"updated_fields": list(payload.model_dump(exclude_unset=True).keys())},
            request=request,
        )

    await session.commit()
    await session.refresh(project)

    latest_insight = (
        await session.execute(
            select(AudienceInsightRecord)
            .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
            .where(PublishedContent.project_id == project.id)
            .order_by(AudienceInsightRecord.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    audience_summary: dict[str, Any] | None = None
    if latest_insight is not None:
        audience_summary = {
            "dataset_size": latest_insight.dataset_size,
            "sentiment_distribution": latest_insight.sentiment_distribution,
            "top_topics": latest_insight.topics[:3],
            "degraded": latest_insight.degraded,
        }

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        audience_summary=audience_summary,
    )


@router.get(
    "/projects/{project_id}",
    response_model=ProjectSummaryResponse,
    summary="Get project details and summary",
)
async def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectSummaryResponse:
    """Retrieve a single project after ownership verification."""
    project = await verify_project_access(project_id, current_user, session)
    return await _summary(project, session)


async def _summary(project: Project, session: AsyncSession) -> ProjectSummaryResponse:
    media_count = (
        await session.execute(
            select(func.count(MediaAsset.id)).where(MediaAsset.project_id == project.id)
        )
    ).scalar_one()
    contract_count = (
        await session.execute(
            select(func.count(Contract.id)).where(Contract.project_id == project.id)
        )
    ).scalar_one()
    clearance, open_flags = await project_clearance(session, project.id)
    latest_insight = (
        await session.execute(
            select(AudienceInsightRecord)
            .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
            .where(PublishedContent.project_id == project.id)
            .order_by(AudienceInsightRecord.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    audience_summary: dict[str, Any] | None = None
    if latest_insight is not None:
        audience_summary = {
            "dataset_size": latest_insight.dataset_size,
            "sentiment_distribution": latest_insight.sentiment_distribution,
            "top_topics": latest_insight.topics[:3],
            "degraded": latest_insight.degraded,
        }

    return ProjectSummaryResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        media_count=media_count,
        contract_count=contract_count,
        open_flags_count=open_flags,
        clearance_status=clearance,
        audience_summary=audience_summary,
    )


@router.get(
    "/projects/{project_id}/history",
    response_model=ProjectHistoryResponse,
    summary="Retrieve project analysis history (FR-M6-10)",
)
async def get_project_history(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectHistoryResponse:
    """Return historical tasks, verifications, audience insights, and reports."""
    await verify_project_access(project_id, current_user, session)

    tasks = (
        (
            await session.execute(
                select(AITask)
                .where(AITask.project_id == project_id)
                .order_by(AITask.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    ver_rows = (
        (
            await session.execute(
                select(VerificationResult)
                .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
                .where(VerificationRequest.project_id == project_id)
                .order_by(VerificationResult.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    ins_rows = (
        (
            await session.execute(
                select(AudienceInsightRecord)
                .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
                .where(PublishedContent.project_id == project_id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    rep_rows = (
        (
            await session.execute(
                select(Report)
                .where(Report.project_id == project_id)
                .order_by(Report.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )

    current = await current_requests(session, project_id)
    return ProjectHistoryResponse(
        project_id=project_id,
        tasks=[
            {
                "id": t.id,
                "task_type": t.task_type,
                "status": t.status,
                "progress": t.progress,
                "status_message": t.status_message,
                **_task_traceability(t),
                "created_at": t.created_at.isoformat(),
            }
            for t in tasks
        ],
        verifications=[
            {
                "id": v.id,
                "request_id": v.request_id,
                "overall_status": v.overall_status if v.request_id in current else "Historical",
                "provider": v.provider,
                "model": v.model,
                "degraded": v.degraded,
                "created_at": v.created_at.isoformat(),
            }
            for v in ver_rows
        ],
        audience_insights=[
            {
                "id": a.id,
                "content_id": a.content_id,
                "dataset_size": a.dataset_size,
                "sentiment_distribution": a.sentiment_distribution,
                "degraded": a.degraded,
                "created_at": a.created_at.isoformat(),
            }
            for a in ins_rows
        ],
        reports=[
            {
                "id": r.id,
                "title": r.title,
                "report_type": r.report_type,
                "format": r.format,
                "status": "completed",
                "task_id": (r.summary_json.get("traceability") or {}).get("task_id"),
                "source_media_ids": (r.summary_json.get("traceability") or {}).get(
                    "source_media_ids", []
                ),
                "contract_ids": (r.summary_json.get("traceability") or {}).get("contract_ids", []),
                "rights_verification_ids": (r.summary_json.get("traceability") or {}).get(
                    "rights_verification_ids", []
                ),
                "rights_verification_request_ids": (r.summary_json.get("traceability") or {}).get(
                    "rights_verification_request_ids", []
                ),
                "audience_analysis_ids": (r.summary_json.get("traceability") or {}).get(
                    "audience_analysis_ids", []
                ),
                "rag_source_ids": (r.summary_json.get("traceability") or {}).get(
                    "rag_source_ids", []
                ),
                "task_ids": (r.summary_json.get("traceability") or {}).get("task_ids", []),
                "created_at": r.created_at.isoformat(),
            }
            for r in rep_rows
        ],
    )


@router.get(
    "/tasks/{task_id}",
    response_model=TaskStatusResponse,
    summary="Poll background task status (NFR-P-04)",
)
async def get_task_status(
    task_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskStatusResponse:
    """Return durable task status after checking project ownership."""
    task = (await session.execute(select(AITask).where(AITask.id == task_id))).scalar_one_or_none()
    if task is None:
        raise NotFoundError(f"Task '{task_id}' not found.")
    proj = (
        await session.execute(select(Project).where(Project.id == task.project_id))
    ).scalar_one_or_none()
    if proj is not None and current_user.role != "admin" and proj.owner_id != current_user.id:
        raise ForbiddenError("You do not have permission to view this task.")
    traceability = _task_traceability(task)
    return TaskStatusResponse(
        id=task.id,
        project_id=task.project_id,
        task_type=task.task_type,
        status=task.status,
        progress=task.progress,
        status_message=task.status_message,
        **traceability,
        error_message=task.error_message,
        started_at=task.started_at,
        completed_at=task.completed_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


class ShareRecipient(BaseModel):
    email: EmailStr


class ReviewNote(BaseModel):
    note: str = Field(max_length=1000)


@router.get("/projects/{project_id}/shares")
async def reviewers(
    project_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
):
    await verify_project_access(project_id, user, session)
    rows = await session.execute(
        select(User.id, User.email, ProjectShare.note)
        .join(ProjectShare, ProjectShare.user_id == User.id)
        .where(ProjectShare.project_id == project_id)
    )
    return [dict(row) for row in rows.mappings()]


@router.post("/projects/{project_id}/shares")
async def share_summary(
    project_id: str,
    payload: ShareRecipient,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
):
    project = await verify_project_access(project_id, user, session)
    recipient = await session.scalar(
        select(User).where(
            User.email == payload.email.lower(),
            User.email_verified_at.is_not(None),
            User.is_active.is_(True),
            User.id != project.owner_id,
        )
    )
    if not recipient:
        raise NotFoundError("Eligible reviewer not found.")
    if not await session.get(ProjectShare, (project_id, recipient.id)):
        session.add(ProjectShare(project_id=project_id, user_id=recipient.id))
        await record_audit_log(
            session,
            action="summary.shared",
            resource_type="reviewer",
            resource_id=recipient.id,
            user_id=user.id,
            project_id=project_id,
        )
        await session.commit()
    return {"id": recipient.id}


@router.delete("/projects/{project_id}/shares/{recipient_id}")
async def revoke_summary(
    project_id: str,
    recipient_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
):
    await verify_project_access(project_id, user, session)
    share = await session.get(ProjectShare, (project_id, recipient_id))
    if share:
        await session.delete(share)
        await record_audit_log(
            session,
            action="summary.revoked",
            resource_type="reviewer",
            resource_id=recipient_id,
            user_id=user.id,
            project_id=project_id,
        )
        await session.commit()
    return {"revoked": True}


@router.get("/shared-summaries")
async def shared_summaries(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session)
):
    rows = await session.execute(
        select(Project, ProjectShare.note)
        .join(ProjectShare, ProjectShare.project_id == Project.id)
        .where(ProjectShare.user_id == user.id)
    )
    summaries = []
    for project, note in rows:
        summary = await _summary(project, session)
        summaries.append(
            dict(
                id=project.id,
                name=project.name,
                note=note,
                clearance=summary.clearance_status,
                flags=summary.open_flags_count,
                sentiment=(summary.audience_summary or {}).get("sentiment_distribution"),
            )
        )
    return summaries


@router.put("/shared-summaries/{project_id}")
async def save_note(
    project_id: str,
    payload: ReviewNote,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
):
    share = await session.get(ProjectShare, (project_id, user.id), with_for_update=True)
    if not share:
        raise NotFoundError("Summary unavailable.")
    share.note = payload.note.strip()
    await record_audit_log(
        session,
        action="summary.reviewed",
        resource_type="project",
        user_id=user.id,
        project_id=project_id,
    )
    await session.commit()
    return {"saved": True}
