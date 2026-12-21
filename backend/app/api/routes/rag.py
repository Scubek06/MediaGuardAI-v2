"""Module 5 routes: Knowledge Base indexing, hybrid retrieval, and grounded RAG chat."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.insight_rag import InsightRecommendationAgent, RAGAnswerGenerationError
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableAppError, ValidationAppError
from app.core.gateway.models import AllProvidersExhaustedError
from app.core.gateway.router import LLMGateway
from app.core.logging import request_id_ctx_var
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import AIAgentLog, AITask, KBChunk, Project, Recommendation, User
from app.rag.indexer import KBIndexingError, KnowledgeBaseIndexer
from app.rag.retriever import HybridRetriever
from app.schemas.audience_rag_reports import KBIndexRequest, RagChatRequest, RagChatResponse
from app.services.release_status import current_evidence

router = APIRouter(tags=["Module 5: Knowledge Base & RAG"])
logger = logging.getLogger(__name__)
_RAG_RETRIEVAL_TIMEOUT_SECONDS = 30.0
_RAG_GENERATION_TIMEOUT_SECONDS = 45.0


def _is_projects_listing_query(query: str) -> bool:
    normalized = re.sub(r"[^a-z0-9\s]+", " ", query.casefold())
    normalized = " ".join(normalized.split())
    patterns = (
        r"\bwhat projects (?:exist|are there|are available|do (?:i|we) have)\b",
        r"\bwhat (?:are|is) (?:my|our) projects\b",
        r"\blist (?:my |our |all |accessible )?projects\b",
        r"\bshow (?:me )?(?:my |our |all |accessible )?projects\b",
        r"\bwhich projects (?:exist|are available|do (?:i|we) have)\b",
    )
    return any(re.search(pattern, normalized) for pattern in patterns)


def _serialize_cited_source(project_id: str, source: dict[str, Any]) -> dict[str, Any]:
    metadata = source.get("metadata_json")
    metadata = metadata if isinstance(metadata, dict) else {}
    return {
        **source,
        "project_id": project_id,
        "source_reference": {
            "project_id": project_id,
            "chunk_id": source.get("chunk_id"),
            "source_type": source.get("source_type"),
            "source_id": source.get("source_id"),
            "content_id": source.get("content_id"),
            "clause_id": metadata.get("clause_id"),
        },
    }


@router.post(
    "/kb/index",
    status_code=status.HTTP_201_CREATED,
    summary="Chunk and embed text into project pgvector KB using pinned BGE-M3",
)
async def index_kb_source(
    payload: KBIndexRequest,
    current_user: User = Depends(get_current_user),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    await verify_project_access(payload.project_id, current_user, session)
    if payload.source_type in {"contract_clause", "rights_verification"}:
        raise ValidationAppError("Rights evidence is indexed only from reviewed project records.")
    try:
        chunks = await KnowledgeBaseIndexer(gateway).index_source(
            session,
            project_id=payload.project_id,
            source_type=payload.source_type,
            source_id=payload.source_id,
            content_id=payload.content_id,
            document_type=payload.document_type,
            text=payload.text,
            confidential=payload.confidential,
        )
    except KBIndexingError as exc:
        raise ServiceUnavailableAppError(str(exc)) from exc
    await session.commit()
    return {
        "indexed_chunks": len(chunks),
        "embedding_model": chunks[0].embedding_model if chunks else None,
        "embedding_host": chunks[0].embedding_host if chunks else None,
    }


@router.get(
    "/kb/chunks",
    summary="Inspect indexed knowledge base chunks and embedding metadata (FR-M5-02)",
)
async def list_kb_chunks(
    project_id: str = Query(...),
    source_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    project = await verify_project_access(project_id, current_user, session)
    allow_confidential = current_user.role == "admin" or project.owner_id == current_user.id
    stmt = select(KBChunk).where(await current_evidence(session, project_id))
    if not allow_confidential:
        stmt = stmt.where(KBChunk.confidential.is_(False))
    if source_type:
        stmt = stmt.where(KBChunk.source_type == source_type)
    rows = (
        (await session.execute(stmt.order_by(KBChunk.created_at.desc()).limit(100))).scalars().all()
    )
    return [
        {
            "id": r.id,
            "source_type": r.source_type,
            "source_id": r.source_id,
            "content_id": r.content_id,
            "document_type": r.document_type,
            "confidential": r.confidential,
            "metadata_json": r.metadata_json,
            "source_title": r.metadata_json.get("contract_title"),
            "source_filename": r.metadata_json.get("contract_filename"),
            "clause_id": r.metadata_json.get("clause_id"),
            "page_number": r.metadata_json.get("page_number"),
            "text_span": r.metadata_json.get("text_span"),
            "review_status": r.metadata_json.get("review_status"),
            "chunk_index": r.chunk_index,
            "text": r.text,
            "embedding_model": r.embedding_model,
            "embedding_host": r.embedding_host,
            "embedded_at": r.embedded_at.isoformat(),
        }
        for r in rows
    ]


@router.get(
    "/recommendations",
    summary="List evidence-grounded recommendations for a project",
)
async def list_recommendations(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(Recommendation)
                .where(Recommendation.project_id == project_id)
                .order_by(Recommendation.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    allowed = set(
        await session.scalars(
            select(KBChunk.id).where(
                await current_evidence(session, project_id),
                KBChunk.id.in_([cid for row in rows for cid in row.supporting_evidence_ids]),
            )
        )
    )
    rows = [
        r
        for r in rows
        if r.supporting_evidence_ids
        and set(r.supporting_evidence_ids) <= allowed
        and not r.insufficient_evidence
    ]
    return [
        {
            "recommendation_id": r.id,
            "text": r.text,
            "supporting_evidence_ids": r.supporting_evidence_ids,
            "retrieval_scores": r.retrieval_scores,
            "insufficient_evidence": r.insufficient_evidence,
            "provider": r.provider,
            "model": r.model,
            "degraded": r.degraded,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post(
    "/ai/chat",
    response_model=RagChatResponse,
    summary="Answer user question via hybrid RAG with verified DB source citations (FR-M6-09)",
)
async def ai_rag_chat(
    payload: RagChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> RagChatResponse:
    project = await verify_project_access(payload.project_id, current_user, session)
    allow_confidential = current_user.role == "admin" or project.owner_id == current_user.id

    task = AITask(
        project_id=payload.project_id,
        task_type="rag_chat",
        status="running",
        progress=20,
        status_message="Retrieving evidence from pgvector KB",
        input_payload={"query": payload.query},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    if _is_projects_listing_query(payload.query):
        project_stmt = select(Project)
        count_stmt = select(Project.id)
        if current_user.role != "admin":
            project_stmt = project_stmt.where(Project.owner_id == current_user.id)
            count_stmt = count_stmt.where(Project.owner_id == current_user.id)
        total = len((await session.execute(count_stmt)).scalars().all())
        accessible_projects = (
            (await session.execute(project_stmt.order_by(Project.created_at.desc()).limit(100)))
            .scalars()
            .all()
        )
        if not accessible_projects:
            answer = "No projects are currently available to this account."
        else:
            project_lines = [f"- {row.name}" for row in accessible_projects]
            prefix = (
                f"Showing the first {len(accessible_projects)} of {total} accessible projects:\n"
                if total > len(accessible_projects)
                else f"Accessible projects ({total}):\n"
            )
            answer = prefix + "\n".join(project_lines)

        task.status = "completed"
        task.progress = 100
        task.status_message = "Authorized project list returned"
        task.completed_at = datetime.now(UTC)
        task.result_payload = {"answer_source": "authorized_project_list"}
        session.add(
            AIAgentLog(
                task_id=task.id,
                agent_name="InsightRecommendationAgent",
                action="ai_chat",
                status="completed",
                provider="local",
                model="authorized-project-list",
                host="database",
                degraded=False,
                input_ref=payload.project_id,
                output_ref=task.id,
            )
        )
        await record_audit_log(
            session,
            action="ai.chat",
            resource_type="project",
            resource_id=payload.project_id,
            user_id=current_user.id,
            project_id=payload.project_id,
            details={
                "answer_source": "authorized_project_list",
                "accessible_project_count": total,
            },
            request=request,
        )
        await session.commit()
        return RagChatResponse(
            project_id=payload.project_id,
            query=payload.query,
            answer=answer,
            insufficient_evidence=False,
            answer_source="authorized_project_list",
            cited_sources=[],
            recommendations=[],
            retrieval_audit={"source": "authorized_project_data", "project_count": total},
            generation_audit={
                "provider": "local",
                "model": "authorized-project-list",
                "host": "database",
                "degraded": False,
                "confidential_evidence_used": False,
            },
        )

    retriever = HybridRetriever(gateway)
    try:
        chunks, retrieval_audit = await asyncio.wait_for(
            retriever.retrieve(
                session,
                project_id=payload.project_id,
                query=payload.query,
                top_k=payload.top_k,
                source_type=payload.source_type,
                content_id=payload.content_id,
                document_type=payload.document_type,
                confidential=payload.confidential,
                allow_confidential=allow_confidential,
            ),
            timeout=_RAG_RETRIEVAL_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        logger.warning(
            "RAG retrieval timed out request_id=%s project_id=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
        )
        raise ServiceUnavailableAppError(
            "Knowledge Base retrieval timed out. Check the embedding provider and retry.",
            details={"stage": "retrieval", "reason": "timeout", "retryable": True},
        ) from exc
    except AllProvidersExhaustedError as exc:
        logger.warning(
            "RAG embedding provider unavailable request_id=%s project_id=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
        )
        raise ServiceUnavailableAppError(
            "No configured embedding provider is available for indexed evidence.",
            details={"stage": "retrieval", "reason": "provider_unavailable"},
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception(
            "RAG vector retrieval database failure request_id=%s project_id=%s exception_type=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
            type(exc).__name__,
        )
        raise ServiceUnavailableAppError(
            "Knowledge Base storage is temporarily unavailable.",
            details={"stage": "retrieval", "reason": "database_unavailable"},
        ) from exc
    except (KeyError, TypeError, ValueError) as exc:
        logger.exception(
            "RAG retrieval returned invalid data request_id=%s project_id=%s exception_type=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
            type(exc).__name__,
        )
        raise ServiceUnavailableAppError(
            "The embedding provider returned invalid retrieval data.",
            details={"stage": "retrieval", "reason": "invalid_provider_response"},
        ) from exc

    contains_confidential_evidence = any(chunk.confidential for chunk in chunks)
    generation_confidential = payload.confidential or contains_confidential_evidence
    agent = InsightRecommendationAgent(gateway=gateway, settings=settings)
    try:
        state = await asyncio.wait_for(
            agent.run(
                task_id=task.id,
                project_id=payload.project_id,
                query=payload.query,
                chunks=chunks,
                confidential=generation_confidential,
            ),
            timeout=_RAG_GENERATION_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        logger.warning(
            "RAG answer generation timed out request_id=%s project_id=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
        )
        raise ServiceUnavailableAppError(
            "The language model timed out. Retry or select a local provider.",
            details={"stage": "generation", "reason": "timeout", "retryable": True},
        ) from exc
    except RAGAnswerGenerationError as exc:
        logger.warning(
            "RAG answer generation failed request_id=%s project_id=%s exception_type=%s",
            request_id_ctx_var.get("-"),
            payload.project_id,
            type(exc.__cause__).__name__ if exc.__cause__ else type(exc).__name__,
        )
        raise ServiceUnavailableAppError(
            "No grounded answer was generated. Check provider configuration and retry.",
            details={"stage": "generation", "reason": "provider_or_response_failure"},
        ) from exc

    recs = list(state.get("recommendations", []))
    for r in recs:
        session.add(
            Recommendation(
                project_id=payload.project_id,
                text=str(r["text"]),
                supporting_evidence_ids=list(r.get("supporting_evidence_ids", [])),
                retrieval_scores=list(r.get("retrieval_scores", [])),
                insufficient_evidence=bool(r.get("insufficient_evidence", False)),
                provider=str(state.get("provider", "local")),
                model=str(state.get("model", "rag")),
                host=str(state.get("host", "localhost")),
                degraded=bool(state.get("degraded", False)),
            )
        )

    task.status = "completed"
    task.progress = 100
    task.status_message = "RAG answer generated"
    task.completed_at = datetime.now(UTC)
    cited_sources = [
        _serialize_cited_source(payload.project_id, source)
        for source in state.get("cited_sources", [])
    ]
    task.result_payload = {
        "insufficient_evidence": state.get("insufficient_evidence", False),
        "rag_source_ids": [str(source["chunk_id"]) for source in cited_sources],
        "rag_sources": [source["source_reference"] for source in cited_sources],
        "degraded": bool(state.get("degraded", False)),
    }

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="InsightRecommendationAgent",
            action="ai_chat",
            status="completed",
            provider=str(state.get("provider", "local")),
            model=str(state.get("model", "rag")),
            host=str(state.get("host", "localhost")),
            degraded=bool(state.get("degraded", False)),
            input_ref=payload.project_id,
            output_ref=task.id,
            fallback_events=list(state.get("fallback_events", [])),
        )
    )
    await record_audit_log(
        session,
        action="ai.chat",
        resource_type="project",
        resource_id=payload.project_id,
        user_id=current_user.id,
        project_id=payload.project_id,
        details={"cited_count": len(state.get("cited_sources", []))},
        request=request,
    )
    await session.commit()

    return RagChatResponse(
        project_id=payload.project_id,
        query=payload.query,
        answer=str(state.get("answer", "")),
        insufficient_evidence=bool(state.get("insufficient_evidence", False)),
        cited_sources=cited_sources,
        recommendations=recs,
        retrieval_audit=retrieval_audit,
        generation_audit={
            "provider": state.get("provider", "local"),
            "model": state.get("model", "rag"),
            "host": state.get("host", "localhost"),
            "degraded": state.get("degraded", False),
            "fallback_events": state.get("fallback_events", []),
            "confidential_evidence_used": contains_confidential_evidence,
        },
    )
