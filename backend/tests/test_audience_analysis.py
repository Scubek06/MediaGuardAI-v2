"""Focused tests for inline audience comment analysis and response metrics."""

from __future__ import annotations

import sqlite3
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from app.agents import audience as audience_agent
from app.api.routes import audience as audience_routes
from app.api.routes import auth as auth_routes
from app.core.config import Settings
from app.schemas.auth import RegisterRequest


def test_sentiment_percentages_sum_to_one_hundred_after_rounding() -> None:
    counts, percentages, overall = audience_routes._sentiment_metrics(
        Counter({"positive": 1, "negative": 1, "neutral": 1})
    )

    assert counts == {"positive": 1, "neutral": 1, "negative": 1}
    assert percentages == {"positive": 33.34, "neutral": 33.33, "negative": 33.33}
    assert sum(percentages.values()) == 100.0
    assert overall == "Mixed"


def _create_owned_project(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    email: str = "audience@example.com",
) -> str:
    verification_codes: list[str] = []

    async def capture_otp(_settings: Settings, _email: str, otp: str) -> None:
        verification_codes.append(otp)

    monkeypatch.setattr(auth_routes, "send_verification_otp", capture_otp)
    registration = RegisterRequest(
        email=email,
        password="audience-password-123",
        full_name="Audience Owner",
    )
    assert client.post("/api/auth/register", json=registration.model_dump()).status_code == 202
    assert len(verification_codes) == 1
    assert (
        client.post(
            "/api/auth/verify-email",
            json={"email": email, "otp": verification_codes[0]},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "audience-password-123"},
    )
    assert login.status_code == 200
    client.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})
    project = client.post("/api/projects", json={"name": "Audience Test Project"})
    assert project.status_code == 201
    return str(project.json()["id"])


def _normalized_comment(
    comment_id: str,
    sentiment: str,
    *,
    spam: bool = False,
    duplicate: bool = False,
) -> dict[str, Any]:
    return {
        "external_comment_id": comment_id,
        "text": f"Comment {comment_id}",
        "timestamp": "2026-01-01T00:00:00+00:00",
        "likes": 0,
        "language": "en",
        "sentiment": sentiment,
        "sentiment_score": 0.9 if sentiment == "positive" else 0.1,
        "is_spam": spam,
        "is_duplicate": duplicate,
        "source": "inline",
        "author_hash": None,
    }


def test_inline_comments_return_persisted_counts_and_structured_report(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = _create_owned_project(client, monkeypatch)
    calls = 0

    class SuccessfulAgent:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def run(self, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            return {
                "normalized_comments": [
                    _normalized_comment("positive-1", "positive"),
                    _normalized_comment("positive-2", "positive"),
                    _normalized_comment("negative-1", "negative"),
                    _normalized_comment("neutral-1", "neutral"),
                    _normalized_comment("spam-1", "negative", spam=True),
                ],
                "topics": ["editing"],
                "aspects": [],
                "trend": [],
                "complaints": ["Audio is too quiet"],
                "suggestions": ["Improve audio levels"],
                "sample_comment_ids": ["positive-1"],
                "positive_themes": ["Clear explanation"],
                "negative_themes": ["Low audio"],
                "trending_topics": ["editing"],
                "common_questions": ["Which editor was used?"],
                "audience_interests": ["Video editing"],
                "recommendations": ["Add a chapter on audio"],
                "summary": "Viewers like the tutorial but want clearer audio.",
                "language_mix": {"en": 100.0},
                "provider": "test-provider",
                "model": "test-model",
                "host": "test",
                "degraded": False,
                "fallback_events": [],
            }

    async def no_index(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(audience_routes, "AudienceIntelligenceAgent", SuccessfulAgent)
    monkeypatch.setattr(audience_routes.KnowledgeBaseIndexer, "index_source", no_index)
    response = client.post(
        "/api/audience/analyze",
        json={
            "project_id": project_id,
            "comments": [
                {"text": "The tutorial is excellent"},
                {"text": "Audio needs improvement"},
                {"text": "When will the next video arrive?"},
            ],
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    history = client.get(f"/api/audience/{body['content_id']}/history").json()
    assert history[0]["dataset_size"] == 4
    assert history[0]["topics"] == ["editing"]
    assert body["source"] == "inline"
    assert body["total_comments"] == body["dataset_size"] == 4
    assert body["sentiment_counts"] == {"positive": 2, "neutral": 1, "negative": 1}
    assert body["sentiment_distribution"] == {
        "positive": 50.0,
        "neutral": 25.0,
        "negative": 25.0,
    }
    assert body["overall_sentiment"] == "Positive"
    assert body["positive_themes"] == ["Clear explanation"]
    assert body["negative_themes"] == ["Low audio"]
    assert body["trending_topics"] == ["editing"]
    assert body["common_questions"] == ["Which editor was used?"]
    assert body["audience_interests"] == ["Video editing"]
    assert body["recommendations"] == ["Add a chapter on audio"]
    assert body["summary"] == "Viewers like the tutorial but want clearer audio."
    assert len(body["comments_preview"]) == 5
    assert calls == 1

    retrieved = client.get(f"/api/audience/{body['content_id']}")
    assert retrieved.status_code == 200
    assert retrieved.json()["total_comments"] == 4
    assert retrieved.json()["common_questions"] == ["Which editor was used?"]
    assert retrieved.json()["recommendations"] == ["Add a chapter on audio"]

    empty = client.post(
        "/api/audience/analyze",
        json={"project_id": project_id, "comments": []},
    )
    assert empty.status_code == 422
    blank_comment = client.post(
        "/api/audience/analyze",
        json={"project_id": project_id, "comments": [{"text": "  "}]},
    )
    assert blank_comment.status_code == 422
    negative_likes = client.post(
        "/api/audience/analyze",
        json={"project_id": project_id, "comments": [{"text": "Valid text", "likes": -1}]},
    )
    assert negative_likes.status_code == 422
    assert calls == 1
    _create_owned_project(client, monkeypatch, email="different-owner@example.com")
    forbidden = client.post(
        "/api/audience/analyze",
        json={"project_id": project_id, "comments": [{"text": "Valid text"}]},
    )
    assert forbidden.status_code == 403
    assert calls == 1


def test_inline_analysis_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/api/audience/analyze",
        json={"project_id": "not-a-project", "comments": [{"text": "Hello"}]},
    )
    assert response.status_code == 401


@pytest.mark.parametrize("provider_failure", ["malformed", "exception"])
@pytest.mark.asyncio
async def test_agent_rejects_malformed_or_failed_narrative_provider(
    test_settings: Settings,
    provider_failure: str,
) -> None:
    class FakeGateway:
        async def generate_json(self, **_kwargs: Any) -> Any:
            if provider_failure == "exception":
                raise RuntimeError("provider unavailable")
            return SimpleNamespace(data={"summary": "partial response"})

    agent = audience_agent.AudienceIntelligenceAgent(
        gateway=cast(Any, FakeGateway()),
        settings=test_settings,
    )
    state: dict[str, Any] = {
        "normalized_comments": [_normalized_comment("c-1", "positive")],
        "sentiment_distribution": {"positive": 100.0, "neutral": 0.0, "negative": 0.0},
        "language_mix": {"en": 100.0},
        "dataset_size": 1,
    }
    with pytest.raises(audience_agent.AudienceSummaryGenerationError):
        await agent._node_summarize(cast(audience_agent.AudienceWorkflowState, state))


def test_narrative_provider_failure_returns_service_unavailable_and_rolls_back(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    test_settings: Settings,
) -> None:
    project_id = _create_owned_project(client, monkeypatch, email="provider-failure@example.com")

    class FailedAgent:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def run(self, **_kwargs: Any) -> dict[str, Any]:
            raise audience_agent.AudienceSummaryGenerationError("invalid provider output")

    monkeypatch.setattr(audience_routes, "AudienceIntelligenceAgent", FailedAgent)
    response = client.post(
        "/api/audience/analyze",
        json={"project_id": project_id, "comments": [{"text": "Good video"}]},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "no analysis was saved" in response.json()["error"]["message"].lower()
    assert response.json()["error"]["details"] == {
        "stage": "narrative_generation",
        "analysis_saved": False,
    }

    database_path = Path(test_settings.database_url.removeprefix("sqlite+aiosqlite:///"))
    with sqlite3.connect(database_path) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM published_content WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            == 0
        )
