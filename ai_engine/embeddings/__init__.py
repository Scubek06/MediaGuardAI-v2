"""Embeddings pipeline enforcing single pinned model BGE-M3 (FR-M5-01..08)."""

from ai_engine.embeddings.bge_m3 import (
    EMBEDDING_DIMENSION,
    PINNED_EMBEDDING_MODEL,
    cosine_similarity,
    l2_normalize,
    truncate_for_embedding,
)

__all__ = [
    "EMBEDDING_DIMENSION",
    "PINNED_EMBEDDING_MODEL",
    "cosine_similarity",
    "l2_normalize",
    "truncate_for_embedding",
]
