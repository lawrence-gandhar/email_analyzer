"""prompt versions

The Admin's system prompts (empty mailbox_id) and each mailbox's own, every wording kept.
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.create_table(
        "prompt_version",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_prompt_version"),
        sa.UniqueConstraint("uuid", name="uq_prompt_version_uuid"),
        sa.UniqueConstraint("task", "mailbox_id", "version", name="uq_prompt_version_number"),
    )
    op.create_index("ix_prompt_version_mailbox_id", "prompt_version", ["mailbox_id"])


def downgrade() -> None:
    op.drop_table("prompt_version")
