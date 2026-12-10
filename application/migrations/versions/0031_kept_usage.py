"""what a deleted account's analyses cost

Downgrading drops it, and with it the only record of what deleted accounts spent.
"""

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"


def upgrade() -> None:
    op.create_table(
        "kept_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("owner_username", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("superseded", sa.Boolean(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost", sa.Numeric(14, 8), nullable=True),
        sa.Column("reused", sa.Boolean(), nullable=False),
        sa.Column("prompts", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_kept_usage"),
        sa.UniqueConstraint("uuid", name="uq_kept_usage_uuid"),
    )
    op.create_index("ix_kept_usage_owner_username", "kept_usage", ["owner_username"])


def downgrade() -> None:
    op.drop_table("kept_usage")
