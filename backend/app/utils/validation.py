"""File upload validation (MIME/magic bytes, extension, size) and safe storage (FR-M1-04, IT-14)."""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from app.core.exceptions import ValidationAppError

MEDIA_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".mkv": ("video", "video/x-matroska"),
    ".webm": ("video", "video/webm"),
    ".avi": ("video", "video/x-msvideo"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".webp": ("image", "image/webp"),
    ".mp3": ("audio", "audio/mpeg"),
    ".wav": ("audio", "audio/wav"),
}

CONTRACT_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".webp": ("image", "image/webp"),
}

AUDIENCE_EXTENSIONS: dict[str, str] = {
    ".csv": "text/csv",
    ".json": "application/json",
}


@dataclass
class SavedUpload:
    """Validated and persisted local upload metadata."""

    original_filename: str
    extension: str
    category: str
    mime_type: str
    file_path: Path
    checksum_sha256: str
    size_bytes: int


def _verify_magic_bytes(ext: str, header: bytes) -> bool:
    """Validate file signature magic bytes to block spoofed extensions (IT-14)."""
    if len(header) < 4:
        return False
    if ext == ".pdf":
        return header.startswith(b"%PDF")
    if ext == ".docx":
        return header.startswith(b"PK\x03\x04")
    if ext in (".jpg", ".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    if ext == ".wav":
        return header.startswith(b"RIFF") and header[8:12] == b"WAVE"
    if ext == ".mp3":
        return header.startswith(b"ID3") or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)
    if ext in (".mp4", ".mov"):
        return b"ftyp" in header[:16] or header[:4] == b"\x00\x00\x00\x18" or b"moov" in header[:32]
    if ext in (".mkv", ".webm"):
        return header.startswith(b"\x1a\x45\xdf\xa3")
    if ext == ".avi":
        return header.startswith(b"RIFF") and header[8:12] == b"AVI "
    return True


def storage_path(output_dir: Path) -> Path:
    """Allow deeply nested project storage on Windows."""
    if os.name == "nt":
        # ReportLab and zipfile can hit MAX_PATH in nested storage directories.
        absolute = str(output_dir.resolve())
        prefix = "\\\\?\\"
        if not absolute.startswith(prefix):
            if absolute.startswith("\\\\"):
                absolute = "UNC\\" + absolute[2:]
            output_dir = Path(prefix + absolute)
    return output_dir


async def validate_and_save_upload(
    upload: UploadFile,
    *,
    storage_root: Path,
    project_id: str,
    subdir: str,
    allowed: dict[str, tuple[str, str]],
    max_size_bytes: int,
) -> SavedUpload:
    """Validate extension, size, and magic bytes, then stream into isolated project storage."""
    raw_name = Path(upload.filename or "upload.bin").name
    ext = Path(raw_name).suffix.lower()
    if ext not in allowed:
        supported = ", ".join(sorted(allowed.keys()))
        raise ValidationAppError(
            f"Unsupported file type '{ext or 'none'}'. Supported formats: {supported}.",
            details={"filename": raw_name, "supported_extensions": sorted(allowed.keys())},
        )

    category, mime_type = allowed[ext]
    target_dir = storage_path(storage_root / "projects" / project_id / subdir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{uuid.uuid4()}{ext}"
    size = 0
    digest = hashlib.sha256()
    try:
        with target_path.open("xb") as dest:
            while chunk := await upload.read(min(1024 * 1024, max_size_bytes - size + 1)):
                if size + len(chunk) > max_size_bytes:
                    raise ValidationAppError(
                        "Uploaded file exceeds maximum allowed size.",
                        details={"max_size_bytes": max_size_bytes},
                    )
                if not size and not _verify_magic_bytes(ext, chunk[:32]):
                    raise ValidationAppError(
                        f"File content signature does not match extension '{ext}'.",
                        details={"filename": raw_name, "extension": ext},
                    )
                size += len(chunk)
                digest.update(chunk)
                dest.write(chunk)
            if not size:
                raise ValidationAppError("Uploaded file is empty.", details={"filename": raw_name})
    except BaseException:
        target_path.unlink(missing_ok=True)
        raise
    checksum = digest.hexdigest()
    return SavedUpload(
        original_filename=raw_name,
        extension=ext,
        category=category,
        mime_type=mime_type,
        file_path=target_path,
        checksum_sha256=checksum,
        size_bytes=size,
    )
