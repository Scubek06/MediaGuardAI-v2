"""Technical media metadata extraction using ffprobe, ExifTool, OpenCV, Pillow, and wave."""

from __future__ import annotations

import json
import shutil
import subprocess
import wave
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image

from app.schemas.contracts import TechnicalMetadata


class TechnicalMetadataExtractor:
    """Extract duration, codec, resolution, fps, audio tracks, and creation date (FR-M1-03)."""

    def extract(self, file_path: Path, file_type: str) -> TechnicalMetadata:
        """Extract technical metadata using ffprobe/ExifTool with Python library fallbacks."""
        if shutil.which("ffprobe"):
            meta = self._extract_ffprobe(file_path)
            if meta is not None:
                return meta

        if file_type == "image":
            return self._extract_image(file_path)
        if file_type == "audio":
            return self._extract_audio(file_path)
        if file_type == "video":
            return self._extract_video_opencv(file_path)
        return TechnicalMetadata()

    def _extract_ffprobe(self, file_path: Path) -> TechnicalMetadata | None:
        try:
            proc = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(file_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return None
            info: dict[str, Any] = json.loads(proc.stdout)
            streams = info.get("streams", [])
            fmt = info.get("format", {})
            video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

            duration_raw = fmt.get("duration") or (video_stream or {}).get("duration")
            duration = round(float(duration_raw), 2) if duration_raw else None

            codec = None
            resolution = None
            fps = None
            if video_stream:
                codec = video_stream.get("codec_name")
                w = video_stream.get("width")
                h = video_stream.get("height")
                if w and h:
                    resolution = f"{w}x{h}"
                rate_str = str(video_stream.get("r_frame_rate", ""))
                if "/" in rate_str:
                    num, den = rate_str.split("/", 1)
                    if float(den) > 0:
                        fps = round(float(num) / float(den), 2)
            elif audio_streams:
                codec = audio_streams[0].get("codec_name")

            tags = fmt.get("tags", {})
            cdate = self._parse_date(tags.get("creation_time"))
            return TechnicalMetadata(
                duration_seconds=duration,
                codec=codec,
                resolution=resolution,
                frame_rate=fps,
                audio_tracks=len(audio_streams),
                creation_date=cdate,
            )
        except Exception:
            return None

    def _extract_image(self, file_path: Path) -> TechnicalMetadata:
        try:
            with Image.open(file_path) as img:
                w, h = img.size
                fmt = (img.format or file_path.suffix.lstrip(".")).lower()
                return TechnicalMetadata(
                    codec=fmt,
                    resolution=f"{w}x{h}",
                    audio_tracks=0,
                    creation_date=datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC),
                )
        except Exception:
            return TechnicalMetadata()

    def _extract_audio(self, file_path: Path) -> TechnicalMetadata:
        if file_path.suffix.lower() == ".wav":
            try:
                with wave.open(str(file_path), "rb") as wf:
                    frames = wf.getnframes()
                    rate = wf.getframerate() or 16000
                    channels = wf.getnchannels()
                    return TechnicalMetadata(
                        duration_seconds=round(frames / float(rate), 2),
                        codec="pcm_wav",
                        audio_tracks=channels,
                        creation_date=datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC),
                    )
            except Exception:
                pass
        return TechnicalMetadata(
            codec=file_path.suffix.lstrip(".").lower(),
            audio_tracks=1,
            creation_date=datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC),
        )

    def _extract_video_opencv(self, file_path: Path) -> TechnicalMetadata:
        try:
            import cv2

            cap = cv2.VideoCapture(str(file_path))
            if not cap.isOpened():
                return TechnicalMetadata()
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            cap.release()
            duration = round(frame_count / fps, 2) if fps > 0 and frame_count > 0 else None
            return TechnicalMetadata(
                duration_seconds=duration,
                codec=file_path.suffix.lstrip(".").lower(),
                resolution=f"{w}x{h}" if w and h else None,
                frame_rate=round(fps, 2) if fps > 0 else None,
                audio_tracks=None,
                creation_date=datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC),
            )
        except Exception:
            return TechnicalMetadata()

    @staticmethod
    def _parse_date(raw: Any) -> datetime | None:
        if not raw or not isinstance(raw, str):
            return None
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
