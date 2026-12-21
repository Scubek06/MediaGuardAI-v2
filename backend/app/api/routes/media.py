"""Modules 1 & 2 routes: media upload, metadata, processing, and reference similarity."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from ai_engine.document_processing.media_meta import TechnicalMetadataExtractor
from ai_engine.document_processing.video_ocr import SimilarityService
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.media_analysis import MediaAnalysisAgent
from app.api.dependencies import get_app_settings, get_db_manager, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
from app.core.gateway.router import LLMGateway
from app.core.security import (
    get_current_user,
    record_audit_log,
    require_roles,
    verify_project_access,
)
from app.db.session import DatabaseManager, get_db_session
from app.models.entities import (
    AIAgentLog,
    AITask,
    MediaAsset,
    MediaMetadata,
    MediaScene,
    MediaTranscript,
    ReferenceAsset,
    SimilarityMatch,
    User,
)
from app.rag.indexer import KBIndexingError, KnowledgeBaseIndexer
from app.schemas.media import MediaAssetResponse, ReferenceAssetResponse
from app.utils.validation import MEDIA_EXTENSIONS, validate_and_save_upload

router = APIRouter(tags=["Modules 1 & 2: Media"])
logger = logging.getLogger(__name__)

_YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})"
)


def _validate_saved_visual_upload(file_path: Path, file_type: str) -> None:
    """Verify that a saved image/video is actually decodable, not merely signature-valid."""
    if file_type == "image":
        try:
            from PIL import Image

            with Image.open(file_path) as img:
                img.verify()
        except Exception as exc:
            raise ValidationAppError(
                "Uploaded image is corrupted or unsupported.",
                details={"filename": file_path.name},
            ) from exc
        return

    if file_type == "video":
        try:
            import cv2

            cap = cv2.VideoCapture(str(file_path))
            ok = cap.isOpened()
            readable = False
            if ok:
                readable, _ = cap.read()
            cap.release()
            if not ok or not readable:
                raise ValueError("video could not be opened")
        except Exception as exc:
            raise ValidationAppError(
                "Uploaded video is corrupted or unsupported.",
                details={"filename": file_path.name},
            ) from exc


def _parse_csv_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    stripped = raw.strip()
    if stripped.startswith("["):
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, list):
                return [str(x).strip() for x in loaded if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in stripped.split(",") if part.strip()]


async def _serialize_media_asset(
    session: AsyncSession,
    asset: MediaAsset,
    *,
    task_id: str | None = None,
) -> MediaAssetResponse:
    meta = (
        await session.execute(select(MediaMetadata).where(MediaMetadata.asset_id == asset.id))
    ).scalar_one_or_none()
    transcripts = (
        (
            await session.execute(
                select(MediaTranscript)
                .where(MediaTranscript.asset_id == asset.id)
                .order_by(MediaTranscript.segment_index.asc())
            )
        )
        .scalars()
        .all()
    )
    scenes = (
        (
            await session.execute(
                select(MediaScene)
                .where(MediaScene.asset_id == asset.id)
                .order_by(MediaScene.scene_index.asc())
            )
        )
        .scalars()
        .all()
    )
    sim_rows = (
        (await session.execute(select(SimilarityMatch).where(SimilarityMatch.asset_id == asset.id)))
        .scalars()
        .all()
    )

    project_meta: dict[str, Any] = {}
    if meta is not None:
        project_meta = {
            "title": meta.title,
            "producer": meta.producer,
            "territories": meta.territories,
            "platforms": meta.platforms,
            "release_date": meta.release_date.isoformat() if meta.release_date else None,
            "intended_use_period": meta.intended_use_period,
            "intended_use": meta.intended_use,
        }

    content_profile = asset.content_profile or {}
    summary = content_profile.get("summary")
    summary_status = content_profile.get("summary_status")
    analysis_status = content_profile.get("analysis_status")
    sampled_frames_notice = content_profile.get("sampled_frames_notice")

    return MediaAssetResponse(
        id=asset.id,
        project_id=asset.project_id,
        filename=asset.filename,
        file_type=asset.file_type,
        mime_type=asset.mime_type,
        file_path=asset.file_path,
        source_url=asset.source_url,
        checksum_sha256=asset.checksum_sha256,
        file_size_bytes=asset.file_size_bytes,
        confidential=asset.confidential,
        status=asset.status,
        technical_metadata=asset.technical_metadata,
        content_profile=asset.content_profile,
        project_metadata=project_meta,
        transcripts=[
            {
                "id": t.id,
                "segment_index": t.segment_index,
                "start_seconds": t.start_seconds,
                "end_seconds": t.end_seconds,
                "text": t.text,
                "language": t.language,
                "provider": t.provider,
                "model": t.model,
                "degraded": t.degraded,
            }
            for t in transcripts
        ],
        scenes=[
            {
                "id": s.id,
                "scene_index": s.scene_index,
                "start_seconds": s.start_seconds,
                "end_seconds": s.end_seconds,
                "frame_path": s.frame_path,
                "ocr_text": s.ocr_text,
            }
            for s in scenes
        ],
        similarity_matches=[
            {
                "id": m.id,
                "reference_asset_id": m.reference_asset_id,
                "score": m.score,
                "method": m.method,
                "timestamp_range": m.timestamp_range,
                "indicator_only": m.indicator_only,
                "disclaimer": m.disclaimer,
            }
            for m in sim_rows
        ],
        audit={
            "provider": asset.provider,
            "model": asset.model,
            "host": asset.host,
            "degraded": asset.degraded,
            "confidence_note": asset.confidence_note,
            "fallback_events": asset.fallback_events,
        },
        summary=summary,
        summary_status=summary_status,
        analysis_status=analysis_status,
        sampled_frames_notice=sampled_frames_notice,
        task_id=task_id,
        created_at=asset.created_at,
    )


async def _run_media_pipeline(
    *,
    session: AsyncSession,
    settings: Settings,
    gateway: LLMGateway,
    asset: MediaAsset,
    title: str,
    task: AITask | None = None,
    lease: str | None = None,
) -> tuple[str, str]:
    if task is None:
        task = AITask(
            project_id=asset.project_id,
            task_type="media_processing",
            status="running",
            progress=10,
            status_message="Running Media Analysis Agent pipeline",
            input_payload={"asset_id": asset.id},
            started_at=datetime.now(UTC),
        )
        session.add(task)
        await session.flush()

    async def progress(value: int, message: str) -> None:
        if not lease:
            return
        claimed = await session.scalar(
            update(AITask)
            .where(
                AITask.id == task.id,
                AITask.status == "running",
                AITask.input_payload["lease"].as_string() == lease,
            )
            .values(progress=value, status_message=message)
            .returning(AITask.id)
            .execution_options(synchronize_session=False)
        )
        if not claimed:
            raise JobStopped
        if value < 95:
            await session.commit()

    refs = (
        (
            await session.execute(
                select(ReferenceAsset).where(ReferenceAsset.project_id == asset.project_id)
            )
        )
        .scalars()
        .all()
    )
    ref_dicts = [
        {
            "id": r.id,
            "asset_type": r.asset_type,
            "perceptual_hash": r.perceptual_hash,
            "audio_fingerprint": r.audio_fingerprint,
        }
        for r in refs
    ]

    agent = MediaAnalysisAgent(gateway=gateway, settings=settings)
    state = await agent.run(
        task_id=task.id,
        asset_id=asset.id,
        project_id=asset.project_id,
        file_path=Path(asset.file_path),
        file_type=asset.file_type,
        title=title,
        confidential=asset.confidential,
        reference_assets=ref_dicts,
        progress=progress,
    )

    await progress(95, "Saving media inventory")
    asset.technical_metadata = state.get("technical_metadata", asset.technical_metadata)
    asset.content_profile = state.get("content_profile", {})
    asset.provider = str(state.get("provider", "local"))
    asset.model = str(state.get("model", "media-analyzer"))
    asset.host = str(state.get("host", "localhost"))
    asset.degraded = bool(state.get("degraded", False))
    asset.confidence_note = state.get("confidence_note")
    asset.fallback_events = list(state.get("fallback_events", []))
    asset.status = "processed"

    # Replace previous transcripts/scenes/similarity matches cleanly on re-process
    for old_t in (
        await session.execute(select(MediaTranscript).where(MediaTranscript.asset_id == asset.id))
    ).scalars():
        await session.delete(old_t)
    for old_s in (
        await session.execute(select(MediaScene).where(MediaScene.asset_id == asset.id))
    ).scalars():
        await session.delete(old_s)
    for old_m in (
        await session.execute(select(SimilarityMatch).where(SimilarityMatch.asset_id == asset.id))
    ).scalars():
        await session.delete(old_m)

    for idx, seg in enumerate(state.get("transcript_segments", [])):
        session.add(
            MediaTranscript(
                asset_id=asset.id,
                segment_index=idx,
                start_seconds=float(seg.get("start", 0.0)),
                end_seconds=float(seg.get("end", 0.0)),
                text=str(seg.get("text", "")),
                language=seg.get("language"),
                provider=str(seg.get("provider", "local")),
                model=str(seg.get("model", "stt")),
                host=str(seg.get("host", "localhost")),
                degraded=bool(seg.get("degraded", False)),
            )
        )

    for sc in state.get("scenes", []):
        session.add(
            MediaScene(
                asset_id=asset.id,
                scene_index=int(sc.get("scene_index", 0)),
                start_seconds=float(sc.get("start_seconds", 0.0)),
                end_seconds=float(sc.get("end_seconds", 0.0)),
                frame_path=sc.get("frame_path"),
                ocr_text=sc.get("ocr_text"),
                provider=asset.provider,
                model=asset.model,
                host=asset.host,
                degraded=asset.degraded,
            )
        )

    for match in state.get("similarity_matches", []):
        session.add(
            SimilarityMatch(
                asset_id=asset.id,
                reference_asset_id=str(match["reference_asset_id"]),
                score=float(match["score"]),
                method=str(match["method"]),
                timestamp_range=match.get("timestamp_range"),
                indicator_only=True,
                disclaimer=SimilarityService.SIMILARITY_DISCLAIMER,
            )
        )

    task.status = "completed"
    task.progress = 100
    task.status_message = "Media processing completed"
    task.completed_at = datetime.now(UTC)
    task.result_payload = {
        "asset_id": asset.id,
        "degraded": asset.degraded,
        "analysis_status": asset.content_profile.get("analysis_status"),
        "summary": asset.content_profile.get("summary"),
        "summary_status": asset.content_profile.get("summary_status"),
        "summary_basis": asset.content_profile.get("summary_basis"),
        "sampled_frames_notice": asset.content_profile.get("sampled_frames_notice"),
    }

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="MediaAnalysisAgent",
            action="process_media",
            status="completed",
            provider=asset.provider,
            model=asset.model,
            host=asset.host,
            degraded=asset.degraded,
            input_ref=asset.id,
            output_ref=asset.id,
            fallback_events=asset.fallback_events,
        )
    )

    transcript_lines = " ".join(
        str(s.get("text", "")) for s in state.get("transcript_segments", [])
    )
    ocr_lines = " ".join(str(s.get("ocr_text", "")) for s in state.get("scenes", []))
    kb_text = (
        f"Media Asset '{title}' ({asset.file_type}): "
        f"{asset.content_profile.get('summary', '')} "
        f"Transcript: {transcript_lines} On-screen OCR: {ocr_lines}"
    ).strip()

    return task.id, kb_text


async def _index_media_source(
    *,
    database_manager: DatabaseManager,
    gateway: LLMGateway,
    project_id: str,
    asset_id: str,
    file_type: str,
    confidential: bool,
    text: str,
) -> None:
    if not text:
        return
    try:
        async with database_manager.session_factory() as session:
            await KnowledgeBaseIndexer(gateway).index_source(
                session,
                project_id=project_id,
                source_type="media_transcript",
                source_id=asset_id,
                content_id=asset_id,
                document_type=file_type,
                text=text,
                confidential=confidential,
            )
            await session.commit()
    except KBIndexingError as exc:
        logger.error("Knowledge Base indexing failed for media asset %s: %s", asset_id, exc)
    except Exception:
        logger.exception("Knowledge Base indexing failed for media asset %s", asset_id)


class JobStopped(Exception):
    """The task was cancelled or reclaimed by another worker."""


def claimable():
    return or_(
        AITask.status == "pending",
        (AITask.status == "running")
        & (AITask.updated_at < datetime.now(UTC) - timedelta(minutes=30)),
    )


async def dispatch_media_task(
    *,
    database_manager: DatabaseManager,
    settings: Settings,
    gateway: LLMGateway,
    asset_id: str,
    task_id: str,
) -> None:
    lease = uuid.uuid4().hex
    async with database_manager.session_factory() as session:
        task = await session.get(AITask, task_id)
        if (
            not task
            or task.task_type != "media_processing"
            or task.input_payload.get("asset_id") != asset_id
        ):
            return
        attempts = int(task.input_payload.get("attempts", 0)) + 1
        claimed = await session.scalar(
            update(AITask)
            .where(AITask.id == task_id, claimable())
            .values(
                status="running",
                started_at=datetime.now(UTC),
                progress=5,
                status_message=f"Starting media analysis (attempt {attempts})",
                input_payload={**task.input_payload, "lease": lease, "attempts": attempts},
            )
            .returning(AITask.id)
            .execution_options(synchronize_session=False)
        )
        if not claimed:
            return
        await session.commit()
    await _process_media_task(
        database_manager=database_manager,
        settings=settings,
        gateway=gateway,
        asset_id=asset_id,
        task_id=task_id,
        lease=lease,
    )


async def recover_media_jobs(
    manager: DatabaseManager, settings: Settings, gateway: LLMGateway
) -> None:
    """Replay queued work and expired leases. Atomic claims allow multiple API processes."""
    while True:
        try:
            async with manager.session_factory() as session:
                rows = (
                    await session.scalars(
                        select(AITask)
                        .where(AITask.task_type == "media_processing", claimable())
                        .order_by(AITask.created_at)
                        .limit(10)
                    )
                ).all()
            for task in rows:
                await dispatch_media_task(
                    database_manager=manager,
                    settings=settings,
                    gateway=gateway,
                    asset_id=task.input_payload.get("asset_id", ""),
                    task_id=task.id,
                )
        except Exception:
            logger.exception("Could not recover media jobs")
        await asyncio.sleep(10)


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    current_user: User = Depends(require_roles("producer", "rights_officer")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    task = await session.get(AITask, task_id)
    if not task:
        raise NotFoundError("Task not found.")
    await verify_project_access(task.project_id, current_user, session)
    stopped = await session.scalar(
        update(AITask)
        .where(
            AITask.id == task_id,
            AITask.task_type == "media_processing",
            AITask.status.in_(["pending", "running"]),
        )
        .values(
            status="cancelled", completed_at=datetime.now(UTC), status_message="Cancelled by user"
        )
        .returning(AITask.id)
    )
    if not stopped:
        raise ValidationAppError("Only active media jobs can be cancelled.")
    await session.execute(
        update(MediaAsset)
        .where(
            MediaAsset.id == task.input_payload["asset_id"],
            MediaAsset.project_id == task.project_id,
        )
        .values(status="cancelled")
    )
    await session.commit()
    return {"status": "cancelled"}


async def _record_media_task_failure(
    *,
    database_manager: DatabaseManager,
    asset_id: str,
    task_id: str,
    phase: str,
    lease: str | None = None,
    transient: bool = False,
) -> None:
    async with database_manager.session_factory() as session:
        task = await session.get(AITask, task_id)
        asset = await session.get(MediaAsset, asset_id)
        if lease:
            owned = await session.scalar(
                update(AITask)
                .where(
                    AITask.id == task_id,
                    AITask.status == "running",
                    AITask.input_payload["lease"].as_string() == lease,
                )
                .values(updated_at=datetime.now(UTC))
                .returning(AITask.id)
            )
            if not owned:
                return
            if transient and task and task.input_payload.get("attempts", 0) < 3:
                task.status = "pending"
                task.status_message = "Transient failure. Queued for retry."
                await session.commit()
                return
        if task is not None and task.status in ("completed", "cancelled"):
            logger.warning(
                "Not overwriting completed media task after a later failure (task_id=%s)",
                task_id,
            )
            return
        if task is None and asset is None:
            logger.error(
                "Cannot persist media failure; task and asset are missing "
                "(task_id=%s, asset_id=%s)",
                task_id,
                asset_id,
            )
            return

        if task is not None:
            task.status = "failed"
            task.progress = max(0, min(100, task.progress or 0))
            task.status_message = (
                "Media processing could not start"
                if phase == "setup"
                else "Media processing failed"
            )
            task.error_message = f"{task.status_message}. Contact support with task ID {task_id}."
            task.completed_at = datetime.now(UTC)
        if asset is not None:
            asset.status = "failed"
        await session.commit()


async def _process_media_task(
    *,
    database_manager: DatabaseManager,
    settings: Settings,
    gateway: LLMGateway,
    asset_id: str,
    task_id: str,
    lease: str | None = None,
) -> None:
    phase = "setup"
    kb_text = ""
    try:
        async with database_manager.session_factory() as session:
            task = await session.get(AITask, task_id)
            if task is None:
                raise LookupError("Media task record is missing")
            if lease and (task.status != "running" or task.input_payload.get("lease") != lease):
                return
            if task.status == "completed":
                logger.info("Skipping already completed media task (task_id=%s)", task_id)
                return

            asset = await session.get(MediaAsset, asset_id)
            if asset is None:
                raise LookupError("Media asset record is missing")
            meta = (
                await session.execute(
                    select(MediaMetadata).where(MediaMetadata.asset_id == asset.id)
                )
            ).scalar_one_or_none()
            if not lease:
                task.status = "running"
                task.progress = 10
                task.started_at = datetime.now(UTC)
                asset.status = "processing"
                await session.commit()

            phase = "processing"
            _, kb_text = await _run_media_pipeline(
                session=session,
                settings=settings,
                gateway=gateway,
                asset=asset,
                title=meta.title if meta else asset.filename,
                task=task,
                lease=lease,
            )
            await session.commit()
    except JobStopped:
        return
    except Exception as exc:
        logger.exception(
            "Media task %s failed during %s (asset_id=%s)",
            task_id,
            phase,
            asset_id,
        )
        try:
            await _record_media_task_failure(
                database_manager=database_manager,
                asset_id=asset_id,
                task_id=task_id,
                phase=phase,
                lease=lease,
                transient=isinstance(exc, (TimeoutError, ConnectionError)),
            )
        except Exception:
            logger.exception(
                "Could not record failure for media task %s after %s (original error type: %s)",
                task_id,
                phase,
                type(exc).__name__,
            )
        return

    await _index_media_source(
        database_manager=database_manager,
        gateway=gateway,
        project_id=asset.project_id,
        asset_id=asset.id,
        file_type=asset.file_type,
        confidential=asset.confidential,
        text=kb_text,
    )


@router.post(
    "/media/upload",
    response_model=MediaAssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload media file or register public video URL (FR-M1-01..08)",
)
async def upload_media(
    request: Request,
    background_tasks: BackgroundTasks,
    project_id: str = Form(...),
    title: str = Form(...),
    producer: str | None = Form(default=None),
    territories: str | None = Form(default=None),
    platforms: str | None = Form(default=None),
    release_date: date | None = Form(default=None),
    intended_use_period: str | None = Form(default=None),
    commercial: bool = Form(default=False),
    modification_planned: bool = Form(default=False),
    distribution_channels: str | None = Form(default=None),
    confidential: bool = Form(default=False),
    source_url: str | None = Form(default=None),
    auto_process: bool = Form(default=True),
    file: UploadFile | None = File(default=None),
    current_user: User = Depends(require_roles("producer", "rights_officer")),
    settings: Settings = Depends(get_app_settings),
    database_manager: DatabaseManager = Depends(get_db_manager),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> MediaAssetResponse:
    """Ingest a media file or public video URL with full project & intended-use metadata."""
    await verify_project_access(project_id, current_user, session)

    if file is None and not (source_url and source_url.strip()):
        raise ValidationAppError("Provide either a media file upload or a public video URL.")

    tech_extractor = TechnicalMetadataExtractor()
    url_meta_extra: dict[str, Any] = {}

    if file is not None:
        saved = await validate_and_save_upload(
            file,
            storage_root=settings.storage_root,
            project_id=project_id,
            subdir="media",
            allowed=MEDIA_EXTENSIONS,
            max_size_bytes=settings.max_upload_size_bytes,
        )
        try:
            _validate_saved_visual_upload(saved.file_path, saved.category)
        except Exception:
            try:
                saved.file_path.unlink(missing_ok=True)
            except Exception:
                logger.exception("Failed to clean invalid media upload %s", saved.file_path)
            raise
        tech_meta = tech_extractor.extract(saved.file_path, saved.category).model_dump(mode="json")
        filename = saved.original_filename
        file_type = saved.category
        mime_type = saved.mime_type
        file_path_str = str(saved.file_path)
        checksum = saved.checksum_sha256
        size_bytes = saved.size_bytes
    else:
        clean_url = (source_url or "").strip()
        if not clean_url.startswith(("http://", "https://")):
            raise ValidationAppError("Public video URL must start with http:// or https://.")
        yt_match = _YOUTUBE_ID_RE.search(clean_url)
        if yt_match:
            try:
                yt_res = await gateway.fetch_youtube(video_id=yt_match.group(1), action="metadata")
                url_meta_extra = yt_res.data
            except Exception:
                url_meta_extra = {"video_id": yt_match.group(1)}
        tech_meta = {"source_url": clean_url, "youtube": url_meta_extra}
        filename = f"url-{uuid.uuid4().hex[:8]}.url"
        file_type = "video"
        mime_type = "text/uri-list"
        file_path_str = ""
        checksum = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()
        size_bytes = 0

    asset = MediaAsset(
        project_id=project_id,
        filename=filename,
        file_type=file_type,
        mime_type=mime_type,
        file_path=file_path_str,
        source_url=source_url.strip() if source_url else None,
        checksum_sha256=checksum,
        file_size_bytes=size_bytes,
        confidential=confidential,
        status="processing" if auto_process else "uploaded",
        technical_metadata=tech_meta,
    )
    session.add(asset)
    await session.flush()

    meta = MediaMetadata(
        asset_id=asset.id,
        title=title.strip(),
        producer=producer.strip() if producer else None,
        territories=_parse_csv_list(territories),
        platforms=_parse_csv_list(platforms),
        release_date=release_date,
        intended_use_period=intended_use_period,
        intended_use={
            "commercial": commercial,
            "modification_planned": modification_planned,
            "distribution_channels": _parse_csv_list(distribution_channels),
        },
    )
    session.add(meta)
    await session.flush()

    task_id: str | None = None
    if auto_process:
        task = AITask(
            project_id=project_id,
            task_type="media_processing",
            status="pending",
            progress=0,
            status_message="Queued for media processing",
            input_payload={"asset_id": asset.id},
        )
        session.add(task)
        await session.flush()
        task_id = task.id

    await record_audit_log(
        session,
        action="media.uploaded",
        resource_type="media_asset",
        resource_id=asset.id,
        user_id=current_user.id,
        project_id=project_id,
        details={"filename": filename, "confidential": confidential, "file_type": file_type},
        request=request,
    )
    await session.commit()
    await session.refresh(asset)
    response = await _serialize_media_asset(session, asset, task_id=task_id)
    if task_id is not None:
        background_tasks.add_task(
            dispatch_media_task,
            database_manager=database_manager,
            settings=settings,
            gateway=gateway,
            asset_id=asset.id,
            task_id=task_id,
        )
    return response


@router.get(
    "/media",
    response_model=list[MediaAssetResponse],
    summary="List media assets for a project",
)
async def list_media_assets(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[MediaAssetResponse]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(MediaAsset)
                .where(MediaAsset.project_id == project_id)
                .order_by(MediaAsset.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    tasks = (
        (
            await session.execute(
                select(AITask)
                .where(AITask.project_id == project_id, AITask.task_type == "media_processing")
                .order_by(AITask.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    task_ids_by_asset: dict[str, str] = {}
    for task in tasks:
        asset_id = task.input_payload.get("asset_id")
        if asset_id:
            task_ids_by_asset.setdefault(str(asset_id), task.id)
    return [
        await _serialize_media_asset(session, row, task_id=task_ids_by_asset.get(row.id))
        for row in rows
    ]


@router.get(
    "/media/{asset_id}",
    response_model=MediaAssetResponse,
    summary="Get media details, transcripts, scenes, and inventory",
)
async def get_media_asset(
    asset_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MediaAssetResponse:
    asset = (
        await session.execute(select(MediaAsset).where(MediaAsset.id == asset_id))
    ).scalar_one_or_none()
    if asset is None:
        raise NotFoundError(f"Media asset '{asset_id}' not found.")
    await verify_project_access(asset.project_id, current_user, session)
    return await _serialize_media_asset(session, asset)


@router.post(
    "/media/{asset_id}/process",
    response_model=MediaAssetResponse,
    summary="Run or re-run Module 2 media processing pipeline (FR-M2-01..09)",
)
async def process_media_asset(
    asset_id: str,
    queued: bool = False,
    current_user: User = Depends(require_roles("producer", "rights_officer")),
    settings: Settings = Depends(get_app_settings),
    database_manager: DatabaseManager = Depends(get_db_manager),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> MediaAssetResponse:
    asset = (
        await session.execute(select(MediaAsset).where(MediaAsset.id == asset_id))
    ).scalar_one_or_none()
    if asset is None:
        raise NotFoundError(f"Media asset '{asset_id}' not found.")
    await verify_project_access(asset.project_id, current_user, session)
    meta = (
        await session.execute(select(MediaMetadata).where(MediaMetadata.asset_id == asset.id))
    ).scalar_one_or_none()
    if queued:
        claimed = await session.scalar(
            update(MediaAsset)
            .where(MediaAsset.id == asset.id, MediaAsset.status != "processing")
            .values(status="processing")
            .returning(MediaAsset.id)
        )
        if not claimed:
            raise ValidationAppError("Processing already in progress.")
        task = AITask(
            project_id=asset.project_id,
            task_type="media_processing",
            status="pending",
            progress=0,
            status_message="Queued for processing",
            input_payload={"asset_id": asset.id},
        )
        session.add(task)
        await session.commit()
        return await _serialize_media_asset(session, asset, task_id=task.id)
    task_id, kb_text = await _run_media_pipeline(
        session=session,
        settings=settings,
        gateway=gateway,
        asset=asset,
        title=meta.title if meta else asset.filename,
    )
    await session.commit()
    await session.refresh(asset)
    response = await _serialize_media_asset(session, asset, task_id=task_id)
    await _index_media_source(
        database_manager=database_manager,
        gateway=gateway,
        project_id=asset.project_id,
        asset_id=asset.id,
        file_type=asset.file_type,
        confidential=asset.confidential,
        text=kb_text,
    )
    return response


@router.post(
    "/reference-assets",
    response_model=ReferenceAssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a reference image or audio asset for similarity checks (FR-M2-08)",
)
async def upload_reference_asset(
    project_id: str = Form(...),
    name: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("producer", "rights_officer")),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ReferenceAssetResponse:
    await verify_project_access(project_id, current_user, session)
    ref_allowed = {k: v for k, v in MEDIA_EXTENSIONS.items() if v[0] in ("image", "audio")}
    saved = await validate_and_save_upload(
        file,
        storage_root=settings.storage_root,
        project_id=project_id,
        subdir="reference_assets",
        allowed=ref_allowed,
        max_size_bytes=settings.max_upload_size_bytes,
    )
    sim = SimilarityService()
    phash = sim.compute_image_phash(saved.file_path) if saved.category == "image" else None
    audio_fp = sim.compute_audio_fingerprint(saved.file_path) if saved.category == "audio" else None

    ref = ReferenceAsset(
        project_id=project_id,
        name=name.strip(),
        asset_type=saved.category,
        file_path=str(saved.file_path),
        perceptual_hash=phash,
        audio_fingerprint=audio_fp,
    )
    session.add(ref)
    await session.commit()
    await session.refresh(ref)
    return ReferenceAssetResponse(
        id=ref.id,
        project_id=ref.project_id,
        name=ref.name,
        asset_type=ref.asset_type,
        file_path=ref.file_path,
        perceptual_hash=ref.perceptual_hash,
        audio_fingerprint=ref.audio_fingerprint,
        created_at=ref.created_at,
    )


@router.get(
    "/reference-assets",
    response_model=list[ReferenceAssetResponse],
    summary="List reference assets in a project",
)
async def list_reference_assets(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ReferenceAssetResponse]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(ReferenceAsset)
                .where(ReferenceAsset.project_id == project_id)
                .order_by(ReferenceAsset.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        ReferenceAssetResponse(
            id=r.id,
            project_id=r.project_id,
            name=r.name,
            asset_type=r.asset_type,
            file_path=r.file_path,
            perceptual_hash=r.perceptual_hash,
            audio_fingerprint=r.audio_fingerprint,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get(
    "/media/{asset_id}/similarity",
    summary="Get similarity indicator matches for a media asset (FR-M2-08, FR-M2-09)",
)
async def get_media_similarity(
    asset_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    asset = (
        await session.execute(select(MediaAsset).where(MediaAsset.id == asset_id))
    ).scalar_one_or_none()
    if asset is None:
        raise NotFoundError(f"Media asset '{asset_id}' not found.")
    await verify_project_access(asset.project_id, current_user, session)
    rows = (
        (await session.execute(select(SimilarityMatch).where(SimilarityMatch.asset_id == asset_id)))
        .scalars()
        .all()
    )
    return {
        "asset_id": asset_id,
        "disclaimer": SimilarityService.SIMILARITY_DISCLAIMER,
        "matches": [
            {
                "id": m.id,
                "reference_asset_id": m.reference_asset_id,
                "score": m.score,
                "method": m.method,
                "timestamp_range": m.timestamp_range,
                "indicator_only": True,
                "disclaimer": m.disclaimer,
            }
            for m in rows
        ],
    }
