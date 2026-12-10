"""cleared usage

The cost figures of analyses a Staff member deleted. No subject, sender, text or Message-ID.
Downgrading drops them, and the Usage totals lose what was deleted.
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.create_table(
        "cleared_usage",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name="pk_cleared_usage"),
        sa.UniqueConstraint("uuid", name="uq_cleared_usage_uuid"),
        sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid"], name="fk_cleared_usage_mailbox_id",
                                ondelete="CASCADE"),
    )
    op.create_index("ix_cleared_usage_mailbox_id", "cleared_usage", ["mailbox_id"])


def downgrade() -> None:
    op.drop_table("cleared_usage")
