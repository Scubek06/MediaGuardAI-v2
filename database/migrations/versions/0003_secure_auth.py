"""Add email verification state and revocable opaque refresh sessions.

Revision ID: 0003_secure_auth
Revises: 0002_contract_kb_sync
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0003_secure_auth"
down_revision: str | Sequence[str] | None = "0002_contract_kb_sync"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    user_columns = {column["name"] for column in inspect(bind).get_columns("users")}
    columns = (
        ("email_verified_at", sa.DateTime(timezone=True), True),
        ("otp_hash", sa.String(64), True),
        ("otp_expires_at", sa.DateTime(timezone=True), True),
        ("otp_resend_after", sa.DateTime(timezone=True), True),
    )
    for name, column_type, nullable in columns:
        if name not in user_columns:
            op.add_column("users", sa.Column(name, column_type, nullable=nullable))
    if "otp_attempts" not in user_columns:
        op.add_column(
            "users",
            sa.Column("otp_attempts", sa.Integer(), nullable=False, server_default="0"),
        )

    tables = set(inspect(bind).get_table_names())
    if "refresh_sessions" not in tables:
        op.create_table(
            "refresh_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {index["name"] for index in inspect(bind).get_indexes("refresh_sessions")}
    if "ix_refresh_sessions_user_id" not in indexes:
        op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"])


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "refresh_sessions" in tables:
        indexes = {
            index["name"] for index in inspect(bind).get_indexes("refresh_sessions")
        }
        if "ix_refresh_sessions_user_id" in indexes:
            op.drop_index("ix_refresh_sessions_user_id", table_name="refresh_sessions")
        op.drop_table("refresh_sessions")
    user_columns = {column["name"] for column in inspect(bind).get_columns("users")}
    for name in (
        "otp_attempts",
        "otp_resend_after",
        "otp_expires_at",
        "otp_hash",
        "email_verified_at",
    ):
        if name in user_columns:
            op.drop_column("users", name)
