from io import BytesIO
from typing import Any

import pytest
from docx import Document
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.gateway.router import LLMGateway
from app.models.entities import AudienceInsightRecord, MediaAsset, PublishedContent
from test_rights_flow import offline, seed_release


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_two_asset_export(client: Any, monkeypatch: Any, fmt: str) -> None:
    plan = seed_release(client)
    monkeypatch.setattr(LLMGateway, "generate_json", offline)
    monkeypatch.setattr(LLMGateway, "generate_text", offline)
    monkeypatch.setattr(LLMGateway, "embed", offline)
    engine = create_engine(client.app.state.settings.sync_database_url)
    with Session(engine) as db:
        a = db.get(MediaAsset, "a")
        a.content_profile = {
            "analysis_status": "completed",
            "detected_elements": [
                dict(asset_id=f"clip-{i}", asset_type="footage", description="clip")
                for i in range(21)
            ],
        }
        db.add(
            MediaAsset(
                id="b",
                project_id="p",
                filename="episode.mp4",
                file_type="video",
                mime_type="video/mp4",
                file_path="episode.mp4",
                checksum_sha256="y",
            )
        )
        db.flush()
        db.add(
            PublishedContent(
                id="content",
                project_id="p",
                asset_id="b",
                platform="youtube",
                external_content_id="other",
            )
        )
        db.flush()
        db.add(
            AudienceInsightRecord(
                id="review",
                content_id="content",
                source="youtube",
                period="recent",
                dataset_size=33,
                summary="Another audience",
            )
        )
        db.commit()
    engine.dispose()
    plan["element_clauses"] = {}
    run = client.post("/api/rights/verify", json=plan).json()
    payload = dict(project_id="p", format=fmt)
    endpoint = "/api/reports/generate"
    assert (
        client.post(endpoint, json=payload | dict(asset_id="a", insight_id="review")).status_code
        == 404
    )
    for scoped in [True, False]:
        response = client.post(endpoint, json=payload | ({"asset_id": "a"} if scoped else {}))
        assert response.is_success, response.text
        meta = response.json()
        assert meta["rights_verification_request_ids"] == [run["request_id"]]
        assert meta["contract_ids"] == []
        assert meta["audience_analysis_ids"] == ([] if scoped else ["review"])
        data = client.get(meta["download_url"]).content
        if fmt == "docx":
            text = " ".join(p.text for p in Document(BytesIO(data)).paragraphs)
        else:
            reader = pytest.importorskip("pypdf").PdfReader(BytesIO(data))
            text = " ".join(p.extract_text() for p in reader.pages)
        assert "clip-20" in text and "clip.mp4" in text
        assert "No linked audience analysis" in text
        assert ("Another audience" in text) is not scoped
        assert ("episode.mp4" in text) is not scoped
