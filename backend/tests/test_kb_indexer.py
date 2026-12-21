"""Focused tests for safe, repeatable Knowledge Base source replacement."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.rights import (
    _reviewed_clause_terms,
    _reviewed_clause_text,
    _synchronize_approved_contract_clauses,
)
from app.db.base import Base
from app.models.entities import Contract, ContractClause, KBChunk
from app.rag.indexer import IndexDocument, KBIndexingError, KnowledgeBaseIndexer
from app.rag.retriever import HybridRetriever


class _EmbeddingGateway:
    def __init__(self, *, failure: Exception | None = None) -> None:
        self.failure = failure
        self.config = SimpleNamespace(settings=SimpleNamespace(default_timeout_seconds=1.0))

    async def embed(self, *, texts: list[str], confidential: bool = False) -> Any:
        if self.failure:
            raise self.failure
        return SimpleNamespace(
            data={
                "embedding_model": PINNED_EMBEDDING_MODEL,
                "embedding_host": "test-provider",
                "vectors": [[0.01] * 1024 for _ in texts],
            },
            host="test-provider",
            degraded=False,
        )


class _StalledEmbeddingGateway:
    config = SimpleNamespace(settings=SimpleNamespace(default_timeout_seconds=0.01))

    async def embed(self, *, texts: list[str], confidential: bool = False) -> Any:
        await asyncio.Event().wait()


def _chunk(
    text_value: str,
    *,
    source_id: str = "contract-1",
    project_id: str = "project-1",
    confidential: bool = True,
) -> KBChunk:
    return KBChunk(
        project_id=project_id,
        source_type="contract_clause",
        source_id=source_id,
        confidential=confidential,
        chunk_index=0,
        text=text_value,
        metadata_json={"review_status": "confirmed"},
        embedding=[0.01] * 1024,
        embedding_model=PINNED_EMBEDDING_MODEL,
        embedding_host="test-provider",
    )


def test_reviewed_clause_index_text_includes_corrected_terms_and_source_reference() -> None:
    clause = ContractClause(
        contract_id="contract-1",
        clause_type="territory",
        clause_text="Original span",
        span="Original span",
        page_number=4,
        territory="Canada",
        commercial_rights=False,
        review_status="corrected",
    )

    text_value = _reviewed_clause_text(clause, _reviewed_clause_terms(clause))

    assert "Territory: Canada" in text_value
    assert "Commercial rights: not allowed" in text_value
    assert "Source span (page 4): Original span" in text_value


@pytest.mark.asyncio
async def test_contract_sync_indexes_only_reviewed_current_clause_versions(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'kb.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory() as session:
            contract = Contract(
                id="contract-1",
                project_id="project-1",
                title="Sample licence",
                filename="licence.pdf",
                file_path="",
                checksum_sha256="a" * 64,
                confidential=True,
                kb_sync_status="pending_review",
            )
            reviewed = ContractClause(
                id="clause-reviewed",
                contract_id=contract.id,
                clause_type="territory",
                clause_text="Original territory",
                span="Original territory",
                page_number=2,
                territory="Canada",
                review_status="corrected",
            )
            unreviewed = ContractClause(
                id="clause-unreviewed",
                contract_id=contract.id,
                clause_type="commercial",
                clause_text="Unreviewed term",
                span="Unreviewed term",
                page_number=3,
                review_status="extracted",
            )
            session.add_all([contract, reviewed, unreviewed])
            await session.flush()

            error = await _synchronize_approved_contract_clauses(
                session,
                contract,
                [reviewed, unreviewed],
                _EmbeddingGateway(),
            )
            assert error is None
            assert contract.kb_sync_status == "synced"
            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == contract.id)))
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert rows[0].metadata_json["review_status"] == "corrected"
            assert "Territory: Canada" in rows[0].text
            assert "Unreviewed term" not in rows[0].text

            error = await _synchronize_approved_contract_clauses(
                session,
                contract,
                [reviewed],
                _EmbeddingGateway(failure=RuntimeError("provider offline")),
            )
            assert error is not None
            assert contract.kb_sync_status == "failed"
            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == contract.id)))
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert "Territory: Canada" in rows[0].text

            error = await _synchronize_approved_contract_clauses(
                session,
                contract,
                [unreviewed],
                _EmbeddingGateway(),
            )
            assert error is None
            assert contract.kb_sync_status == "pending_review"
            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == contract.id)))
                .scalars()
                .all()
            )
            assert rows == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_retrieval_requires_synced_contract_and_enforces_project_confidentiality(
    tmp_path,
) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'kb.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory() as session:
            session.add_all(
                [
                    Contract(
                        id="synced-contract",
                        project_id="project-1",
                        title="Synced",
                        filename="synced.pdf",
                        file_path="",
                        checksum_sha256="a" * 64,
                        confidential=True,
                        kb_sync_status="synced",
                    ),
                    Contract(
                        id="pending-contract",
                        project_id="project-1",
                        title="Pending",
                        filename="pending.pdf",
                        file_path="",
                        checksum_sha256="b" * 64,
                        confidential=False,
                        kb_sync_status="pending_review",
                    ),
                    Contract(
                        id="other-project-contract",
                        project_id="project-2",
                        title="Other project",
                        filename="other.pdf",
                        file_path="",
                        checksum_sha256="c" * 64,
                        confidential=False,
                        kb_sync_status="synced",
                    ),
                ]
            )
            session.add_all(
                [
                    _chunk("synced evidence", source_id="synced-contract"),
                    KBChunk(
                        project_id="project-1",
                        source_type="contract_clause",
                        source_id="pending-contract",
                        confidential=False,
                        chunk_index=0,
                        text="unreviewed evidence",
                        metadata_json={},
                        embedding=[0.01] * 1024,
                        embedding_model=PINNED_EMBEDDING_MODEL,
                        embedding_host="test-provider",
                    ),
                    KBChunk(
                        project_id="project-2",
                        source_type="contract_clause",
                        source_id="other-project-contract",
                        confidential=False,
                        chunk_index=0,
                        text="other project evidence",
                        metadata_json={},
                        embedding=[0.01] * 1024,
                        embedding_model=PINNED_EMBEDDING_MODEL,
                        embedding_host="test-provider",
                    ),
                ]
            )
            await session.commit()

            retriever = HybridRetriever(_EmbeddingGateway())
            visible, _ = await retriever.retrieve(
                session,
                project_id="project-1",
                query="license terms",
                allow_confidential=True,
            )
            hidden, _ = await retriever.retrieve(
                session,
                project_id="project-1",
                query="license terms",
                allow_confidential=False,
            )

            assert [chunk.text for chunk in visible] == ["synced evidence"]
            assert hidden == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_embedding_failure_preserves_existing_source_chunks(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'kb.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory() as session:
            session.add(_chunk("previous approved clause"))
            await session.commit()

            indexer = KnowledgeBaseIndexer(_EmbeddingGateway(failure=RuntimeError("offline")))
            with pytest.raises(
                KBIndexingError,
                match="existing Knowledge Base entries were preserved",
            ):
                await indexer.replace_source_chunks(
                    session,
                    project_id="project-1",
                    source_type="contract_clause",
                    source_id="contract-1",
                    documents=[IndexDocument("corrected clause")],
                    confidential=True,
                )

            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == "contract-1")))
                .scalars()
                .all()
            )
            assert [row.text for row in rows] == ["previous approved clause"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_embedding_timeout_preserves_existing_source_chunks(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'kb-timeout.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory() as session:
            session.add(_chunk("previous approved clause"))
            await session.commit()

            indexer = KnowledgeBaseIndexer(_StalledEmbeddingGateway())
            with pytest.raises(KBIndexingError, match="timed out"):
                await indexer.replace_source_chunks(
                    session,
                    project_id="project-1",
                    source_type="contract_clause",
                    source_id="contract-1",
                    documents=[IndexDocument("replacement clause")],
                    confidential=True,
                )

            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == "contract-1")))
                .scalars()
                .all()
            )
            assert [row.text for row in rows] == ["previous approved clause"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_database_failure_rolls_back_replacement_and_retry_is_idempotent(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'kb.db'}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory() as session:
            session.add(_chunk("previous approved clause"))
            await session.commit()
            await session.execute(
                text(
                    """
                    CREATE TRIGGER reject_kb_insert
                    BEFORE INSERT ON kb_chunks
                    BEGIN
                        SELECT RAISE(FAIL, 'test database failure');
                    END
                    """
                )
            )
            await session.commit()

            indexer = KnowledgeBaseIndexer(_EmbeddingGateway())
            with pytest.raises(
                KBIndexingError,
                match="previous Knowledge Base entries were preserved",
            ):
                await indexer.replace_source_chunks(
                    session,
                    project_id="project-1",
                    source_type="contract_clause",
                    source_id="contract-1",
                    documents=[IndexDocument("corrected clause")],
                    confidential=True,
                )

            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == "contract-1")))
                .scalars()
                .all()
            )
            assert [row.text for row in rows] == ["previous approved clause"]

            await session.execute(text("DROP TRIGGER reject_kb_insert"))
            await session.commit()
            await indexer.replace_source_chunks(
                session,
                project_id="project-1",
                source_type="contract_clause",
                source_id="contract-1",
                documents=[IndexDocument("corrected clause")],
                confidential=True,
            )
            await session.commit()
            await indexer.replace_source_chunks(
                session,
                project_id="project-1",
                source_type="contract_clause",
                source_id="contract-1",
                documents=[IndexDocument("corrected clause")],
                confidential=True,
            )
            await session.commit()

            rows = (
                (await session.execute(select(KBChunk).where(KBChunk.source_id == "contract-1")))
                .scalars()
                .all()
            )
            assert [row.text for row in rows] == ["corrected clause"]
    finally:
        await engine.dispose()
