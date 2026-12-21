"""Small deterministic acceptance fixtures, not a production accuracy estimate."""

from pathlib import Path
from typing import Any

import pytest
from ai_engine.document_processing.audience_nlp import normalize_and_preprocess_comments
from PIL import Image, ImageDraw, ImageFont

from app.agents.audience import AudienceIntelligenceAgent
from app.core.gateway.router import LLMGateway


async def test_local_scan(tmp_path: Path, test_settings: Any, monkeypatch: Any) -> None:
    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    monkeypatch.setattr("shutil.which", lambda _: None)
    settings = test_settings.model_copy(update={"degraded_mode": True})
    gateway = LLMGateway(settings=settings)
    image = Image.new("RGB", (720, 130), "white")
    font = ImageFont.load_default(size=50)
    ImageDraw.Draw(image).text((24, 24), "LICENSE INDIA 2027", font=font, fill="black")
    path = tmp_path / "terms.png"
    image.save(path)
    result = await gateway.ocr(file_path=path, confidential=True)
    assert result.provider == "local_rapidocr"
    assert "INDIA2027" in "".join(result.data["text"].upper().split())


async def test_local_comments(test_settings: Any) -> None:
    examples = [
        ("great", "positive"),
        ("bad", "negative"),
        ("movie", "neutral"),
        ("\u0905\u091a\u094d\u091b\u093e", "positive"),
        ("\u0916\u0930\u093e\u092c", "negative"),
        ("\u0c2c\u0c3e\u0c17\u0c41\u0c02\u0c26\u0c3f", "positive"),
        ("\u0c2c\u0c3e\u0c32\u0c47\u0c26\u0c41", "negative"),
    ]
    comments = [{"id": str(i), "text": t} for i, (t, _) in enumerate(examples)]
    rows = normalize_and_preprocess_comments(comments, source="inline", content_id="test")
    assert [row.sentiment for row in rows] == [label for _, label in examples]
    settings = test_settings.model_copy(update={"degraded_mode": True})
    agent = AudienceIntelligenceAgent(LLMGateway(settings=settings), settings)
    result = await agent.run(
        task_id="t", content_id="c", source="inline", raw_comments=comments, period="recent"
    )
    assert result["degraded"] and result["dataset_size"] == len(examples)


def test_topic_evidence():
    from app.agents.audience import recurring_topics

    rows = [
        dict(text=t, external_comment_id=i, sentiment=label)
        for i, (t, label) in enumerate(
            [
                ("Bad audio audio", "negative"),
                ("Love the audio", "positive"),
                ("Great music music", "positive"),
            ]
        )
    ]
    result = recurring_topics(rows)
    assert result["topics"] == ["audio"]
    assert result["aspects"] == [
        dict(aspect="audio", sentiment="mixed", mention_count=2, comment_ids=["0", "1"])
    ]
    assert not result["suggestions"]
