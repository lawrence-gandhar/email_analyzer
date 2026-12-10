"""result versions and cost

Every analysis of an email is now kept (all but the newest are `superseded`), and each says which model and prompt
versions made it, the tokens it used and what it cost. Rows already there keep empty values: they were never recorded.

Downgrading DELETES the superseded analyses, because the old shape allows one result per email.
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"

TEXT_COLUMNS = (("model", ""), ("model_version", ""), ("prompts", "{}"), ("analysis_key", ""), ("reused_from", ""))
CURRENT = "uq_pipeline_result_current"


def upgrade() -> None:
    with op.batch_alter_table("pipeline_result") as table:
        table.add_column(sa.Column("superseded", sa.Boolean(), nullable=False, server_default=sa.false()))
        for name, default in TEXT_COLUMNS:
            table.add_column(sa.Column(name, sa.Text(), nullable=False, server_default=default))
        table.add_column(sa.Column("input_tokens", sa.Integer(), nullable=True))
        table.add_column(sa.Column("output_tokens", sa.Integer(), nullable=True))
        table.add_column(sa.Column("cost", sa.Numeric(14, 8), nullable=True))
        table.drop_constraint("uq_pipeline_result_message", type_="unique")
    op.create_index(CURRENT, "pipeline_result", ["mailbox_id", "message_id"], unique=True,
                    postgresql_where=sa.text("superseded = false"), sqlite_where=sa.text("superseded = 0"))


def downgrade() -> None:
    op.drop_index(CURRENT, table_name="pipeline_result")
    results = sa.table("pipeline_result", sa.column("superseded", sa.Boolean()))
    op.execute(results.delete().where(results.c.superseded.is_(True)))
    with op.batch_alter_table("pipeline_result") as table:
        table.create_unique_constraint("uq_pipeline_result_message", ["mailbox_id", "message_id"])
        for name in ("superseded", "model", "model_version", "prompts", "analysis_key", "reused_from",
                     "input_tokens", "output_tokens", "cost"):
            table.drop_column(name)
