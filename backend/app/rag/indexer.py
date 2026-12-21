"""Knowledge Base indexer using pinned BGE-M3 embeddings (FR-M5-01..03, FR-M5-07)."""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ai_engine.embeddings.bge_m3 import LEXICAL_MODEL, PINNED_EMBEDDING_MODEL
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.gateway.router import LLMGateway
from app.models.entities import KBChunk


class KBIndexingError(RuntimeError):
    """Actionable indexing failure; the prior source index remains unchanged."""


@dataclass(frozen=True)
class IndexDocument:
    """One text unit and its source-specific citation metadata."""

    text: str
    metadata_json: dict[str, Any] = field(default_factory=dict)


class KnowledgeBaseIndexer:
    """Chunks & indexes contracts, transcripts, and insights into kb_chunks."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    @staticmethod
    def chunk_text(text: str, *, max_chars: int = 900, overlap: int = 120) -> list[str]:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return []
        if len(cleaned) <= max_chars:
            return [cleaned]
        chunks: list[str] = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + max_chars)
            chunks.append(cleaned[start:end])
            if end >= len(cleaned):
                break
            start = max(0, end - overlap)
        return chunks

    async def index_source(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        source_type: str,
        source_id: str,
        text: str,
        content_id: str | None = None,
        document_type: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        confidential: bool = False,
    ) -> list[KBChunk]:
        """Embed text, then atomically replace all chunks for this source."""
        documents = [IndexDocument(chunk, metadata_json or {}) for chunk in self.chunk_text(text)]
        return await self.replace_source_chunks(
            session,
            project_id=project_id,
            source_type=source_type,
            source_id=source_id,
            content_id=content_id,
            document_type=document_type,
            documents=documents,
            confidential=confidential,
        )

    async def replace_source_chunks(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        source_type: str,
        source_id: str,
        documents: list[IndexDocument],
        content_id: str | None = None,
        document_type: str | None = None,
        confidential: bool = False,
    ) -> list[KBChunk]:
        """Prepare and validate embeddings before atomically replacing a source index."""
        prepared: list[IndexDocument] = []
        for document in documents:
            for text in self.chunk_text(document.text):
                prepared.append(IndexDocument(text, document.metadata_json))

        await session.flush()
        vectors: list[list[float]] = []
        stored_model = PINNED_EMBEDDING_MODEL
        embedding_host = "localhost"
        if prepared:
            try:
                embedding_result = await asyncio.wait_for(
                    self.gateway.embed(
                        texts=[item.text for item in prepared],
                        confidential=confidential,
                    ),
                    timeout=self.gateway.config.settings.default_timeout_seconds,
                )
            except TimeoutError as exc:
                raise KBIndexingError(
                    "Embedding preparation timed out; existing Knowledge Base entries were "
                    "preserved. Retry synchronization when the embedding provider is available."
                ) from exc
            except Exception as exc:
                raise KBIndexingError(
                    "Embedding preparation failed; existing Knowledge Base entries were "
                    "preserved. Retry synchronization when the embedding provider is available."
                ) from exc

            embedding_model = embedding_result.data.get("embedding_model")
            if embedding_result.data.get("lexical_fallback"):
                stored_model = LEXICAL_MODEL
            raw_vectors = embedding_result.data.get("vectors")
            if embedding_model != PINNED_EMBEDDING_MODEL:
                raise KBIndexingError(
                    f"Embedding model mismatch: expected {PINNED_EMBEDDING_MODEL}; "
                    f"received {embedding_model!r}. Existing entries were preserved."
                )
            if not isinstance(raw_vectors, list) or len(raw_vectors) != len(prepared):
                raise KBIndexingError(
                    "Embedding provider returned an incomplete vector set; existing Knowledge "
                    "Base entries were preserved. Retry synchronization."
                )

            for index, raw_vector in enumerate(raw_vectors):
                if not isinstance(raw_vector, (list, tuple)):
                    raise KBIndexingError(
                        f"Embedding {index} is not a vector; existing entries were preserved."
                    )
                try:
                    vector = [float(value) for value in raw_vector]
                except (TypeError, ValueError, OverflowError) as exc:
                    raise KBIndexingError(
                        f"Embedding {index} contains a non-numeric value; existing entries "
                        "were preserved."
                    ) from exc
                if len(vector) != 1024 or not all(math.isfinite(value) for value in vector):
                    raise KBIndexingError(
                        f"Embedding {index} must contain 1024 finite values; existing entries "
                        "were preserved."
                    )
                vectors.append(vector)
            embedding_host = str(
                embedding_result.data.get("embedding_host") or embedding_result.host
            )

        try:
            async with session.begin_nested():
                existing = (
                    (
                        await session.execute(
                            select(KBChunk).where(
                                KBChunk.project_id == project_id,
                                KBChunk.source_type == source_type,
                                KBChunk.source_id == source_id,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                now = datetime.now(UTC)
                created = [
                    KBChunk(
                        project_id=project_id,
                        source_type=source_type,
                        source_id=source_id,
                        content_id=content_id,
                        document_type=document_type,
                        confidential=confidential,
                        chunk_index=index,
                        text=document.text,
                        metadata_json=document.metadata_json,
                        embedding=vector,
                        embedding_model=stored_model,
                        embedding_host=embedding_host,
                        embedded_at=now,
                    )
                    for index, (document, vector) in enumerate(zip(prepared, vectors, strict=True))
                ]
                session.add_all(created)
                await session.flush()
                for row in existing:
                    await session.delete(row)
                await session.flush()
        except SQLAlchemyError as exc:
            raise KBIndexingError(
                "Database synchronization failed; the previous Knowledge Base entries were "
                "preserved. Retry synchronization."
            ) from exc

        return created
