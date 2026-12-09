"""result evidence

A stored result keeps the whole text the AI read, a summary, and for the sentiment and the category a reason and
the quotes that support it, so a person can check the AI against the email.
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"

COLUMNS = (("body", ""), ("summary", ""), ("sentiment_reason", ""), ("sentiment_evidence", "[]"),
           ("category_reason", ""), ("category_evidence", "[]"))


def upgrade() -> None:
    with op.batch_alter_table("pipeline_result") as table:
        for name, default in COLUMNS:
            table.add_column(sa.Column(name, sa.Text(), nullable=False, server_default=default))


def downgrade() -> None:
    with op.batch_alter_table("pipeline_result") as table:
        for name, _ in reversed(COLUMNS):
            table.drop_column(name)
