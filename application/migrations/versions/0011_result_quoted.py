"""result quoted history

A reply carries the mails before it. A result keeps that earlier text apart from what the sender newly wrote (only
the new text is analyzed), and a hash of the new text so the same words are analyzed once.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    with op.batch_alter_table("pipeline_result") as table:
        table.add_column(sa.Column("quoted", sa.Text(), nullable=False, server_default=""))
        table.add_column(sa.Column("body_hash", sa.Text(), nullable=False, server_default=""))
    op.create_index("ix_pipeline_result_body_hash", "pipeline_result", ["mailbox_id", "body_hash"])


def downgrade() -> None:
    op.drop_index("ix_pipeline_result_body_hash", table_name="pipeline_result")
    with op.batch_alter_table("pipeline_result") as table:
        table.drop_column("body_hash")
        table.drop_column("quoted")
