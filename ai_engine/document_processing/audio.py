"""Audio extraction and chunking for STT provider caps (FR-M2-01)."""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path


class AudioExtractor:
    """Extract mono 16 kHz WAV audio and split into bounded chunks for STT providers."""

    def extract_and_chunk(
        self,
        media_path: Path,
        output_dir: Path,
        *,
        max_chunk_seconds: int = 300,
    ) -> list[Path]:
        """Extract 16 kHz mono WAV audio and chunk if needed."""
        output_dir.mkdir(parents=True, exist_ok=True)
        extracted_wav = output_dir / f"{media_path.stem}_16k_mono.wav"

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            try:
                from imageio_ffmpeg import get_ffmpeg_exe

                ffmpeg = get_ffmpeg_exe()
            except (ImportError, RuntimeError):
                pass
        if ffmpeg:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(media_path),
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-vn",
                    str(extracted_wav),
                ],
                capture_output=True,
                text=False,
                timeout=120,
                check=False,
            )
            if proc.returncode == 0 and extracted_wav.exists():
                return self._split_wav(extracted_wav, output_dir, max_chunk_seconds)

        if media_path.suffix.lower() == ".wav":
            return self._split_wav(media_path, output_dir, max_chunk_seconds)

        # Try PyAV fallback when ffmpeg binary is absent on host
        try:
            import av

            container = av.open(str(media_path))
            audio_streams = [s for s in container.streams if s.type == "audio"]
            if not audio_streams:
                return []
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            with wave.open(str(extracted_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                for frame in container.decode(audio=0):
                    for resampled in resampler.resample(frame):
                        wf.writeframes(bytes(resampled.planes[0]))
            container.close()
            if extracted_wav.exists() and extracted_wav.stat().st_size > 44:
                return self._split_wav(extracted_wav, output_dir, max_chunk_seconds)
        except Exception:
            pass

        return []

    @staticmethod
    def _split_wav(wav_path: Path, output_dir: Path, max_chunk_seconds: int) -> list[Path]:
        try:
            with wave.open(str(wav_path), "rb") as wf:
                rate = wf.getframerate() or 16000
                channels = wf.getnchannels()
                width = wf.getsampwidth()
                total_frames = wf.getnframes()
                frames_per_chunk = max(1, rate * max_chunk_seconds)
                if total_frames <= frames_per_chunk:
                    return [wav_path]
                chunks: list[Path] = []
                idx = 0
                while wf.tell() < total_frames:
                    raw = wf.readframes(frames_per_chunk)
                    if not raw:
                        break
                    chunk_file = output_dir / f"{wav_path.stem}_chunk_{idx:03d}.wav"
                    with wave.open(str(chunk_file), "wb") as out_wf:
                        out_wf.setnchannels(channels)
                        out_wf.setsampwidth(width)
                        out_wf.setframerate(rate)
                        out_wf.writeframes(raw)
                    chunks.append(chunk_file)
                    idx += 1
                return chunks
        except Exception:
            return [wav_path]
