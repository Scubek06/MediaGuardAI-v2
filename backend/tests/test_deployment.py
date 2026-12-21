import asyncio
import sqlite3
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.core.config import Settings
from app.core.exceptions import ValidationAppError
from app.db.base import Base
from app.utils.validation import CONTRACT_EXTENSIONS, validate_and_save_upload

ROOT = Path(__file__).resolve().parents[2]


def test_migration_upgrade_and_replay(tmp_path, monkeypatch):
    db = tmp_path / "upgrade.db"
    monkeypatch.setenv("SYNC_DATABASE_URL", "sqlite+pysqlite:///" + db.as_posix())
    # Embedded Alembic must leave the test runner's log handlers intact.
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "database/migrations"))
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0005_project_audience_traceability")
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")
    with sqlite3.connect(db) as conn:
        assert conn.execute("select version_num from alembic_version").fetchone() == (
            "0006_project_shares",
        )
        assert not set(Base.metadata.tables) - {
            r[0] for r in conn.execute("select name from sqlite_master where type='table'")
        }


def test_compose_and_pg_ddl():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    for service in services.values():
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", []))
    assert "ready" in services["backend"]["healthcheck"]["test"][-1]
    production = yaml.safe_load((ROOT / "docker-compose.production.yml").read_text())["services"]
    assert production["backend"]["environment"]["APP_ENV"] == "production"
    ddl = " ".join(
        str(CreateTable(t).compile(dialect=postgresql.dialect()))
        for t in Base.metadata.sorted_tables
    )
    assert "VECTOR(1024)" in ddl and "JSONB" in ddl


def test_production_guardrails(client, monkeypatch):
    with pytest.raises(ValidationError):
        Settings(app_env="production", jwt_secret_key="too-short")
    with pytest.raises(ValidationError):
        Settings(app_env="production", debug=True, jwt_secret_key="s" * 48)
    result = client.get("/api/system/ready")
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    monkeypatch.setattr(client.app.state.settings, "storage_root", Path("nonexistent-test-root-77"))
    assert client.get("/api/system/ready").status_code == 503


async def test_concurrent_uploads(tmp_path):
    size = 16 * 1024 * 1024

    class Stream:
        filename = "sample.pdf"

        def __init__(self, n):
            self.left = n

        async def read(self, limit):
            assert 0 < limit <= 1024 * 1024
            await asyncio.sleep(0)
            n = min(limit, self.left)
            self.left -= n
            return b"%PDF".ljust(n, b"x")[:n]

    async def save(i):
        return await validate_and_save_upload(
            Stream(size + (i == 3)),
            storage_root=tmp_path,
            project_id=str(i),
            subdir="contracts",
            allowed=CONTRACT_EXTENSIONS,
            max_size_bytes=size,
        )

    results = await asyncio.gather(*(save(i) for i in range(4)), return_exceptions=True)
    assert isinstance(results[-1], ValidationAppError)
    assert len(list(tmp_path.rglob("*.pdf"))) == 3
    for i, result in enumerate(results[:3]):
        assert (
            result.file_path.stat().st_size == size
            and result.file_path.parent.parent.name == str(i)
        )


def test_production_http_privacy(test_settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    config = Settings(
        app_env="production",
        debug=False,
        jwt_secret_key="test-configuration-only-0123456789abcdef",
        storage_root=test_settings.storage_root,
        database_url=test_settings.database_url,
        auto_init_db=True,
    )
    with TestClient(create_app(config)) as client:
        assert client.get("/docs").status_code == 404
        result = client.get("/api/system/health")
        assert result.json()["capabilities"] == []
        assert str(config.storage_root) not in result.text
        assert client.get("/api/system/ready").status_code == 200
        assert client.get("/api/admin/providers").status_code == 401
