from types import SimpleNamespace
from typing import Any

from app.agents.insight_rag import InsightRecommendationAgent


async def test_recommendations_require_individual_support() -> None:
    quote = "Do not distribute outside India."
    ids = ["a", "b"]

    async def reply(**kwargs: Any) -> Any:
        data = kwargs["schema_model"](
            answer="Review distribution.",
            cited_evidence_ids=ids,
            recommendations=[
                dict(text="Check Canada", evidence_id="a", quote=quote),
                dict(text="Unsupported", evidence_id="b", quote=quote),
                dict(text="Invented", evidence_id="a", quote="Unrestricted distribution"),
            ],
        )
        return SimpleNamespace(
            data=data,
            provider="test",
            model="test",
            host="test",
            degraded=False,
            fallback_events=[],
        )

    agent = object.__new__(InsightRecommendationAgent)
    agent.gateway = SimpleNamespace(generate_json=reply)
    chunks = [
        dict(chunk_id=k, text=t, source_type="project_doc", source_id=k, score=0.9)
        for k, t in [("a", quote), ("b", "Music agreement")]
    ]
    result = await agent._node_generate_answer({"query": "Where?", "retrieved_chunks": chunks})
    assert [r["supporting_evidence_ids"] for r in result["recommendations"]] == [["a"]]
    ids.append("invented")
    result = await agent._node_generate_answer({"query": "Where?", "retrieved_chunks": chunks})
    assert result["insufficient_evidence"]
    assert not result["cited_sources"]
