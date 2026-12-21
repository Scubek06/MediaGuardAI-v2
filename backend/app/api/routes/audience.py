"""Module 4 routes: YouTube/CSV/JSON audience ingestion & multilingual hybrid sentiment."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from ai_engine.document_processing.audience_nlp import parse_uploaded_comments
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.audience import AudienceIntelligenceAgent, AudienceSummaryGenerationError
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    NotFoundError,
    ServiceUnavailableAppError,
    ValidationAppError,
)
from app.core.gateway.models import AllProvidersExhaustedError
from app.core.gateway.router import LLMGateway
from app.core.logging import request_id_ctx_var
from app.core.security import (
    get_current_user,
    record_audit_log,
    require_roles,
    verify_project_access,
)
from app.db.session import get_db_session
from app.models.entities import (
    AIAgentLog,
    AITask,
    AudienceComment,
    AudienceHistoricalRecord,
    AudienceInsightRecord,
    EngagementMetric,
    MediaAsset,
    PublishedContent,
    User,
)
from app.rag.indexer import KBIndexingError, KnowledgeBaseIndexer
from app.schemas.audience_rag_reports import AudienceAnalyzeJsonRequest, AudienceInsightResponse

router = APIRouter(tags=["Module 4: Audience Intelligence"])
logger = logging.getLogger(__name__)

_SENTIMENTS = ("positive", "neutral", "negative")
OverallSentiment = Literal["Positive", "Negative", "Neutral", "Mixed"]
_YOUTUBE_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{11}")


def _sentiment_metrics(
    counts: Counter[str],
) -> tuple[dict[str, int], dict[str, float], OverallSentiment]:
    sentiment_counts = {label: int(counts.get(label, 0)) for label in _SENTIMENTS}
    total = sum(sentiment_counts.values())
    if total:
        basis_points: dict[str, int] = {}
        remainders: list[tuple[int, int, str]] = []
        for order, (label, count) in enumerate(sentiment_counts.items()):
            points, remainder = divmod(count * 10_000, total)
            basis_points[label] = points
            remainders.append((remainder, order, label))
        for _, _, label in sorted(remainders, key=lambda item: (-item[0], item[1]))[
            : 10_000 - sum(basis_points.values())
        ]:
            basis_points[label] += 1
        percentages = {label: points / 100 for label, points in basis_points.items()}
    else:
        percentages = {label: 0.0 for label in _SENTIMENTS}
    if not total:
        overall: OverallSentiment = "Neutral"
    else:
        highest = max(sentiment_counts.values())
        leaders = [label for label, count in sentiment_counts.items() if count == highest]
        if len(leaders) != 1:
            overall = "Mixed"
        elif leaders[0] == "positive":
            overall = "Positive"
        elif leaders[0] == "negative":
            overall = "Negative"
        else:
            overall = "Neutral"
    return sentiment_counts, percentages, overall


def _validate_inline_comments(comments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    validated: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []
    for index, comment in enumerate(comments):
        prefix = f"comments[{index}]"
        text = comment.get("text", comment.get("comment", comment.get("body")))
        if not isinstance(text, str) or not text.strip():
            issues.append({"loc": f"{prefix}.text", "msg": "A non-empty comment text is required."})
            continue
        cleaned_text = " ".join(text.split())
        if len(cleaned_text) > 10_000:
            issues.append(
                {"loc": f"{prefix}.text", "msg": "Comment text must be at most 10000 characters."}
            )
            continue

        raw_id = comment.get("id", comment.get("comment_id"))
        if raw_id is not None and not isinstance(raw_id, (str, int)):
            issues.append({"loc": f"{prefix}.id", "msg": "Comment id must be a string or integer."})
            continue
        comment_id = str(raw_id).strip() if raw_id is not None else ""
        if len(comment_id) > 255:
            issues.append(
                {"loc": f"{prefix}.id", "msg": "Comment id must be at most 255 characters."}
            )
            continue

        raw_likes = comment.get("likes", comment.get("like_count", 0))
        if isinstance(raw_likes, bool):
            issues.append(
                {"loc": f"{prefix}.likes", "msg": "Likes must be a non-negative integer."}
            )
            continue
        try:
            likes = int(raw_likes or 0)
        except (TypeError, ValueError, OverflowError):
            issues.append(
                {"loc": f"{prefix}.likes", "msg": "Likes must be a non-negative integer."}
            )
            continue
        if (
            likes < 0
            or likes > 2_147_483_647
            or (isinstance(raw_likes, float) and not raw_likes.is_integer())
        ):
            issues.append(
                {"loc": f"{prefix}.likes", "msg": "Likes must be a non-negative integer."}
            )
            continue

        timestamp = comment.get("timestamp", comment.get("published_at"))
        if timestamp is not None:
            if not isinstance(timestamp, str) or not timestamp.strip():
                issues.append(
                    {
                        "loc": f"{prefix}.timestamp",
                        "msg": "Timestamp must be an ISO date/time string.",
                    }
                )
                continue
            try:
                datetime.fromisoformat(timestamp.strip().replace("Z", "+00:00"))
            except ValueError:
                issues.append(
                    {
                        "loc": f"{prefix}.timestamp",
                        "msg": "Timestamp must be an ISO date/time string.",
                    }
                )
                continue

        author = comment.get("author")
        if author is not None and (not isinstance(author, str) or len(author) > 512):
            issues.append(
                {
                    "loc": f"{prefix}.author",
                    "msg": "Author must be a string of at most 512 characters.",
                }
            )
            continue

        validated.append(
            {
                "id": comment_id or None,
                "text": cleaned_text,
                "timestamp": timestamp,
                "likes": likes,
                "author": author,
            }
        )

    if issues:
        raise ValidationAppError("Inline comments failed validation.", details=issues)
    if not validated:
        raise ValidationAppError("Provide at least one non-empty inline comment.")
    return validated


def _extract_youtube_id(url_or_id: str) -> str:
    cleaned = url_or_id.strip()
    if _YOUTUBE_ID_PATTERN.fullmatch(cleaned):
        return cleaned
    candidate = cleaned if "://" in cleaned else f"//{cleaned}"
    parsed = urlsplit(candidate)
    host = (parsed.hostname or "").casefold().rstrip(".")
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if (
        parsed.scheme and parsed.scheme.casefold() not in {"http", "https"}
    ) or host not in allowed_hosts:
        raise ValidationAppError("Enter a valid YouTube video URL or 11-character video ID.")

    video_id = ""
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/", 1)[0]
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    else:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) == 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            video_id = parts[1]
    if _YOUTUBE_ID_PATTERN.fullmatch(video_id):
        return video_id
    raise ValidationAppError("Enter a valid YouTube video URL or 11-character video ID.")


def _youtube_provider_error(exc: Exception, video_id: str) -> AppError:
    reasons = (
        exc.details.get("reasons", [])
        if isinstance(exc, AllProvidersExhaustedError) and isinstance(exc.details, dict)
        else []
    )
    reason_text = " ".join(str(reason) for reason in reasons).casefold()
    common = {"provider": "youtube", "video_id": video_id}
    if "quota" in reason_text:
        return AppError(
            "YouTube API quota is exhausted. Try again after quota reset or use a CSV/JSON export.",
            error_code="YOUTUBE_QUOTA_EXCEEDED",
            status_code=429,
            details=common,
        )
    if "comments are disabled" in reason_text:
        return AppError(
            "Comments are disabled for this video.",
            error_code="YOUTUBE_COMMENTS_DISABLED",
            status_code=422,
            details=common,
        )
    if "api key is invalid" in reason_text or "not configured" in reason_text:
        return AppError(
            "YouTube API configuration is invalid or incomplete. "
            "Check the YouTube Data API v3 key and enable the API.",
            error_code="YOUTUBE_CONFIGURATION_ERROR",
            status_code=503,
            details=common,
        )
    if "not found or is private" in reason_text:
        return AppError(
            "This video is unavailable or private.",
            error_code="YOUTUBE_VIDEO_UNAVAILABLE",
            status_code=404,
            details=common,
        )
    if "timed out" in reason_text or "time budget" in reason_text:
        return AppError(
            "YouTube comment retrieval timed out. "
            "Retry with fewer comments or use a CSV/JSON export.",
            error_code="YOUTUBE_TIMEOUT",
            status_code=504,
            details=common,
        )
    return AppError(
        "YouTube comments could not be retrieved. Check video visibility and try again.",
        error_code="YOUTUBE_UNAVAILABLE",
        status_code=503,
        details=common,
    )


async def _serialize_audience(
    session: AsyncSession,
    content: PublishedContent,
    insight: AudienceInsightRecord,
) -> AudienceInsightResponse:
    sentiment_rows = (
        await session.execute(
            select(
                AudienceComment.sentiment, AudienceComment.is_spam, AudienceComment.is_duplicate
            ).where(AudienceComment.content_id == content.id)
        )
    ).all()
    counts = Counter(
        str(sentiment)
        for sentiment, is_spam, is_duplicate in sentiment_rows
        if not is_spam and not is_duplicate and sentiment in _SENTIMENTS
    )
    sentiment_counts, sentiment_percentages, overall_sentiment = _sentiment_metrics(counts)

    comments = (
        (
            await session.execute(
                select(AudienceComment)
                .where(AudienceComment.content_id == content.id)
                .order_by(AudienceComment.likes.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    stored_report = (content.metadata_json or {}).get("audience_report", {})
    if not isinstance(stored_report, dict):
        stored_report = {}
    retrieved_comment_count = (
        await session.execute(
            select(EngagementMetric.comments_count)
            .where(EngagementMetric.content_id == content.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return AudienceInsightResponse(
        content_id=content.id,
        asset_id=content.asset_id,
        engagement=(content.metadata_json or {}).get("engagement"),
        insight_id=insight.id,
        project_id=content.project_id,
        platform=content.platform,
        external_content_id=content.external_content_id,
        title=content.title,
        source=insight.source,
        period=insight.period,
        dataset_size=sum(sentiment_counts.values()),
        total_comments=sum(sentiment_counts.values()),
        retrieved_comment_count=int(retrieved_comment_count or 0),
        sentiment_distribution=sentiment_percentages,
        sentiment_counts=sentiment_counts,
        sentiment_percentages=sentiment_percentages,
        positive_count=sentiment_counts["positive"],
        neutral_count=sentiment_counts["neutral"],
        negative_count=sentiment_counts["negative"],
        positive_percentage=sentiment_percentages["positive"],
        neutral_percentage=sentiment_percentages["neutral"],
        negative_percentage=sentiment_percentages["negative"],
        overall_sentiment=overall_sentiment,
        topics=insight.topics,
        positive_themes=list(stored_report.get("positive_themes", [])),
        negative_themes=list(stored_report.get("negative_themes", [])),
        trending_topics=list(stored_report.get("trending_topics", insight.topics)),
        common_questions=list(stored_report.get("common_questions", [])),
        audience_interests=list(stored_report.get("audience_interests", [])),
        recommendations=list(stored_report.get("recommendations", insight.suggestions)),
        aspects=insight.aspects,
        trend=insight.trend,
        complaints=insight.complaints,
        suggestions=insight.suggestions,
        sample_comment_ids=insight.sample_comment_ids,
        language_mix=insight.language_mix,
        summary=insight.summary,
        limitations=insight.limitations,
        comments_preview=[
            {
                "id": c.external_comment_id,
                "text": c.text,
                "language": c.language,
                "sentiment": c.sentiment,
                "sentiment_score": c.sentiment_score,
                "likes": c.likes,
                "is_spam": c.is_spam,
                "is_duplicate": c.is_duplicate,
                "source": c.source,
            }
            for c in comments
        ],
        audit={
            "provider": insight.provider,
            "model": insight.model,
            "host": insight.host,
            "degraded": insight.degraded,
            "fallback_events": insight.fallback_events,
        },
        created_at=insight.created_at,
    )


@router.post(
    "/audience/analyze",
    response_model=AudienceInsightResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest YouTube comments or CSV/JSON upload and run multilingual analysis",
)
async def analyze_audience(
    request: Request,
    project_id: str | None = Form(default=None),
    title: str | None = Form(default=None),
    source: str | None = Form(default=None),
    youtube_url_or_id: str | None = Form(default=None),
    asset_id: str | None = Form(default=None),
    period: str = Form(default="recent"),
    max_results: int = Form(default=100),
    file: UploadFile | None = File(default=None),
    current_user: User = Depends(require_roles("audience_analyst", "producer")),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> AudienceInsightResponse:
    """Supports both multipart CSV/JSON upload and application/json YouTube/inline requests."""
    comments_inline: list[dict[str, Any]] = []
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
        except ValueError as exc:
            raise ValidationAppError("Request body must contain valid JSON.") from exc
        if not isinstance(body, dict):
            raise ValidationAppError("Request body must be a JSON object.")
        try:
            payload = AudienceAnalyzeJsonRequest.model_validate(body)
        except ValidationError as exc:
            errors = [
                {
                    "loc": ".".join(str(part) for part in error["loc"]),
                    "msg": error["msg"],
                }
                for error in exc.errors()
            ]
            raise ValidationAppError("Invalid audience analysis request.", details=errors) from exc
        project_id = payload.project_id.strip()
        title = payload.title
        source = body.get("source") or (
            "inline"
            if "comments" in body and payload.comments and not payload.youtube_url_or_id
            else "youtube"
        )
        youtube_url_or_id = payload.youtube_url_or_id
        asset_id = payload.asset_id
        period = payload.period
        max_results = payload.max_results
        comments_inline = payload.comments
        if "comments" in body and not comments_inline and not youtube_url_or_id:
            raise ValidationAppError("Provide at least one non-empty inline comment.")
        if comments_inline:
            comments_inline = _validate_inline_comments(comments_inline)

    if not project_id:
        raise ValidationAppError("project_id is required.")
    await verify_project_access(project_id, current_user, session)

    if asset_id:
        asset = await session.get(MediaAsset, asset_id)
        if not asset or asset.project_id != project_id:
            raise ValidationAppError("Select media belonging to this project.")
    resolved_source = (source or ("csv" if file else "youtube")).lower()
    raw_comments: list[dict[str, Any]] = []
    platform = resolved_source
    ext_id = f"upload-{uuid.uuid4().hex[:8]}"
    source_url = None
    eng_views: int | None = None
    eng_likes: int | None = None

    if file is not None:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise ValidationAppError("Uploaded audience comment file is empty.")
        fname = file.filename or "comments.csv"
        try:
            raw_comments = parse_uploaded_comments(
                raw_bytes, filename=fname, content_id=ext_id, source=resolved_source
            )
        except (ValueError, UnicodeError) as exc:
            raise ValidationAppError(
                "The uploaded CSV/JSON file is invalid. Check its format and comment fields."
            ) from exc
        platform = "csv" if fname.lower().endswith(".csv") else "json"
        resolved_source = platform
        title = title or fname
    elif comments_inline:
        raw_comments = comments_inline
        platform = resolved_source
        title = title or "Inline Audience Dataset"
    elif youtube_url_or_id:
        video_id = _extract_youtube_id(youtube_url_or_id)
        ext_id = video_id
        platform = "youtube"
        resolved_source = "youtube"
        source_url = f"https://www.youtube.com/watch?v={video_id}"
        if not settings.youtube_api_key.strip():
            raise AppError(
                "YouTube comment import is not configured. Set YOUTUBE_API_KEY on the backend.",
                error_code="YOUTUBE_NOT_CONFIGURED",
                status_code=503,
                details={"provider": "youtube"},
            )
        comments_result, metadata_result = await asyncio.gather(
            gateway.fetch_youtube(video_id=video_id, action="comments", max_results=max_results),
            gateway.fetch_youtube(video_id=video_id, action="metadata"),
            return_exceptions=True,
        )
        if isinstance(comments_result, Exception):
            translated = _youtube_provider_error(comments_result, video_id)
            logger.warning(
                "YouTube comment retrieval failed request_id=%s video_id=%s error_code=%s",
                request_id_ctx_var.get("-"),
                video_id,
                translated.error_code,
            )
            raise translated from comments_result
        raw_comments = list(comments_result.data.get("comments", []))
        if isinstance(metadata_result, Exception):
            logger.warning(
                "YouTube metadata unavailable request_id=%s video_id=%s exception_type=%s",
                request_id_ctx_var.get("-"),
                video_id,
                type(metadata_result).__name__,
            )
        else:
            snip = metadata_result.data.get("snippet", {})
            stats = metadata_result.data.get("statistics", {})
            if isinstance(snip, dict):
                title = title or snip.get("title") or f"YouTube {video_id}"
            if isinstance(stats, dict):
                try:
                    if stats.get("viewCount") is not None:
                        eng_views = max(0, int(stats["viewCount"]))
                    if stats.get("likeCount") is not None:
                        eng_likes = max(0, int(stats["likeCount"]))
                except (TypeError, ValueError, OverflowError):
                    logger.warning(
                        "YouTube engagement metadata was malformed request_id=%s video_id=%s",
                        request_id_ctx_var.get("-"),
                        video_id,
                    )
        title = title or f"YouTube {video_id}"
    else:
        raise ValidationAppError(
            "Provide a CSV/JSON file upload, inline comments, or a YouTube URL/video ID."
        )

    content = PublishedContent(
        project_id=project_id,
        asset_id=asset_id,
        platform=platform,
        external_content_id=ext_id,
        title=title,
        source_url=source_url,
    )
    session.add(content)
    await session.flush()

    session.add(
        EngagementMetric(
            content_id=content.id,
            views=eng_views or 0,
            likes=eng_likes or 0,
            comments_count=len(raw_comments),
            shares=0,
        )
    )

    task = AITask(
        project_id=project_id,
        task_type="audience_analysis",
        status="running",
        progress=20,
        status_message="Running multilingual sentiment & topic extraction",
        input_payload={"content_id": content.id, "raw_count": len(raw_comments)},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    agent = AudienceIntelligenceAgent(gateway=gateway, settings=settings)
    try:
        state = await asyncio.wait_for(
            agent.run(
                task_id=task.id,
                content_id=content.id,
                source=resolved_source,
                period=period,
                raw_comments=raw_comments,
            ),
            timeout=60.0,
        )
    except TimeoutError as exc:
        logger.warning(
            "Audience analysis timed out request_id=%s project_id=%s",
            request_id_ctx_var.get("-"),
            project_id,
        )
        raise ServiceUnavailableAppError(
            "Audience analysis timed out before it could finish. "
            "Retry with fewer comments or use CSV/JSON import.",
            details={"stage": "analysis", "retryable": True},
        ) from exc
    except AudienceSummaryGenerationError as exc:
        raise ServiceUnavailableAppError(
            "Audience narrative generation failed; no analysis was saved.",
            details={"stage": "narrative_generation", "analysis_saved": False},
        ) from exc

    persisted_sentiments: Counter[str] = Counter()
    for c in state.get("normalized_comments", []):
        sentiment = str(c["sentiment"])
        is_spam = bool(c["is_spam"])
        is_duplicate = bool(c["is_duplicate"])
        if not is_spam and not is_duplicate and sentiment in _SENTIMENTS:
            persisted_sentiments[sentiment] += 1
        session.add(
            AudienceComment(
                content_id=content.id,
                external_comment_id=str(c["external_comment_id"]),
                author_hash=c.get("author_hash"),
                text=str(c["text"]),
                language=str(c["language"]),
                sentiment=sentiment,
                sentiment_score=float(c["sentiment_score"]),
                likes=int(c["likes"]),
                is_spam=is_spam,
                is_duplicate=is_duplicate,
                source=str(c["source"]),
                commented_at=datetime.fromisoformat(str(c["timestamp"])),
            )
        )

    sentiment_counts, sentiment_percentages, _ = _sentiment_metrics(persisted_sentiments)
    insight = AudienceInsightRecord(
        content_id=content.id,
        source=resolved_source,
        period=period,
        dataset_size=sum(sentiment_counts.values()),
        sentiment_distribution=sentiment_percentages,
        topics=list(state.get("topics", [])),
        aspects=list(state.get("aspects", [])),
        trend=list(state.get("trend", [])),
        complaints=list(state.get("complaints", [])),
        suggestions=list(state.get("suggestions", [])),
        sample_comment_ids=list(state.get("sample_comment_ids", [])),
        language_mix=dict(state.get("language_mix", {})),
        summary=state.get("summary"),
        limitations=state.get("limitations"),
        provider=str(state.get("provider", "local")),
        model=str(state.get("model", "xlm-r-local")),
        host=str(state.get("host", "localhost")),
        degraded=bool(state.get("degraded", False)),
        fallback_events=list(state.get("fallback_events", [])),
    )
    valid = [
        c
        for c in state.get("normalized_comments", [])
        if not c["is_spam"] and not c["is_duplicate"]
    ]
    engagement = {
        "video_views": eng_views,
        "video_likes": eng_likes,
        "comment_likes": sum(int(c["likes"]) for c in valid),
        "like_rate": round(100 * eng_likes / eng_views, 2)
        if eng_views and eng_likes is not None
        else None,
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            [sorted((c["text"], c["sentiment"], c["likes"]) for c in valid), engagement],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    content.metadata_json = {
        "engagement": engagement,
        "snapshot_key": fingerprint,
        **(content.metadata_json or {}),
        "audience_report": {
            "positive_themes": list(state.get("positive_themes", [])),
            "negative_themes": list(state.get("negative_themes", [])),
            "trending_topics": list(state.get("trending_topics", state.get("topics", []))),
            "common_questions": list(state.get("common_questions", [])),
            "audience_interests": list(state.get("audience_interests", [])),
            "recommendations": list(state.get("recommendations", state.get("suggestions", []))),
        },
    }
    session.add(
        AudienceHistoricalRecord(
            content_id=content.id,
            **{
                field: getattr(insight, field)
                for field in (
                    "dataset_size",
                    "sentiment_distribution",
                    "topics",
                    "aspects",
                    "complaints",
                    "suggestions",
                    "language_mix",
                    "summary",
                    "limitations",
                    "provider",
                    "model",
                    "host",
                    "degraded",
                )
            },
        )
    )
    session.add(insight)
    await session.flush()

    # Index insight summary into Module 5 KB (FR-M5-01)
    try:
        kb_text = (
            f"Audience Insight for {title or ext_id} ({platform}): "
            f"Dataset size={insight.dataset_size}. Sentiment={insight.sentiment_distribution}. "
            f"Topics={', '.join(insight.topics)}. Summary: {insight.summary}"
        )
        await KnowledgeBaseIndexer(gateway).index_source(
            session,
            project_id=project_id,
            source_type="audience_insight",
            source_id=insight.id,
            content_id=content.id,
            document_type="audience_insight",
            text=kb_text,
            confidential=False,
        )
    except KBIndexingError as exc:
        logger.error("Knowledge Base indexing failed for audience insight %s: %s", insight.id, exc)

    task.status = "completed"
    task.progress = 100
    task.status_message = f"Analyzed {insight.dataset_size} valid comments"
    task.completed_at = datetime.now(UTC)
    task.result_payload = {
        "content_id": content.id,
        "insight_id": insight.id,
        "degraded": insight.degraded,
    }

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="AudienceIntelligenceAgent",
            action="analyze_audience",
            status="completed",
            provider=insight.provider,
            model=insight.model,
            host=insight.host,
            degraded=insight.degraded,
            input_ref=content.id,
            output_ref=insight.id,
            fallback_events=insight.fallback_events,
        )
    )
    await record_audit_log(
        session,
        action="audience.analyzed",
        resource_type="published_content",
        resource_id=content.id,
        user_id=current_user.id,
        project_id=project_id,
        details={"dataset_size": insight.dataset_size, "platform": platform},
        request=request,
    )
    await session.commit()
    return await _serialize_audience(session, content, insight)


@router.get(
    "/audience",
    response_model=list[AudienceInsightResponse],
    summary="List audience insights for a project",
)
async def list_audience_insights(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[AudienceInsightResponse]:
    await verify_project_access(project_id, current_user, session)
    contents = (
        (
            await session.execute(
                select(PublishedContent)
                .where(PublishedContent.project_id == project_id)
                .order_by(PublishedContent.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    out: list[AudienceInsightResponse] = []
    for content in contents:
        insight = (
            await session.execute(
                select(AudienceInsightRecord)
                .where(AudienceInsightRecord.content_id == content.id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if insight is not None:
            out.append(await _serialize_audience(session, content, insight))
    return out


@router.get("/audience/{content_id}/history")
async def audience_history(
    content_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """Independent snapshots for one video or linked asset, never summed across imports."""
    content = await session.get(PublishedContent, content_id)
    if content is None:
        raise ValidationAppError("Content not found.")
    await verify_project_access(content.project_id, current_user, session)
    stmt = (
        select(AudienceHistoricalRecord, PublishedContent.metadata_json)
        .join(PublishedContent, PublishedContent.id == AudienceHistoricalRecord.content_id)
        .where(
            PublishedContent.project_id == content.project_id,
            PublishedContent.platform == content.platform,
            PublishedContent.asset_id == content.asset_id,
        )
    )
    if content.platform == "youtube" or not content.asset_id:
        stmt = stmt.where(PublishedContent.external_content_id == content.external_content_id)
    rows = await session.execute(stmt.order_by(AudienceHistoricalRecord.record_date.desc()))
    history = []
    seen = set()
    for row, metadata in rows:
        key = (metadata or {}).get("snapshot_key") or row.id
        if key in seen:
            continue
        seen.add(key)
        history.append(
            dict(
                content_id=row.content_id,
                date=row.record_date,
                dataset_size=row.dataset_size,
                sentiment=row.sentiment_distribution,
                engagement=(metadata or {}).get("engagement"),
                topics=row.topics,
            )
        )
    return history


@router.get(
    "/audience/{content_id}",
    response_model=AudienceInsightResponse,
    summary="Retrieve audience insights for a published content item (FR-M6-03)",
)
async def get_audience_insight(
    content_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AudienceInsightResponse:
    content = (
        await session.execute(select(PublishedContent).where(PublishedContent.id == content_id))
    ).scalar_one_or_none()
    if content is None:
        raise NotFoundError(f"Published content '{content_id}' not found.")
    await verify_project_access(content.project_id, current_user, session)
    insight = (
        await session.execute(
            select(AudienceInsightRecord)
            .where(AudienceInsightRecord.content_id == content.id)
            .order_by(AudienceInsightRecord.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if insight is None:
        raise NotFoundError("No audience insight available for this content.")
    return await _serialize_audience(session, content, insight)
