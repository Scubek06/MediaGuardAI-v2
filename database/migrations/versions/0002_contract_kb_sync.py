"""Persist contract KB synchronization state and chunk confidentiality.

Revision ID: 0002_contract_kb_sync
Revises: 0001_initial_schema
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision: str = "0002_contract_kb_sync"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(bind: sa.Connection, table: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    kb_columns = _column_names(bind, "kb_chunks")
    contract_columns = _column_names(bind, "contracts")

    if "confidential" not in kb_columns:
        op.add_column(
            "kb_chunks",
            sa.Column("confidential", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    if "kb_sync_status" not in contract_columns:
        op.add_column(
            "contracts",
            sa.Column(
                "kb_sync_status",
                sa.String(length=32),
                nullable=False,
                server_default="pending_review",
            ),
        )
    if "kb_sync_error" not in contract_columns:
        op.add_column(
            "contracts",
            sa.Column("kb_sync_error", sa.Text(), nullable=True),
        )
    if "kb_synced_at" not in contract_columns:
        op.add_column(
            "contracts",
            sa.Column("kb_synced_at", sa.DateTime(timezone=True), nullable=True),
        )

    inspector = inspect(bind)
    kb_indexes = {index["name"] for index in inspector.get_indexes("kb_chunks")}
    if "ix_kb_chunks_project_confidential" not in kb_indexes:
        op.create_index(
            "ix_kb_chunks_project_confidential",
            "kb_chunks",
            ["project_id", "confidential"],
        )

    bind.execute(
        text(
            """
            UPDATE kb_chunks
            SET confidential = (
                SELECT media_assets.confidential
                FROM media_assets
                WHERE media_assets.id = kb_chunks.source_id
            )
            WHERE source_type = 'media_transcript'
              AND EXISTS (
                SELECT 1 FROM media_assets
                WHERE media_assets.id = kb_chunks.source_id
              )
            """
        )
    )
    bind.execute(
        text(
            """
            UPDATE kb_chunks
            SET confidential = (
                SELECT contracts.confidential
                FROM contracts
                WHERE contracts.id = kb_chunks.source_id
            )
            WHERE source_type = 'contract_clause'
              AND EXISTS (
                SELECT 1 FROM contracts
                WHERE contracts.id = kb_chunks.source_id
              )
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if "ix_kb_chunks_project_confidential" in {
        index["name"] for index in inspect(bind).get_indexes("kb_chunks")
    }:
        op.drop_index("ix_kb_chunks_project_confidential", table_name="kb_chunks")

    kb_columns = _column_names(bind, "kb_chunks")
    contract_columns = _column_names(bind, "contracts")
    if "confidential" in kb_columns:
        op.drop_column("kb_chunks", "confidential")
    if "kb_synced_at" in contract_columns:
        op.drop_column("contracts", "kb_synced_at")
    if "kb_sync_error" in contract_columns:
        op.drop_column("contracts", "kb_sync_error")
    if "kb_sync_status" in contract_columns:
        op.drop_column("contracts", "kb_sync_status")
