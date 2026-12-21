"""Initial PostgreSQL + pgvector schema covering all 21+ SRS tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

from app.db.base import Base
import app.models.entities  # noqa: F401

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        bind.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_kb_chunks_embedding_hnsw "
                "ON kb_chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )
        bind.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_contract_clauses_embedding_hnsw "
                "ON contract_clauses USING hnsw (embedding vector_cosine_ops)"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
