"""Foundation tests for configuration, logging, request IDs, error handlers, and health."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
from app.core.logging import scrub_secrets
from app.main import create_app


def test_health_endpoint_returns_expected_contract(client: TestClient) -> None:
    """GET /api/system/health returns healthy status, request_id, and disclaimer."""
    response = client.get("/api/system/health")
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    assert response.headers["X-API-Version"] == "0.1.0"

    body = response.json()
    assert body["status"] == "healthy"
    assert body["app_name"] == "MediaGuard AI"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "not legal advice" in body["decision_support_notice"].lower()
    subsystem_names = {item["name"] for item in body["subsystems"]}
    assert {"api", "storage", "database", "provider_router"}.issubset(subsystem_names)


def test_health_v1_alias_and_custom_request_id(client: TestClient) -> None:
    """Versioned alias /api/v1/system/health echoes caller-supplied X-Request-ID."""
    response = client.get(
        "/api/v1/system/health",
        headers={"X-Request-ID": "trace-phase1-001"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-phase1-001"
    assert response.json()["request_id"] == "trace-phase1-001"


def test_degraded_mode_reflected_in_health(test_settings: Settings) -> None:
    """Degraded mode setting propagates cleanly to health endpoint."""
    settings = test_settings.model_copy(update={"degraded_mode": True})
    app = create_app(settings=settings)
    with TestClient(app) as local_client:
        body = local_client.get("/api/system/health").json()
        assert body["status"] == "degraded"
        assert body["degraded_mode"] is True


def test_centralized_exception_handlers(test_settings: Settings) -> None:
    """AppError subclasses return standardized JSON error payloads with request_id."""
    app: FastAPI = create_app(settings=test_settings)
    test_router = APIRouter()

    @test_router.get("/__test/not-found")
    async def raise_not_found() -> None:
        raise NotFoundError("Item missing", details={"id": "abc"})

    @test_router.get("/__test/validation")
    async def raise_validation() -> None:
        raise ValidationAppError("Invalid media format")

    app.include_router(test_router, prefix="/api")

    with TestClient(app) as local_client:
        res_404 = local_client.get("/api/__test/not-found")
        assert res_404.status_code == 404
        err = res_404.json()["error"]
        assert err["code"] == "NOT_FOUND"
        assert err["message"] == "Item missing"
        assert err["details"] == {"id": "abc"}
        assert err["request_id"] == res_404.headers["X-Request-ID"]

        res_422 = local_client.get("/api/__test/validation")
        assert res_422.status_code == 422
        assert res_422.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cors_allows_configured_origin(client: TestClient) -> None:
    """CORS middleware permits configured frontend origin."""
    response = client.options(
        "/api/system/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_secret_scrubbing_redacts_credentials() -> None:
    """Log scrubber redacts API keys, tokens, and passwords."""
    raw = "Failed call with api_key=AIzaSy12345 and token: secret_abc"
    cleaned = scrub_secrets(raw)
    assert "AIzaSy12345" not in cleaned
    assert "secret_abc" not in cleaned
    assert "[REDACTED]" in cleaned
