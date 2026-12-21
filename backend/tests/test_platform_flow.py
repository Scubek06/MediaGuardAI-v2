"""One project through all six modules, using an offline provider fixture."""

import re
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import pytest
from ai_engine.document_processing.video_ocr import VideoFrameProcessor
from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL
from docx import Document
from PIL import Image

from app.agents.checkpointer import get_graph_checkpointer
from app.core.gateway.router import LLMGateway
from app.core.security import get_current_user
from test_rights_flow import offline, seed_release


async def test_workflow_errors_are_not_swallowed(test_settings: Any) -> None:
    with pytest.raises(ValueError, match="original"):
        async with get_graph_checkpointer(test_settings):
            raise ValueError("original")


def test_upload_to_combined_report(client: Any, monkeypatch: Any) -> None:
    seed_release(client)
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="u", full_name="Reviewer", role="admin", is_active=True
    )
    term = "Studio licences the blue mark for YouTube in India."

    async def embed(self: Any, *, texts: list[str], confidential: bool = False) -> Any:
        return SimpleNamespace(
            data={
                "vectors": [[1.0] + [0.0] * 1023 for _ in texts],
                "embedding_model": PINNED_EMBEDDING_MODEL,
            },
            host="test",
            provider="local",
            model=PINNED_EMBEDDING_MODEL,
            degraded=False,
            fallback_events=[],
        )

    async def generate(self: Any, schema_model: Any, user_prompt: str, **kwargs: Any) -> Any:
        name = schema_model.__name__
        if name == "_MediaProfileLLMOutput":
            fields = dict(
                summary="Blue mark",
                detected_elements=[
                    dict(asset_type="logo", description="Blue mark", source_module="frame")
                ],
            )
        elif name == "_ClauseExtractionOutput":
            fields = dict(
                clauses=[
                    dict(
                        owner="Studio",
                        territory="India",
                        duration="perpetual",
                        permitted_media=["YouTube"],
                        text_span=term,
                    )
                ]
            )
        elif name == "_AudienceSummaryLLM":
            fields = dict(
                topics=["color"],
                aspects=[],
                complaints=[],
                suggestions=[],
                summary="People liked the blue artwork.",
                sample_comment_ids=["c1"],
                positive_themes=["color"],
                negative_themes=[],
                trending_topics=[],
                common_questions=[],
                audience_interests=[],
                recommendations=["Keep the blue design"],
            )
        elif name == "_RAGAnswerLLM":
            cid = re.search(r"evidence_id=([^ ]+)", user_prompt)[1]
            fields = dict(
                answer="Review the selected terms.",
                cited_evidence_ids=[cid],
                recommendations=[
                    dict(
                        text="Check the recorded distribution.",
                        evidence_id=cid,
                        quote="Human review required.",
                    )
                ],
            )
        else:
            fields = dict(summary_explanation="Review the linked evidence.")
        return SimpleNamespace(
            data=schema_model(**fields),
            provider="gemini",
            model="offline",
            host="test",
            degraded=False,
            fallback_events=[],
            confidence_note=None,
        )

    monkeypatch.setattr(LLMGateway, "embed", embed)
    monkeypatch.setattr(LLMGateway, "generate_json", generate)
    monkeypatch.setattr(LLMGateway, "generate_text", offline)
    monkeypatch.setattr(VideoFrameProcessor, "ocr_image", staticmethod(lambda _: ""))

    def post(path: str, **kwargs: Any) -> Any:
        response = client.post("/api/" + path, **kwargs)
        assert response.is_success, response.text
        return response.json()

    raw = BytesIO()
    Image.new("RGB", (64, 64), "blue").save(raw, format="PNG")
    form = dict(
        project_id="p",
        title="Blue",
        release_date="2026-01-01",
        territories="India",
        platforms="YouTube",
    )
    asset = post(
        "media/upload", data=form, files={"file": ("logo.png", raw.getvalue(), "image/png")}
    )
    aid = asset["id"]
    media = client.get("/api/media/" + aid).json()
    element = media["content_profile"]["detected_elements"][0]["asset_id"]
    doc = Document()
    doc.add_paragraph(term)
    buf = BytesIO()
    doc.save(buf)
    contract = post(
        "contracts/upload",
        data=dict(project_id="p", title="Terms"),
        files={"file": ("terms.docx", buf.getvalue())},
    )
    base = "contracts/" + contract["id"]
    clause = post(base + "/analyze")["clauses"][0]
    post(base + "/confirm", json={"confirm_all_remaining": True})
    result = post(
        "rights/verify",
        json=dict(project_id="p", asset_id=aid, element_clauses={element: [clause["clause_id"]]}),
    )
    assert result["overall_status"] == "Clear based on available records", result
    # The seeded project has a second, unverified asset.
    assert client.get("/api/projects/p").json()["clearance_status"] == "Pending review"
    feedback = post(
        "audience/analyze",
        json=dict(
            project_id="p", asset_id=aid, comments=[dict(id="c1", text="Great blue artwork")]
        ),
    )
    assert feedback["engagement"]["video_likes"] is None
    assert feedback["trend"] == []
    duplicate = post(
        "audience/analyze",
        json=dict(
            project_id="p", asset_id=aid, comments=[dict(id="c1", text="Great blue artwork")]
        ),
    )
    path = "/api/audience/" + duplicate["content_id"] + "/history"
    assert len(client.get(path).json()) == 1
    changed = post(
        "audience/analyze",
        json=dict(
            project_id="p",
            asset_id=aid,
            comments=[dict(id="c2", text="Great blue artwork", likes=8)],
        ),
    )
    history = client.get(path).json()
    assert len(history) == 2
    assert history[0]["engagement"]["comment_likes"] == 8
    assert changed["engagement"]["like_rate"] is None
    chat = post(
        "ai/chat",
        json=dict(
            project_id="p", query="What do the records show?", source_type="rights_verification"
        ),
    )
    assert chat["cited_sources"] and chat["recommendations"], chat
    report = post(
        "reports/generate",
        json=dict(
            project_id="p",
            asset_id=aid,
            format="docx",
            verification_request_id=result["request_id"],
            insight_id=feedback["insight_id"],
        ),
    )
    assert report["source_media_ids"] == [aid]
    assert report["contract_ids"] == [contract["id"]]
    assert report["rag_source_ids"] == chat["recommendations"][0]["supporting_evidence_ids"]
    export = Document(BytesIO(client.get(report["download_url"]).content))
    text = " ".join(p.text for p in export.paragraphs)
    for phrase in [term, "Keep the blue design", "Check the recorded distribution."]:
        assert phrase in text

    # A correction invalidates every current view without deleting the saved report.
    post(
        base + "/confirm",
        json=dict(
            clauses=[
                dict(clause_id=clause["clause_id"], review_status="corrected", territory="Canada")
            ],
            confirm_all_remaining=False,
        ),
    )
    prior = client.get("/api/rights/" + result["request_id"]).json()
    assert prior["outdated"] and prior["overall_status"] == "Pending review"
    assert prior["original_status"] == "Clear based on available records"
    assert not client.get("/api/kb/chunks?project_id=p&source_type=rights_verification").json()
    assert not client.get("/api/recommendations?project_id=p").json()
    empty = post(
        "ai/chat",
        json=dict(project_id="p", query="What changed?", source_type="rights_verification"),
    )
    assert empty["insufficient_evidence"] and not empty["cited_sources"]
    revised = post("reports/generate", json=dict(project_id="p", asset_id=aid, format="docx"))
    assert revised["summary_json"]["overall_status"].endswith("verify again")
    assert not revised["rag_source_ids"]
