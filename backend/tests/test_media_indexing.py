from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.api.routes import media as media_routes
from app.models.entities import AITask
from app.rag.indexer import KBIndexingError


class _Result:
    def __init__(self, value: Any) -> None:
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value


class _Session:
    def __init__(self, task: Any, asset: Any, meta: Any, *, asset_first: bool = False) -> None:
        self.task = task
        self.asset = asset
        self.meta = meta
        self.asset_first = asset_first
        self.execute_count = 0
        self.committed = False

    async def get(self, model: type[Any], _: str) -> Any:
        return self.task if model is AITask else self.asset

    async def execute(self, _: Any) -> _Result:
        self.execute_count += 1
        if self.asset_first and self.execute_count == 1:
            return _Result(self.asset)
        return _Result(self.meta)

    async def commit(self) -> None:
        self.committed = True

    async def refresh(self, _: Any) -> None:
        return None


class _SessionContext:
    def __init__(self, session: _Session) -> None:
        self.session = session

    async def __aenter__(self) -> _Session:
        return self.session

    async def __aexit__(self, *_: Any) -> None:
        return None


class _SessionFactory:
    def __init__(self, task: Any, asset: Any, meta: Any) -> None:
        self.task = task
        self.asset = asset
        self.meta = meta
        self.sessions: list[_Session] = []

    def __call__(self) -> _SessionContext:
        session = _Session(self.task, self.asset, self.meta)
        self.sessions.append(session)
        return _SessionContext(session)


class _FailingIndexer:
    def __init__(self, gateway: Any, assert_committed: Any) -> None:
        self.assert_committed = assert_committed

    async def index_source(self, *_: Any, **__: Any) -> None:
        self.assert_committed()
        raise KBIndexingError("embedding failed")


def _records() -> tuple[Any, Any, Any]:
    task = SimpleNamespace(
        id="task-1",
        status="running",
        progress=10,
        status_message="Running",
        started_at=None,
        completed_at=None,
        result_payload={},
    )
    asset = SimpleNamespace(
        id="asset-1",
        project_id="project-1",
        filename="image.png",
        file_type="image",
        confidential=False,
        status="processing",
        technical_metadata={},
        content_profile={},
        provider="local",
        model="local",
        host="localhost",
        degraded=False,
        confidence_note=None,
        fallback_events=[],
    )
    return task, asset, SimpleNamespace(title="image")


@pytest.mark.asyncio
async def test_background_indexing_starts_after_analysis_commit_and_failure_isolated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task, asset, meta = _records()
    factory = _SessionFactory(task, asset, meta)
    manager = SimpleNamespace(session_factory=factory)

    async def run_pipeline(**kwargs: Any) -> tuple[str, str]:
        kwargs["task"].status = "completed"
        kwargs["task"].progress = 100
        kwargs["asset"].status = "processed"
        return "task-1", "index text"

    monkeypatch.setattr(media_routes, "_run_media_pipeline", run_pipeline)
    monkeypatch.setattr(
        media_routes,
        "KnowledgeBaseIndexer",
        lambda gateway: _FailingIndexer(
            gateway,
            lambda: (
                (
                    factory.sessions[0].committed
                    and task.status == "completed"
                    and asset.status == "processed"
                )
                or pytest.fail("Embedding started before analysis was committed")
            ),
        ),
    )

    await media_routes._process_media_task(
        database_manager=manager,  # type: ignore[arg-type]
        settings=SimpleNamespace(),
        gateway=SimpleNamespace(),  # type: ignore[arg-type]
        asset_id=asset.id,
        task_id=task.id,
    )

    assert len(factory.sessions) == 2
    assert task.status == "completed"
    assert asset.status == "processed"


@pytest.mark.asyncio
async def test_manual_reprocess_returns_completed_result_when_indexing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task, asset, meta = _records()
    factory = _SessionFactory(task, asset, meta)
    request_session = _Session(task, asset, meta, asset_first=True)
    response = object()

    async def verify_access(*_: Any) -> None:
        return None

    async def run_pipeline(**kwargs: Any) -> tuple[str, str]:
        kwargs["asset"].status = "processed"
        return "task-1", "index text"

    async def serialize(*_: Any, **__: Any) -> Any:
        return response

    monkeypatch.setattr(media_routes, "verify_project_access", verify_access)
    monkeypatch.setattr(media_routes, "_run_media_pipeline", run_pipeline)
    monkeypatch.setattr(media_routes, "_serialize_media_asset", serialize)
    monkeypatch.setattr(
        media_routes,
        "KnowledgeBaseIndexer",
        lambda gateway: _FailingIndexer(
            gateway,
            lambda: (
                request_session.committed
                or pytest.fail("Embedding started before manual analysis commit")
            ),
        ),
    )

    result = await media_routes.process_media_asset(
        asset_id=asset.id,
        current_user=SimpleNamespace(),
        settings=SimpleNamespace(),  # type: ignore[arg-type]
        database_manager=SimpleNamespace(session_factory=factory),  # type: ignore[arg-type]
        gateway=SimpleNamespace(),  # type: ignore[arg-type]
        session=request_session,  # type: ignore[arg-type]
    )

    assert result is response
    assert request_session.committed
