"""Adopt the existing logout table, or create it on a fresh database."""
import sqlalchemy as sa

from alembic import op

revision = "0001_revoked_tokens"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Earlier versions created this table with a SQL script. Preserve its rows.
    op.create_table(
        "revoked_tokens",
        sa.Column("token_id", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("token_id"),
        if_not_exists=True,
    )
    op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_revoked_tokens_expires_at", table_name="revoked_tokens")
    op.drop_table("revoked_tokens")
