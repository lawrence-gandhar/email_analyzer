"""pipeline runs

A run's log lives in Redis while it goes and is kept here once it ends. A mailbox and a result remember the run
they belong to, so the page can open it.
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.create_table(
        "pipeline_run",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("owner_username", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("mailbox_name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("graph", sa.Text(), nullable=False),
        sa.Column("log", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid"], name="fk_pipeline_run_mailbox_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_pipeline_run"),
        sa.UniqueConstraint("uuid", name="uq_pipeline_run_uuid"),
    )
    op.create_index("ix_pipeline_run_owner_username", "pipeline_run", ["owner_username"])
    op.create_index("ix_pipeline_run_mailbox_id", "pipeline_run", ["mailbox_id"])
    op.add_column("mailbox", sa.Column("last_run_id", sa.Text(), nullable=True))
    op.add_column("pipeline_result", sa.Column("run_id", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("pipeline_result", "run_id")
    op.drop_column("mailbox", "last_run_id")
    op.drop_index("ix_pipeline_run_mailbox_id", table_name="pipeline_run")
    op.drop_index("ix_pipeline_run_owner_username", table_name="pipeline_run")
    op.drop_table("pipeline_run")
