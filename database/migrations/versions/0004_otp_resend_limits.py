"""Track cumulative hourly OTP resends per user.

Revision ID: 0004_otp_resend_limits
Revises: 0003_secure_auth
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0004_otp_resend_limits"
down_revision: str | Sequence[str] | None = "0003_secure_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    user_columns = {column["name"] for column in inspect(bind).get_columns("users")}
    if "otp_resend_count" not in user_columns:
        op.add_column(
            "users",
            sa.Column("otp_resend_count", sa.Integer(), nullable=False, server_default="0"),
        )
    if "otp_resend_window_started_at" not in user_columns:
        op.add_column(
            "users",
            sa.Column(
                "otp_resend_window_started_at",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    user_columns = {column["name"] for column in inspect(bind).get_columns("users")}
    if "otp_resend_window_started_at" in user_columns:
        op.drop_column("users", "otp_resend_window_started_at")
    if "otp_resend_count" in user_columns:
        op.drop_column("users", "otp_resend_count")
