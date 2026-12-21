"""Allow aggregate project review by named users."""
from alembic import op
from app.models.entities import ProjectShare

revision = "0006_project_shares"
down_revision = "0005_project_audience_traceability"


def upgrade() -> None:
    ProjectShare.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    ProjectShare.__table__.drop(op.get_bind(), checkfirst=True)
