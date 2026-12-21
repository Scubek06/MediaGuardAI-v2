"""Persist project audience history and existing entity traceability fields.

Revision ID: 0005_project_audience_traceability
Revises: 0004_otp_resend_limits
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0005_project_audience_traceability"
down_revision: str | Sequence[str] | None = "0004_otp_resend_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_VERIFICATION_FK_NAME = "fk_contracts_last_verification_result_id_verification_results"
_SQLITE_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
}


def _columns(bind: sa.Connection, table: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    # This revision exceeds Alembic's default VARCHAR(32) on PostgreSQL.
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)")

    project_columns = _columns(bind, "projects")
    for name in ("audience_insights_count", "open_conflicts_count"):
        if name not in project_columns:
            op.add_column(
                "projects",
                sa.Column(name, sa.Integer(), nullable=False, server_default="0"),
            )

    contract_columns = _columns(bind, "contracts")
    if "verified_at" not in contract_columns:
        op.add_column("contracts", sa.Column("verified_at", sa.DateTime(timezone=True)))
    if "last_verification_result_id" not in contract_columns:
        column = sa.Column("last_verification_result_id", sa.String(36), nullable=True)
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(
                "contracts",
                recreate="always",
                naming_convention=_SQLITE_NAMING_CONVENTION,
            ) as batch_op:
                batch_op.add_column(column)
                batch_op.create_foreign_key(
                    _VERIFICATION_FK_NAME,
                    "verification_results",
                    ["last_verification_result_id"],
                    ["id"],
                )
        else:
            op.add_column("contracts", column)
            op.create_foreign_key(
                _VERIFICATION_FK_NAME,
                "contracts",
                "verification_results",
                ["last_verification_result_id"],
                ["id"],
            )
    if "report_linkage_count" not in contract_columns:
        op.add_column(
            "contracts",
            sa.Column("report_linkage_count", sa.Integer(), nullable=False, server_default="0"),
        )

    if "audience_historical" not in inspect(bind).get_table_names():
        json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
        op.create_table(
            "audience_historical",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "content_id",
                sa.String(36),
                sa.ForeignKey("published_content.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("record_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("dataset_size", sa.Integer(), nullable=False),
            sa.Column("sentiment_distribution", json_type, nullable=False),
            sa.Column("topics", json_type, nullable=False),
            sa.Column("aspects", json_type, nullable=False),
            sa.Column("complaints", json_type, nullable=False),
            sa.Column("suggestions", json_type, nullable=False),
            sa.Column("language_mix", json_type, nullable=False),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("limitations", sa.Text(), nullable=True),
            sa.Column("provider", sa.String(64), nullable=False),
            sa.Column("model", sa.String(128), nullable=False),
            sa.Column("host", sa.String(128), nullable=False),
            sa.Column("degraded", sa.Boolean(), nullable=False),
        )
    indexes = {
        index["name"] for index in inspect(bind).get_indexes("audience_historical")
    }
    if "ix_audience_historical_content_id" not in indexes:
        op.create_index(
            "ix_audience_historical_content_id",
            "audience_historical",
            ["content_id"],
        )
    if "ix_audience_historical_record_date" not in indexes:
        op.create_index(
            "ix_audience_historical_record_date",
            "audience_historical",
            ["record_date"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "audience_historical" in tables:
        indexes = {
            index["name"] for index in inspect(bind).get_indexes("audience_historical")
        }
        for name in (
            "ix_audience_historical_record_date",
            "ix_audience_historical_content_id",
        ):
            if name in indexes:
                op.drop_index(name, table_name="audience_historical")
        op.drop_table("audience_historical")

    contract_columns = _columns(bind, "contracts")
    if "last_verification_result_id" in contract_columns:
        contract_foreign_keys = [
            constraint
            for constraint in inspect(bind).get_foreign_keys("contracts")
            if constraint["constrained_columns"] == ["last_verification_result_id"]
        ]
        contract_fields = {
            name
            for name in (
                "last_verification_result_id",
                "report_linkage_count",
                "verified_at",
            )
            if name in contract_columns
        }
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(
                "contracts",
                recreate="always",
                naming_convention=_SQLITE_NAMING_CONVENTION,
            ) as batch_op:
                for constraint in contract_foreign_keys:
                    batch_op.drop_constraint(
                        constraint["name"] or _VERIFICATION_FK_NAME,
                        type_="foreignkey",
                    )
                for name in contract_fields:
                    batch_op.drop_column(name)
        else:
            for constraint in contract_foreign_keys:
                if constraint["name"]:
                    op.drop_constraint(
                        constraint["name"],
                        "contracts",
                        type_="foreignkey",
                    )
            for name in contract_fields:
                op.drop_column("contracts", name)
    else:
        for name in ("report_linkage_count", "verified_at"):
            if name in contract_columns:
                op.drop_column("contracts", name)

    project_columns = _columns(bind, "projects")
    for name in ("open_conflicts_count", "audience_insights_count"):
        if name in project_columns:
            op.drop_column("projects", name)
