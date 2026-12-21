"""Focused tests for Stage 3A email OTP and revocable authentication sessions."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.routes import auth as auth_routes
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableAppError
from app.services.auth_tokens import generate_otp, otp_digest


def test_otp_generation_and_hashing() -> None:
    code = generate_otp()
    assert len(code) == 6 and code.isdigit()
    assert otp_digest(code, "test-pepper") != code
    assert otp_digest(code, "test-pepper") == otp_digest(code, "test-pepper")


def test_placeholder_jwt_secret_rejected_outside_development() -> None:
    for secret in (
        "CHANGE_ME_IN_LOCAL_ENV_ONLY",
        "change_me_in_local_env_only",
        "CHANGE_ME_OTHER",
        "changeme",
        "   ",
    ):
        with pytest.raises(ValidationError):
            Settings(app_env="production", jwt_secret_key=secret)
    settings = Settings(
        app_env="production", jwt_secret_key="valid-production-secret-with-enough-entropy-123456"
    )
    assert settings.jwt_secret_key.startswith("valid-production")


def test_registration_verify_rotation_reuse_logout_and_role(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    body = {"email": "otp@example.com", "password": "password123", "full_name": "OTP User"}
    response = client.post("/api/auth/register", json=body)
    assert response.status_code == 202
    assert "access_token" not in response.json()
    assert len(captured) == 1
    assert (
        client.post(
            "/api/auth/login", json={"email": body["email"], "password": body["password"]}
        ).status_code
        == 401
    )

    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    with sqlite3.connect(db_path) as db:
        row = db.execute(
            "SELECT otp_hash, otp_expires_at, otp_resend_after FROM users WHERE email=?",
            (body["email"],),
        ).fetchone()
        assert (
            row
            and row[0] == otp_digest(captured[0], client.app.state.settings.jwt_secret_key)
            and row[0] != captured[0]
        )
        assert row[1] and row[2]

    verified = client.post(
        "/api/auth/verify-email", json={"email": body["email"], "otp": captured[0]}
    )
    assert verified.status_code == 200
    assert verified.json() == {
        "message": "Email verified. You can now sign in.",
        "email": body["email"],
    }
    assert "access_token" not in verified.json() and "refresh_token" not in verified.json()
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM refresh_sessions").fetchone()[0] == 0
    token_pair = client.post(
        "/api/auth/login", json={"email": body["email"], "password": body["password"]}
    )
    assert token_pair.status_code == 200
    old_refresh = token_pair.json()["refresh_token"]
    rotated = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert rotated.status_code == 200
    latest = rotated.json()
    assert latest["refresh_token"] != old_refresh
    client.headers.update({"Authorization": f"Bearer {token_pair.json()['access_token']}"})
    assert client.get("/api/auth/me").status_code == 401
    client.headers.update({"Authorization": f"Bearer {latest['access_token']}"})
    assert client.post("/api/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401

    client.headers.update({"Authorization": f"Bearer {latest['access_token']}"})
    assert client.get("/api/auth/me").status_code == 200
    assert (
        client.post("/api/auth/logout", json={"refresh_token": latest["refresh_token"]}).status_code
        == 200
    )
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/register", json={**body, "email": "admin@example.com", "role": "admin"}
        ).status_code
        == 422
    )


def test_registration_validation_persistence_and_login(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    body = {
        "email": "registration@example.com",
        "password": "ValidPassword123",
        "full_name": "Registration User",
    }

    registered = client.post("/api/auth/register", json=body)
    assert registered.status_code == 202
    assert registered.json() == {"message": "Verification code sent.", "email": body["email"]}
    assert "access_token" not in registered.json()

    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    with sqlite3.connect(db_path) as db:
        row = db.execute(
            "SELECT hashed_password FROM users WHERE email=?",
            (body["email"],),
        ).fetchone()
    assert row is not None
    assert row[0] != body["password"]
    assert row[0].startswith("$argon2")

    duplicate = client.post(
        "/api/auth/register",
        json={**body, "email": body["email"].upper()},
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["error"]["message"] == "An account with this email already exists."

    invalid_email = client.post(
        "/api/auth/register",
        json={**body, "email": "not-an-email"},
    )
    assert invalid_email.status_code == 422
    email_error = invalid_email.json()["error"]["details"][0]
    assert email_error["loc"] == ["body", "email"]

    missing_fields = client.post("/api/auth/register", json={"email": "missing@example.com"})
    assert missing_fields.status_code == 422
    missing_locations = {tuple(issue["loc"]) for issue in missing_fields.json()["error"]["details"]}
    assert ("body", "password") in missing_locations
    assert ("body", "full_name") in missing_locations

    weak_password = client.post(
        "/api/auth/register",
        json={**body, "email": "weak@example.com", "password": "short"},
    )
    assert weak_password.status_code == 422
    assert weak_password.json()["error"]["details"][0]["loc"] == ["body", "password"]
    assert "short" not in weak_password.text

    assert len(captured) == 1
    verified = client.post(
        "/api/auth/verify-email",
        json={"email": body["email"], "otp": captured[0]},
    )
    assert verified.status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            json={"email": body["email"], "password": body["password"]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"email": body["email"], "password": "IncorrectPassword123"},
        ).status_code
        == 401
    )


def test_otp_expiry_attempts_and_resend_cooldown(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    email = "limits@example.com"
    assert (
        client.post(
            "/api/auth/register",
            json={"email": email, "password": "password123", "full_name": "Limit User"},
        ).status_code
        == 202
    )
    assert client.post("/api/auth/resend-verification", json={"email": email}).status_code == 422
    for _ in range(5):
        response = client.post(
            "/api/auth/verify-email",
            json={"email": email, "otp": "000000" if captured[0] != "000000" else "000001"},
        )
        assert response.status_code == 401
    assert (
        client.post("/api/auth/verify-email", json={"email": email, "otp": captured[0]}).status_code
        == 401
    )


def test_expired_otp_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    email = "expired@example.com"
    assert (
        client.post(
            "/api/auth/register",
            json={"email": email, "password": "password123", "full_name": "Expired User"},
        ).status_code
        == 202
    )
    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE users SET otp_expires_at='2000-01-01 00:00:00' WHERE email=?", (email,))
    response = client.post("/api/auth/verify-email", json={"email": email, "otp": captured[0]})
    assert response.status_code == 401


def test_resend_preserves_cumulative_failed_attempts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    email = "cumulative@example.com"
    assert (
        client.post(
            "/api/auth/register",
            json={"email": email, "password": "password123", "full_name": "Cumulative User"},
        ).status_code
        == 202
    )
    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))

    def bad_code(code: str) -> str:
        return "000000" if code != "000000" else "000001"

    for _ in range(2):
        assert (
            client.post(
                "/api/auth/verify-email", json={"email": email, "otp": bad_code(captured[0])}
            ).status_code
            == 401
        )
    with sqlite3.connect(db_path) as db:
        db.execute(
            "UPDATE users SET otp_resend_after='2000-01-01 00:00:00' WHERE email=?", (email,)
        )
    assert client.post("/api/auth/resend-verification", json={"email": email}).status_code == 200
    for _ in range(3):
        assert (
            client.post(
                "/api/auth/verify-email", json={"email": email, "otp": bad_code(captured[-1])}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/auth/verify-email", json={"email": email, "otp": captured[-1]}
        ).status_code
        == 401
    )
    with sqlite3.connect(db_path) as db:
        attempts = db.execute("SELECT otp_attempts FROM users WHERE email=?", (email,)).fetchone()[
            0
        ]
        db.execute(
            "UPDATE users SET otp_resend_after='2000-01-01 00:00:00' WHERE email=?", (email,)
        )
    assert attempts == 5
    assert client.post("/api/auth/resend-verification", json={"email": email}).status_code == 422


def test_resend_hourly_limit_enforced(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[str] = []

    async def fake_send(settings: Settings, email: str, otp: str) -> None:
        captured.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", fake_send)
    email = "hourly-limit@example.com"
    assert (
        client.post(
            "/api/auth/register",
            json={"email": email, "password": "password123", "full_name": "Hourly User"},
        ).status_code
        == 202
    )
    db_path = Path(client.app.state.settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    for _ in range(5):
        with sqlite3.connect(db_path) as db:
            db.execute(
                "UPDATE users SET otp_resend_after='2000-01-01 00:00:00' WHERE email=?", (email,)
            )
        assert (
            client.post("/api/auth/resend-verification", json={"email": email}).status_code == 200
        )
    with sqlite3.connect(db_path) as db:
        db.execute(
            "UPDATE users SET otp_resend_after='2000-01-01 00:00:00' WHERE email=?", (email,)
        )
    assert client.post("/api/auth/resend-verification", json={"email": email}).status_code == 422
    assert len(captured) == 6  # initial registration email plus five permitted resends


@pytest.mark.asyncio
async def test_brevo_failure_is_sanitized(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import httpx

    from app.services.brevo_email import send_verification_otp

    class FailedResponse:
        def raise_for_status(self) -> None:
            raise httpx.HTTPStatusError(
                "upstream failure",
                request=httpx.Request("POST", "https://api.brevo.com"),
                response=httpx.Response(503),
            )

    class FailedClient:
        def __init__(self, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> FailedClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, *args: object, **kwargs: object) -> FailedResponse:
            return FailedResponse()

    monkeypatch.setattr("app.services.brevo_email.httpx.AsyncClient", FailedClient)
    settings = Settings(
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
        brevo_api_key="test-key",
        brevo_sender_email="sender@example.com",
        smtp_host="",
        smtp_username="",
        smtp_password="",
    )

    with pytest.raises(ServiceUnavailableAppError):
        await send_verification_otp(settings, "x@example.com", "654321")
    assert "654321" not in caplog.text
    assert "test-key" not in caplog.text


@pytest.mark.asyncio
async def test_brevo_success_does_not_log_otp(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.services.brevo_email import send_verification_otp

    class AcceptedResponse:
        def raise_for_status(self) -> None:
            return None

    class AcceptedClient:
        def __init__(self, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> AcceptedClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, *args: object, **kwargs: object) -> AcceptedResponse:
            return AcceptedResponse()

    monkeypatch.setattr("app.services.brevo_email.httpx.AsyncClient", AcceptedClient)
    settings = Settings(
        app_env="test",
        jwt_secret_key="test-only-secret-not-for-production-0123456789abcdef",
        brevo_api_key="test-key",
        brevo_sender_email="sender@example.com",
        smtp_host="",
        smtp_username="",
        smtp_password="",
    )
    await send_verification_otp(settings, "x@example.com", "987654")
    assert "987654" not in caplog.text
    assert "test-key" not in caplog.text


def test_dev_otp_preview_rejected_outside_development() -> None:
    for env in ("production", "staging", "test"):
        with pytest.raises(ValidationError):
            Settings(
                app_env=env,
                jwt_secret_key="valid-production-secret-with-enough-entropy-123456",
                dev_otp_preview=True,
            )
    settings = Settings(app_env="development", dev_otp_preview=True)
    assert settings.dev_otp_preview is True


def test_dev_otp_preview_register_and_verify(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = client.app.state.settings
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(settings, "dev_otp_preview", True)

    email = "devpreview@example.com"
    registered = client.post(
        "/api/auth/register",
        json={"email": email, "password": "password123", "full_name": "Dev Preview User"},
    )
    assert registered.status_code == 202
    body = registered.json()
    assert len(body["dev_otp"]) == 6 and body["dev_otp"].isdigit()

    verified = client.post("/api/auth/verify-email", json={"email": email, "otp": body["dev_otp"]})
    assert verified.status_code == 200
    assert (
        client.post("/api/auth/login", json={"email": email, "password": "password123"}).status_code
        == 200
    )
