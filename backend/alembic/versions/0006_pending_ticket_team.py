"""Allow tickets to wait for AI classification before team routing.

Revision ID: 0006_pending_ticket_team
Revises: 0005_kb_ingestion_status

"""

import sqlalchemy as sa

from alembic import op

revision = "0006_pending_ticket_team"
down_revision = "0005_kb_ingestion_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("tickets", "team_id", nullable=True)
    op.create_index("uq_teams_name_lower", "teams", [sa.text("lower(name)")], unique=True)


def downgrade() -> None:
    op.drop_index("uq_teams_name_lower", table_name="teams")
    op.alter_column("tickets", "team_id", nullable=False)
