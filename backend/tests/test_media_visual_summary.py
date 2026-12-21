from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.agents.media_analysis import (
    MEDIA_CONTENT_SUMMARY_SYSTEM_PROMPT,
    MediaAnalysisAgent,
    _MediaProfileLLMOutput,
)
from app.api.routes.media import _validate_saved_visual_upload
from app.core.exceptions import ValidationAppError


class MockVisionGateway:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    async def generate_json(self, **kwargs):
        call_record = dict(kwargs)
        call_record["image_sizes"] = []
        for image_path in kwargs.get("image_paths") or []:
            with Image.open(image_path) as image:
                call_record["image_sizes"].append(image.size)
        self.calls.append(call_record)
        if self.error:
            raise self.error
        return self.result


def provider_result(summary="A clear landscape view.", degraded=False, provider="gemini"):
    return SimpleNamespace(
        data=_MediaProfileLLMOutput(summary=summary, detected_elements=[]),
        provider=provider,
        model="gemini-3.5-flash-lite",
        host="cloud_google_ai_studio",
        degraded=degraded,
        confidence_note=None,
        fallback_events=[],
    )


def agent():
    return MediaAnalysisAgent(
        gateway=MockVisionGateway(),
        settings=SimpleNamespace(storage_root=Path(".")),
    )


@pytest.mark.asyncio
async def test_image_summary_invokes_vision_and_exposes_fields(tmp_path):
    image = tmp_path / "photo.jpg"
    with Image.new("RGB", (3000, 1500), "red") as img:
        img.save(image, format="JPEG")
    gateway = MockVisionGateway(provider_result("A red bicycle beside a wall."))
    media_agent = agent()
    media_agent.gateway = gateway

    state = {
        "asset_id": "asset-image",
        "title": "Bike",
        "file_type": "image",
        "file_path": str(image),
        "frames_dir": str(tmp_path / "frames"),
        "technical_metadata": {"duration_seconds": None, "resolution": "800x600"},
        "scenes": [],
        "transcript_segments": [],
        "similarity_matches": [],
        "fallback_events": [],
    }

    result = await media_agent._node_synthesize_inventory(state)
    profile = result["content_profile"]

    assert gateway.calls
    prepared_paths = gateway.calls[0]["image_paths"]
    assert len(prepared_paths) == 1
    assert prepared_paths[0] != image
    assert gateway.calls[0]["image_sizes"] == [(2048, 1024)]
    assert not prepared_paths[0].exists()
    assert profile["summary"] == "A red bicycle beside a wall."
    assert profile["summary_basis"] == "full_image"
    assert profile["analysis_status"] == "completed"
    assert profile["summary_status"] == "completed"
    assert profile["vision_invoked"] is True
    system_prompt = gateway.calls[0]["system_prompt"]
    assert system_prompt == MEDIA_CONTENT_SUMMARY_SYSTEM_PROMPT
    assert "2-5 factual sentences" in system_prompt
    assert "Do not identify or infer people" in system_prompt
    assert "copyright" in system_prompt


@pytest.mark.asyncio
async def test_video_summary_uses_sampled_frames_notice_and_cleans_them(tmp_path):
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    frame = frames_dir / "scene_000.jpg"
    with Image.new("RGB", (640, 360), "blue") as img:
        img.save(frame, format="JPEG")
    gateway = MockVisionGateway(provider_result("A presenter speaks in an office."))
    media_agent = agent()
    media_agent.gateway = gateway

    state = {
        "asset_id": "asset-video",
        "title": "Talk",
        "file_type": "video",
        "file_path": str(tmp_path / "clip.mp4"),
        "frames_dir": str(frames_dir),
        "technical_metadata": {"duration_seconds": 12.5, "resolution": "1280x720"},
        "scenes": [
            {
                "scene_index": 0,
                "start_seconds": 0,
                "end_seconds": 12.5,
                "frame_path": str(frame),
                "ocr_text": "",
            }
        ],
        "transcript_segments": [],
        "similarity_matches": [],
        "fallback_events": [],
    }

    result = await media_agent._node_synthesize_inventory(state)
    profile = result["content_profile"]

    prepared_paths = gateway.calls[0]["image_paths"]
    assert len(prepared_paths) == 1
    assert not prepared_paths[0].exists()
    assert profile["summary_basis"] == "sampled_frames"
    assert "1 sampled frame" in profile["sampled_frames_notice"]
    assert profile["analysis_status"] == "completed"
    assert "sampled frames" in gateway.calls[0]["user_prompt"].lower()
    assert not frames_dir.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result,error",
    [
        (
            SimpleNamespace(
                data={"summary": "", "detected_elements": []},
                provider="gemini",
                model="gemini-3.5-flash-lite",
                host="cloud_google_ai_studio",
                degraded=False,
                confidence_note=None,
                fallback_events=[],
            ),
            None,
        ),
        (None, RuntimeError("provider key secret")),
    ],
)
async def test_visual_provider_failure_is_degraded_not_success(tmp_path, result, error):
    image = tmp_path / "photo.png"
    with Image.new("RGB", (100, 100), "green") as img:
        img.save(image, format="PNG")
    gateway = MockVisionGateway(result=result, error=error)
    media_agent = agent()
    media_agent.gateway = gateway

    state = {
        "asset_id": "asset-failed",
        "title": "Failed",
        "file_type": "image",
        "file_path": str(image),
        "frames_dir": str(tmp_path / "frames"),
        "technical_metadata": {"resolution": "100x100"},
        "scenes": [],
        "transcript_segments": [],
        "similarity_matches": [],
        "fallback_events": [],
    }

    result_state = await media_agent._node_synthesize_inventory(state)
    profile = result_state["content_profile"]

    assert profile["analysis_status"] == "degraded"
    assert "unavailable" in profile["summary"].lower()
    assert "secret" not in profile["summary"]
    assert profile["summary_status"] == "failed"
    assert result_state["degraded"] is True
    assert result_state["provider"] == "none"
    assert gateway.calls
    assert all(not path.exists() for path in gateway.calls[0]["image_paths"])


@pytest.mark.asyncio
async def test_valid_vision_summary_is_completed_when_stt_is_degraded(tmp_path):
    image = tmp_path / "photo.jpg"
    with Image.new("RGB", (400, 300), "purple") as img:
        img.save(image, format="JPEG")

    gateway = MockVisionGateway(provider_result("A completed visual summary."))
    media_agent = agent()
    media_agent.gateway = gateway
    state = {
        "asset_id": "asset-stt-degraded",
        "title": "Mixed status",
        "file_type": "image",
        "file_path": str(image),
        "frames_dir": str(tmp_path / "frames"),
        "technical_metadata": {"resolution": "400x300"},
        "scenes": [],
        "transcript_segments": [],
        "transcript_degraded": True,
        "ocr_degraded": False,
        "similarity_matches": [],
        "fallback_events": [],
    }

    result_state = await media_agent._node_synthesize_inventory(state)
    profile = result_state["content_profile"]

    assert profile["summary_status"] == "completed"
    assert profile["summary"] == "A completed visual summary."
    assert profile["analysis_status"] == "degraded"
    assert result_state["degraded"] is True
    assert not gateway.calls[0]["image_paths"][0].exists()


def test_corrupted_image_upload_is_rejected_and_cleanup_safe(tmp_path):
    corrupt = tmp_path / "corrupt.jpg"
    corrupt.write_bytes(b"\xff\xd8\xffnot-a-valid-image")

    with pytest.raises(ValidationAppError, match="corrupted or unsupported"):
        _validate_saved_visual_upload(corrupt, "image")
