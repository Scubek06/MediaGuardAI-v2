"""Shared pytest fixtures for MediaGuard AI backend tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated test settings using a temporary storage directory and SQLite DB."""
    db_file = tmp_path / "mediaguard_test.db"
    return Settings(
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
        debug=True,
        log_format="text",
        storage_root=tmp_path / "storage",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        sync_database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    """Provide a FastAPI TestClient wired with isolated test settings."""
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
