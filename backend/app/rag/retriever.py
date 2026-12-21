"""Hybrid SQL + pgvector retriever with PostgreSQL cosine search and SQLite parity (FR-M5-04)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ai_engine.embeddings.bge_m3 import LEXICAL_MODEL, PINNED_EMBEDDING_MODEL, cosine_similarity
from pgvector.sqlalchemy import Vector
from sqlalchemy import select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.gateway.router import LLMGateway
from app.models.entities import KBChunk
from app.services.release_status import current_evidence


@dataclass
class RetrievedChunk:
    """Single retrieved KB chunk with similarity score and source provenance."""

    chunk_id: str
    source_type: str
    source_id: str
    content_id: str | None
    document_type: str | None
    text: str
    score: float
    embedding_model: str
    embedding_host: str
    metadata_json: dict[str, Any]
    confidential: bool


class HybridRetriever:
    """Combines SQL metadata filtering with pgvector cosine similarity search."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    async def retrieve(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        query: str,
        top_k: int = 5,
        source_type: str | None = None,
        content_id: str | None = None,
        document_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        confidential: bool = False,
        allow_confidential: bool = False,
    ) -> tuple[list[RetrievedChunk], dict[str, Any]]:
        """Return filtered vector matches, skipping embeddings for an empty project index."""
        stmt = select(KBChunk).where(
            await current_evidence(session, project_id),
            KBChunk.embedding_model.in_([PINNED_EMBEDDING_MODEL, LEXICAL_MODEL]),
        )
        if not allow_confidential:
            stmt = stmt.where(KBChunk.confidential.is_(False))
        if source_type:
            stmt = stmt.where(KBChunk.source_type == source_type)
        if content_id:
            stmt = stmt.where(KBChunk.content_id == content_id)
        if document_type:
            stmt = stmt.where(KBChunk.document_type == document_type)
        if date_from:
            stmt = stmt.where(KBChunk.created_at >= date_from)
        if date_to:
            stmt = stmt.where(KBChunk.created_at <= date_to)

        candidate_id = (
            await session.execute(stmt.with_only_columns(KBChunk.id).limit(1))
        ).scalar_one_or_none()
        if candidate_id is None:
            return [], {
                "embedding_model": PINNED_EMBEDDING_MODEL,
                "embedding_host": "not_required",
                "degraded": False,
            }

        emb_res = await self.gateway.embed(texts=[query], confidential=confidential)
        actual_model = (
            LEXICAL_MODEL if emb_res.data.get("lexical_fallback") else PINNED_EMBEDDING_MODEL
        )
        stmt = stmt.where(KBChunk.embedding_model == actual_model)
        raw_vectors = emb_res.data.get("vectors")
        if (
            not isinstance(raw_vectors, list)
            or not raw_vectors
            or not isinstance(raw_vectors[0], list)
        ):
            raise ValueError("Embedding provider returned no query vector.")
        query_vec = [float(value) for value in raw_vectors[0]]

        bind = session.get_bind()
        is_pg = bind is not None and bind.dialect.name == "postgresql"

        scored: list[RetrievedChunk] = []
        if is_pg:
            dist_expr = type_coerce(KBChunk.embedding, Vector(1024)).cosine_distance(query_vec)
            pg_stmt = stmt.add_columns(dist_expr.label("distance")).order_by(dist_expr).limit(top_k)
            rows = (await session.execute(pg_stmt)).all()
            for chunk, distance in rows:
                sim = max(0.0, round(1.0 - float(distance), 4))
                scored.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        source_type=chunk.source_type,
                        source_id=chunk.source_id,
                        content_id=chunk.content_id,
                        document_type=chunk.document_type,
                        text=chunk.text,
                        score=sim,
                        embedding_model=chunk.embedding_model,
                        embedding_host=chunk.embedding_host,
                        metadata_json=chunk.metadata_json,
                        confidential=chunk.confidential,
                    )
                )
        else:
            candidates = (await session.execute(stmt)).scalars().all()
            for chunk in candidates:
                sim = round(cosine_similarity(query_vec, chunk.embedding), 4)
                scored.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        source_type=chunk.source_type,
                        source_id=chunk.source_id,
                        content_id=chunk.content_id,
                        document_type=chunk.document_type,
                        text=chunk.text,
                        score=sim,
                        embedding_model=chunk.embedding_model,
                        embedding_host=chunk.embedding_host,
                        metadata_json=chunk.metadata_json,
                        confidential=chunk.confidential,
                    )
                )
            scored.sort(key=lambda item: item.score, reverse=True)
            scored = scored[:top_k]

        audit = {
            "embedding_model": actual_model,
            "embedding_host": emb_res.data.get("embedding_host", emb_res.host),
            "degraded": emb_res.degraded,
        }
        return scored, audit
