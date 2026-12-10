"""mail ledger

Who wrote to whom and when (no subjects or text), and on each mailbox whether to keep it and how far it has got.
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.create_table(
        "mail_message",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("thread_key", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("carries_quote", sa.Boolean(), nullable=False),
        sa.Column("has_attachment", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_mail_message"),
        sa.UniqueConstraint("uuid", name="uq_mail_message_uuid"),
        sa.UniqueConstraint("mailbox_id", "message_id", name="uq_mail_message_id"),
    )
    op.create_index("ix_mail_message_mailbox_id", "mail_message", ["mailbox_id"])
    op.create_index("ix_mail_message_thread", "mail_message", ["mailbox_id", "thread_key"])
    op.add_column("mailbox", sa.Column("track_loops", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("mailbox", sa.Column("ledger_state", sa.Text(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("mailbox", "ledger_state")
    op.drop_column("mailbox", "track_loops")
    op.drop_table("mail_message")
