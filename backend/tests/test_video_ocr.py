from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from ai_engine.document_processing import video_ocr
from PIL import Image


def test_ocr_image_timeout_returns_degraded_empty_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    image_path = tmp_path / "sample.png"
    Image.new("RGB", (2, 2)).save(image_path)
    ocr = Mock(side_effect=RuntimeError("Tesseract process timeout"))
    monkeypatch.setattr(video_ocr.shutil, "which", lambda _: "tesseract")
    monkeypatch.setitem(sys.modules, "pytesseract", SimpleNamespace(image_to_string=ocr))

    with caplog.at_level(logging.WARNING, logger=video_ocr.__name__):
        result = video_ocr.VideoFrameProcessor.ocr_image(image_path)

    assert result is None
    assert ocr.call_args.kwargs["timeout"] == video_ocr.TESSERACT_TIMEOUT_SECONDS
    assert "Tesseract OCR timed out" in caplog.text
