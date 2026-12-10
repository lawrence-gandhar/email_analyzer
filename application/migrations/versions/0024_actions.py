"""next best actions

Raised by the rules from what is already stored, so a dropped table fills again at the next run. Downgrading loses who
was named, and what was marked done or dismissed.
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"


def upgrade() -> None:
    op.create_table(
        "action",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("due", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("evidence_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid"], name="fk_action_mailbox_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_action"),
        sa.UniqueConstraint("uuid", name="uq_action_uuid"),
    )
    op.create_index("ix_action_mailbox_id", "action", ["mailbox_id"])
    open_ones = sa.text("status = 'open'")
    op.create_index("uq_action_open", "action", ["mailbox_id", "client", "rule"], unique=True,
                    sqlite_where=open_ones, postgresql_where=open_ones)


def downgrade() -> None:
    op.drop_table("action")
