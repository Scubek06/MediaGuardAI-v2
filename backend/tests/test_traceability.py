"""Tests for frontend-facing workflow and source traceability."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.api.routes.projects import _task_traceability
from app.api.routes.rag import _serialize_cited_source
from app.api.routes.reports import _build_report_traceability, _serialize_report
from app.core.config import Settings
from app.core.security import get_current_user
from app.main import create_app


def test_default_cors_origins_cover_both_frontend_ports(monkeypatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(
        _env_file=None,
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
    )
    assert settings.cors_origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]


def test_cors_environment_override_accepts_comma_separated_origins() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
        cors_origins="https://frontend.example, https://preview.example",
    )
    assert settings.cors_origins == [
        "https://frontend.example",
        "https://preview.example",
    ]


def test_cors_environment_override_accepts_json_and_rejects_wildcard() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
        cors_origins='["https://frontend.example", "https://preview.example"]',
    )
    assert settings.cors_origins == [
        "https://frontend.example",
        "https://preview.example",
    ]

    with pytest.raises(ValueError, match="cannot contain"):
        Settings(
            _env_file=None,
            app_env="test",
            jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
            cors_origins="*",
        )


def test_cors_preflight_allows_supported_frontend_origins(test_settings) -> None:
    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]
    app = create_app(settings=test_settings.model_copy(update={"cors_origins": origins}))
    with TestClient(app) as client:
        for origin in origins:
            response = client.options(
                "/api/system/health",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == origin


def test_task_traceability_normalizes_status_and_filters_internal_payload() -> None:
    task = SimpleNamespace(
        status="completed",
        input_payload={"request_id": "request-1", "query": "private user prompt"},
        result_payload={
            "request_id": "request-1",
            "overall_status": "Pending review",
            "rag_source_ids": ["chunk-1"],
            "rag_sources": [
                {
                    "chunk_id": "chunk-1",
                    "source_id": "contract-1",
                    "clause_id": "clause-1",
                    "text": "sensitive evidence text",
                }
            ],
            "internal_debug": "must not be returned",
        },
    )

    fields = _task_traceability(task)

    assert fields["workflow_status"] == "completed"
    assert fields["verification_id"] == "request-1"
    assert fields["source_ids"] == ["request-1", "chunk-1", "contract-1", "clause-1"]
    assert fields["result_payload"] == {
        "overall_status": "Pending review",
        "rag_source_ids": ["chunk-1"],
        "rag_sources": [
            {"chunk_id": "chunk-1", "source_id": "contract-1", "clause_id": "clause-1"}
        ],
        "request_id": "request-1",
    }
    assert "private user prompt" not in str(fields)
    assert "internal_debug" not in str(fields)


def test_task_traceability_preserves_review_and_failure_states() -> None:
    review_task = SimpleNamespace(
        status="completed",
        input_payload={"contract_id": "contract-1"},
        result_payload={"requires_human_review": True},
    )
    failed_task = SimpleNamespace(
        status="failed",
        input_payload={},
        result_payload={"degraded": True},
    )
    degraded_task = SimpleNamespace(
        status="completed",
        input_payload={},
        result_payload={"degraded": True},
    )

    assert _task_traceability(review_task)["workflow_status"] == "requires_human_review"
    assert _task_traceability(failed_task)["workflow_status"] == "failed"
    assert _task_traceability(degraded_task)["workflow_status"] == "degraded"


def test_rag_citation_contains_stable_project_source_and_clause_ids() -> None:
    source = {
        "chunk_id": "chunk-1",
        "source_type": "contract_clause",
        "source_id": "contract-1",
        "content_id": None,
        "metadata_json": {"clause_id": "clause-1"},
        "text": "Evidence text",
    }

    citation = _serialize_cited_source("project-1", source)

    assert citation["project_id"] == "project-1"
    assert citation["source_reference"] == {
        "project_id": "project-1",
        "chunk_id": "chunk-1",
        "source_type": "contract_clause",
        "source_id": "contract-1",
        "content_id": None,
        "clause_id": "clause-1",
    }
    assert source.get("source_reference") is None


def test_report_serialization_returns_saved_traceability_and_legacy_defaults() -> None:
    common = {
        "id": "report-1",
        "project_id": "project-1",
        "report_type": "combined",
        "format": "pdf",
        "title": "Project report",
        "file_path": "reports/report.pdf",
        "provider": "local",
        "model": "report-builder",
        "host": "localhost",
        "degraded": False,
        "created_at": datetime.now(UTC),
    }
    report = SimpleNamespace(
        **common,
        summary_json={
            "traceability": {
                "task_id": "task-1",
                "task_ids": ["task-1"],
                "source_media_ids": ["media-1"],
                "contract_ids": ["contract-1"],
                "rights_verification_ids": ["verification-1"],
                "rights_verification_request_ids": ["request-1"],
                "audience_analysis_ids": ["analysis-1"],
                "rag_source_ids": ["chunk-1"],
                "rag_sources": [{"chunk_id": "chunk-1", "source_id": "clause-source-1"}],
            }
        },
    )

    response = _serialize_report(report)

    assert response.status == "completed"
    assert response.task_id == "task-1"
    assert response.source_media_ids == ["media-1"]
    assert response.rights_verification_request_ids == ["request-1"]
    assert response.rag_sources[0]["chunk_id"] == "chunk-1"

    legacy_report = SimpleNamespace(**common, summary_json={})
    legacy_response = _serialize_report(legacy_report)
    assert legacy_response.task_id is None
    assert legacy_response.source_media_ids == []
    assert legacy_response.rag_sources == []


def test_report_traceability_contains_only_resolved_project_source_records() -> None:
    traceability = _build_report_traceability(
        assets=[SimpleNamespace(id="media-1")],
        contracts=[SimpleNamespace(id="contract-1")],
        verification=SimpleNamespace(id="verification-1", request_id="request-1"),
        audience_analysis=SimpleNamespace(id="analysis-1"),
        cited_chunks=[
            SimpleNamespace(
                id="chunk-1",
                source_type="contract_clause",
                source_id="contract-1",
                content_id=None,
                metadata_json={"clause_id": "clause-1"},
            )
        ],
    )

    assert traceability == {
        "source_media_ids": ["media-1"],
        "contract_ids": ["contract-1"],
        "rights_verification_ids": ["verification-1"],
        "rights_verification_request_ids": ["request-1"],
        "audience_analysis_ids": ["analysis-1"],
        "rag_source_ids": ["chunk-1"],
        "rag_sources": [
            {
                "chunk_id": "chunk-1",
                "source_type": "contract_clause",
                "source_id": "contract-1",
                "content_id": None,
                "clause_id": "clause-1",
            }
        ],
    }


def test_task_status_api_returns_traceability_and_enforces_project_access(client) -> None:
    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    now = datetime.now(UTC).isoformat()
    with sqlite3.connect(db_path) as db:
        db.execute(
            """
            INSERT INTO users
                (id, email, hashed_password, full_name, role, is_active, otp_attempts,
                 otp_resend_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "owner-1",
                "owner@example.test",
                "not-used",
                "Project Owner",
                "producer",
                1,
                0,
                0,
                now,
                now,
            ),
        )
        db.execute(
            """
            INSERT INTO projects
                (id, name, owner_id, status, audience_insights_count, open_conflicts_count,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("project-1", "Traceability", "owner-1", "active", 0, 0, now, now),
        )
        db.execute(
            """
            INSERT INTO ai_tasks
                (id, project_id, task_type, status, progress, input_payload, result_payload,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "task-1",
                "project-1",
                "contract_analysis",
                "completed",
                100,
                json.dumps({"contract_id": "contract-1", "prompt": "private"}),
                json.dumps(
                    {
                        "contract_id": "contract-1",
                        "requires_human_review": True,
                        "internal_debug": "private",
                    }
                ),
                now,
                now,
            ),
        )
        db.execute(
            """
            INSERT INTO reports
                (id, project_id, report_type, format, title, file_path, generated_by,
                 summary_json, provider, model, host, degraded, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "report-1",
                "project-1",
                "combined",
                "pdf",
                "Project report",
                "reports/report.pdf",
                "owner-1",
                json.dumps(
                    {
                        "traceability": {
                            "task_id": "task-1",
                            "task_ids": ["task-1"],
                            "source_media_ids": ["media-1"],
                            "contract_ids": ["contract-1"],
                            "rights_verification_ids": ["verification-1"],
                            "rights_verification_request_ids": ["request-1"],
                            "audience_analysis_ids": ["analysis-1"],
                            "rag_source_ids": ["chunk-1"],
                            "rag_sources": [
                                {
                                    "chunk_id": "chunk-1",
                                    "source_type": "contract_clause",
                                    "source_id": "contract-1",
                                    "clause_id": "clause-1",
                                }
                            ],
                        }
                    }
                ),
                "local",
                "report-builder",
                "localhost",
                0,
                now,
            ),
        )

    owner = SimpleNamespace(id="owner-1", role="producer")
    client.app.dependency_overrides[get_current_user] = lambda: owner
    response = client.get("/api/tasks/task-1")

    assert response.status_code == 200
    body = response.json()
    assert body["workflow_status"] == "requires_human_review"
    assert body["contract_id"] == "contract-1"
    assert body["source_ids"] == ["contract-1"]
    assert "private" not in response.text

    listed_reports = client.get("/api/reports", params={"project_id": "project-1"})
    assert listed_reports.status_code == 200
    assert listed_reports.json()[0]["task_id"] == "task-1"
    assert listed_reports.json()[0]["source_media_ids"] == ["media-1"]
    assert listed_reports.json()[0]["rag_sources"][0]["clause_id"] == "clause-1"

    report_detail = client.get("/api/reports/report-1")
    assert report_detail.status_code == 200
    assert report_detail.json()["rights_verification_request_ids"] == ["request-1"]

    history = client.get("/api/projects/project-1/history")
    assert history.status_code == 200
    assert history.json()["tasks"][0]["workflow_status"] == "requires_human_review"
    assert history.json()["reports"][0]["task_ids"] == ["task-1"]

    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="other-user",
        role="producer",
    )
    denied = client.get("/api/tasks/task-1")
    assert denied.status_code == 403
    assert client.get("/api/reports", params={"project_id": "project-1"}).status_code == 403


def test_project_audience_migration_adds_relationships_to_existing_schema(tmp_path) -> None:
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "database"
        / "migrations"
        / "versions"
        / "0005_project_audience_traceability.py"
    )
    spec = importlib.util.spec_from_file_location("project_audience_migration", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)")
            connection.exec_driver_sql("CREATE TABLE contracts (id VARCHAR(36) PRIMARY KEY)")
            connection.exec_driver_sql(
                "CREATE TABLE verification_results (id VARCHAR(36) PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE published_content (id VARCHAR(36) PRIMARY KEY)"
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

            project_columns = {
                column["name"] for column in inspect(connection).get_columns("projects")
            }
            contract_columns = {
                column["name"] for column in inspect(connection).get_columns("contracts")
            }
            assert {"audience_insights_count", "open_conflicts_count"} <= project_columns
            assert {
                "verified_at",
                "last_verification_result_id",
                "report_linkage_count",
            } <= contract_columns
            assert "audience_historical" in inspect(connection).get_table_names()
            foreign_keys = inspect(connection).get_foreign_keys("contracts")
            assert any(
                constraint["referred_table"] == "verification_results"
                for constraint in foreign_keys
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration.downgrade()
            downgraded_tables = set(inspect(connection).get_table_names())
            downgraded_project_columns = {
                column["name"] for column in inspect(connection).get_columns("projects")
            }
            assert "audience_historical" not in downgraded_tables
            assert not {
                "audience_insights_count",
                "open_conflicts_count",
            }.intersection(downgraded_project_columns)
    finally:
        engine.dispose()
