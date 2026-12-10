"""signals and open loops

What each analysis found that needs acting on, which way the analyzed mail went, and the queue built from it.
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.add_column("pipeline_result", sa.Column("direction", sa.Text(), nullable=False, server_default="in"))
    op.add_column("pipeline_result", sa.Column("signals", sa.Text(), nullable=False, server_default="{}"))
    op.create_table(
        "open_loop",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("loop_kind", sa.Text(), nullable=False),
        sa.Column("subtype", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("thread_key", sa.Text(), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("result_id", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("due", sa.Text(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("closed_reason", sa.Text(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("verdict_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_open_loop"),
        sa.UniqueConstraint("uuid", name="uq_open_loop_uuid"),
        sa.UniqueConstraint("fingerprint", name="uq_open_loop_fingerprint"),
    )
    op.create_index("ix_open_loop_mailbox_id", "open_loop", ["mailbox_id"])
    op.create_index("ix_open_loop_status", "open_loop", ["mailbox_id", "status"])


def downgrade() -> None:
    op.drop_table("open_loop")
    # Analyses of sent replies have no place in the older schema.
    op.execute("DELETE FROM pipeline_result WHERE direction = 'out'")
    op.drop_column("pipeline_result", "signals")
    op.drop_column("pipeline_result", "direction")
