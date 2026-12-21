"""Exercise the review workflow against the isolated SQLite application."""

from datetime import date
from types import SimpleNamespace
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.gateway.router import LLMGateway
from app.core.security import get_current_user
from app.models.entities import Contract, ContractClause, MediaAsset, Project, User


def seed_release(client: Any) -> dict[str, Any]:
    engine = create_engine(client.app.state.settings.sync_database_url)
    with Session(engine) as db:
        user = User(
            id="u",
            full_name="Reviewer",
            email="u@example.org",
            hashed_password="unused",
            role="rights_officer",
        )
        db.add(user)
        db.flush()
        db.add(Project(id="p", name="Trailer", owner_id="u"))
        db.flush()
        db.add(
            MediaAsset(
                id="a",
                project_id="p",
                filename="clip.mp4",
                file_type="video",
                mime_type="video/mp4",
                file_path="clip.mp4",
                checksum_sha256="x",
                status="processed",
                content_profile={
                    "analysis_status": "completed",
                    "detected_elements": [
                        {
                            "asset_id": "clip",
                            "asset_type": "footage",
                            "description": "Opening scene",
                            "timestamp_range": "0-5",
                        }
                    ],
                },
            )
        )
        db.add(
            Contract(
                id="doc",
                project_id="p",
                filename="grant.pdf",
                file_path="grant.pdf",
                checksum_sha256="x",
                title="Grant",
            )
        )
        db.flush()
        for cid, status in [("g", "corrected"), ("draft", "extracted")]:
            db.add(
                ContractClause(
                    id=cid,
                    contract_id="doc",
                    clause_type="licence",
                    owner="Studio",
                    clause_text="Grant",
                    span="Grant",
                    territory="IN",
                    permitted_media=["YouTube"],
                    commercial_rights=True,
                    review_status=status,
                    start_date=date(2025, 1, 1),
                    end_date=date(2027, 1, 1),
                )
            )
        db.commit()
    engine.dispose()
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="u", role="rights_officer", full_name="Reviewer", is_active=True
    )
    return dict(
        project_id="p",
        asset_id="a",
        territories=["India"],
        platforms=["YouTube"],
        commercial=True,
        modification_planned=False,
        publication_date="2026-01-01",
        element_clauses={"clip": ["g"]},
    )


async def offline(*args: Any, **kwargs: Any) -> None:
    raise RuntimeError("Provider offline")


def test_verify_and_review(client: Any, monkeypatch: Any) -> None:
    async def embed(self: Any, *, texts: list[str], confidential: bool) -> Any:
        from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL

        assert confidential
        return SimpleNamespace(
            host="test",
            data={
                "embedding_model": PINNED_EMBEDDING_MODEL,
                "vectors": [[0.01] * 1024 for _ in texts],
            },
        )

    monkeypatch.setattr(LLMGateway, "embed", embed)
    monkeypatch.setattr(LLMGateway, "generate_json", offline)
    plan = seed_release(client)
    for invalid in [{"clip": ["draft"]}, {"unknown": ["g"]}, {"clip": ["foreign"]}]:
        response = client.post("/api/rights/verify", json=plan | {"element_clauses": invalid})
        assert response.status_code in (400, 422)
    ok = client.post("/api/rights/verify", json=plan)
    assert ok.is_success, ok.text
    assert ok.json()["overall_status"] == "Clear based on available records"
    plan["territories"].append("Canada")
    result = client.post("/api/rights/verify", json=plan).json()
    assert result["release_plan"]["index_status"] == "indexed"
    assert result["overall_status"] == "Restricted"
    assert result["release_plan"]["grants"][0]["owner"] == "Studio"
    flag = result["flags"][0]
    assert flag["clause_ids"] == ["g"]
    assert "Canada" in flag["explanation"]
    path = "/api/rights/" + result["request_id"]
    response = client.post(
        path + "/decision",
        json={"conflict_id": flag["flag_id"], "decision": "confirmed", "note": "Canada is missing"},
    )
    assert response.is_success, response.text
    saved = client.get(path).json()["flags"][0]
    assert saved["reviewer"] == "Reviewer" and saved["decision_time"]
    assert saved["decision_note"] == "Canada is missing"
