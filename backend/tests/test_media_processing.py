import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from ai_engine.document_processing.audio import AudioExtractor
from ai_engine.document_processing.doc_extractor import PyMuPDFDocxTesseractExtractor
from ai_engine.document_processing.video_ocr import SimilarityService, VideoFrameProcessor
from docx import Document
from PIL import Image

from app.agents.rights_doc import RightsDocumentAnalysisAgent
from test_media_visual_summary import agent


async def test_mixed_pdf_ocr_preserves_page_and_confidentiality(tmp_path: Path) -> None:
    fitz = pytest.importorskip("fitz")
    path = tmp_path / "mixed.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((30, 50), "Main agreement")
        doc.new_page().draw_rect((20, 20, 50, 50))
        doc.new_page().insert_text((30, 50), "Final conditions")
        doc.save(str(path))
    calls = []

    async def ocr(file_path: Path, confidential: bool) -> Any:
        with Image.open(file_path) as im:
            calls.append((im.format, confidential))
        return SimpleNamespace(
            model="ocr",
            host="test",
            provider="local",
            data={"text": "Annex: no broadcast"},
            degraded=False,
        )

    result = await PyMuPDFDocxTesseractExtractor().extract(
        path, confidential=True, gateway=SimpleNamespace(ocr=ocr)
    )
    assert calls == [("PNG", True)]
    assert [(p.page_number, p.text) for p in result.pages] == [
        (1, "Main agreement"),
        (2, "Annex: no broadcast"),
        (3, "Final conditions"),
    ]
    assert not result.degraded
    result = await PyMuPDFDocxTesseractExtractor().extract(
        path, confidential=True, gateway=SimpleNamespace()
    )
    assert result.degraded and len(result.pages) == 3


async def test_docx_fallback_rejects_fabricated_span(tmp_path: Path) -> None:
    doc = Document()
    doc.add_paragraph("Licence expires 2026-12-31.")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Commercial use is prohibited."
    doc.add_page_break()
    doc.add_paragraph("Amendment: worldwide except India. No YouTube. 2026-02-30")
    file = tmp_path / "license.docx"
    doc.save(str(file))

    async def generate_json(**kwargs: Any) -> Any:
        return SimpleNamespace(
            data=kwargs["schema_model"](clauses=[dict(text_span="Fake grant")]),
            provider="test",
            host="test",
            model="test",
            degraded=False,
            fallback_events=[],
            confidence_note=None,
        )

    source = RightsDocumentAnalysisAgent(SimpleNamespace(generate_json=generate_json), None)
    state = await source._node_extract_document({"file_path": str(file), "confidential": True})
    result = await source._node_extract_clauses({**state, "contract_id": "c"})
    first, second, third = result["clauses"]
    assert first["end_date"] == "2026-12-31" and first["start_date"] is None
    assert second["commercial_rights"] is False
    assert third["source_page"] == 2 and third["territory"] is None
    assert not third["permitted_media"] and third["restrictions"]
    assert result["degraded"] and "Fake grant" not in str(result)


async def test_partial_audio_failure_is_preserved(tmp_path: Path) -> None:
    media = agent()
    media.audio_extractor = SimpleNamespace(extract_and_chunk=lambda *_: ["first", "second"])

    async def transcribe(audio_path: str, confidential: bool) -> Any:
        if audio_path == "first":
            raise ValueError
        return SimpleNamespace(
            data={"segments": [{"start": 1, "end": 2, "text": "line"}]},
            provider="test",
            model="stt",
            host="test",
            degraded=False,
            fallback_events=[],
        )

    media.gateway = SimpleNamespace(transcribe=transcribe)
    result = await media._node_audio_and_stt(
        dict(file_type="audio", file_path="a.wav", audio_dir=str(tmp_path))
    )
    assert result["transcript_degraded"]
    assert result["transcript_segments"][0]["start"] == 301


def test_audio_fallback_compares_entire_file(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    f = tmp_path / "audio.wav"
    f.write_bytes(b"x" * 70000)
    service = SimilarityService()
    original = service.compute_audio_fingerprint(f)
    f.write_bytes(b"x" * 69999 + b"y")
    assert service.compare_audio_fingerprints(original, service.compute_audio_fingerprint(f)) == 0
    assert service.compare_audio_fingerprints(original, original) == 1
    assert service.compare_audio_fingerprints("", "") == 0


def test_real_audio_conversion(tmp_path: Path) -> None:
    pytest.importorskip("imageio_ffmpeg")
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setframerate(8000)
        w.setsampwidth(2)
        w.writeframes(bytes(8000 * 4 * 2))
    chunks = AudioExtractor().extract_and_chunk(path, tmp_path / "audio", max_chunk_seconds=1)
    assert len(chunks) == 2
    with wave.open(str(chunks[0])) as w:
        assert (w.getnchannels(), w.getframerate(), w.getnframes()) == (1, 16000, 16000)


def test_generated_video_samples_both_ends(tmp_path: Path) -> None:
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "scene.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (96, 64))
    for i in range(100):
        writer.write(np.full((64, 96, 3), i * 2, dtype=np.uint8))
    writer.release()
    frames = VideoFrameProcessor().process_video(path, tmp_path / "frames")
    assert frames[0].start_seconds == 0 and frames[-1].end_seconds == 10
    assert all(f.frame_path.is_file() for f in frames)
