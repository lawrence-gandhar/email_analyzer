"""each result's number on the mail server

So deleting it can move the mailbox's bookmark back. Rows that exist have none. Downgrading drops the numbers.
"""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"


def upgrade() -> None:
    op.add_column("pipeline_result", sa.Column("uid", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("pipeline_result", "uid")
