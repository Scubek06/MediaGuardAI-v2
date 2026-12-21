from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import media
from app.models.entities import AITask
from test_rights_flow import seed_release


def test_queue_cancel_recover_retry(client: Any, monkeypatch: Any) -> None:
    seed_release(client)
    path = "/api/media/a/process?queued=true"
    result = client.post(path)
    assert result.is_success, result.text
    tid = result.json()["task_id"]
    assert not client.post(path).is_success
    assert client.post(f"/api/tasks/{tid}/cancel").is_success
    assert client.get(f"/api/tasks/{tid}").json()["status"] == "cancelled"
    assert not client.post(f"/api/tasks/{tid}/cancel").is_success
    next_id = client.post(path).json()["task_id"]
    db = create_engine(client.app.state.settings.sync_database_url)
    with Session(db) as session:
        job = session.get(AITask, next_id)
        job.status = "running"
        job.updated_at = datetime.now(UTC) - timedelta(hours=1)
        session.commit()
    db.dispose()
    calls = []

    async def fail(**kwargs: Any) -> None:
        calls.append(kwargs["task"].id)
        raise TimeoutError()

    monkeypatch.setattr(media, "_run_media_pipeline", fail)

    async def claim(task_id: str) -> None:
        await media.dispatch_media_task(
            database_manager=client.app.state.db_manager,
            gateway=client.app.state.llm_gateway,
            settings=client.app.state.settings,
            asset_id="a",
            task_id=task_id,
        )

    client.portal.call(claim, tid)
    for expected in ["pending", "pending", "failed", "failed"]:
        client.portal.call(claim, next_id)
        assert client.get(f"/api/tasks/{next_id}").json()["status"] == expected
    assert calls == [next_id] * 3
