"""Track knowledge-base article ingestion state.

Revision ID: 0005_kb_ingestion_status
Revises: 0004_remove_optional_indexes
"""

import sqlalchemy as sa

from alembic import op

revision = "0005_kb_ingestion_status"
down_revision = "0004_remove_optional_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kb_articles", sa.Column("ingestion_status", sa.String(length=20),
                                          nullable=False, server_default="pending"))


def downgrade() -> None:
    op.drop_column("kb_articles", "ingestion_status")
