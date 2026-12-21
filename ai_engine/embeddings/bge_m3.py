"""Pinned BGE-M3 embedding normalization, truncation, and parity utilities."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

import numpy as np

PINNED_EMBEDDING_MODEL = "BAAI/bge-m3"
LEXICAL_MODEL = "local/lexical-projection-v1"
EMBEDDING_DIMENSION = 1024
DEFAULT_MAX_CHARS = 2048
DEFAULT_MAX_TOKENS = 512

_TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def truncate_for_embedding(
    text: str,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    """Deterministically truncate text in application code before sending to any host (FR-M5-03)."""
    cleaned = " ".join(text.strip().split())
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
    tokens = cleaned.split()
    if len(tokens) > max_tokens:
        cleaned = " ".join(tokens[:max_tokens])
    return cleaned


def l2_normalize(vector: Sequence[float]) -> list[float]:
    """L2-normalize an embedding vector in application code (FR-M5-03)."""
    arr = np.asarray(vector, dtype=np.float32)
    if arr.shape != (EMBEDDING_DIMENSION,):
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSION}-dim embedding vector, got shape {arr.shape}"
        )
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        # Avoid zero-vector division by returning unit basis vector
        out = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
        out[0] = 1.0
        return [float(x) for x in out.tolist()]
    normalized = arr / norm
    return [float(x) for x in normalized.tolist()]


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors (IT-07 parity check)."""
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def deterministic_lexical_projection(text: str) -> list[float]:
    """Offline degraded 1024-dim semantic-lexical projection when BGE-M3 weights are unavailable.

    Uses signed n-gram feature hashing projected into 1024 dimensions and L2-normalized.
    Marked explicitly as degraded fallback when SentenceTransformer weights are not cached locally.
    """
    truncated = truncate_for_embedding(text).lower()
    vec = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
    tokens = _TOKEN_PATTERN.findall(truncated)
    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 1.5))
    for i in range(len(tokens) - 1):
        features.append((f"bg:{tokens[i]}_{tokens[i + 1]}", 1.0))
    for i in range(max(0, len(truncated) - 2)):
        tri = truncated[i : i + 3]
        if tri.strip():
            features.append((f"c3:{tri}", 0.4))

    if not features:
        vec[0] = 1.0
        return [float(x) for x in vec.tolist()]

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        raw_int = int.from_bytes(digest, "little")
        idx = raw_int % EMBEDDING_DIMENSION
        sign = 1.0 if ((raw_int >> 11) & 1) == 0 else -1.0
        vec[idx] += sign * weight

    norm = math.sqrt(float(np.sum(vec * vec)))
    if norm <= 1e-12:
        vec[0] = 1.0
        return [float(x) for x in vec.tolist()]
    return [float(x) for x in (vec / norm).tolist()]
