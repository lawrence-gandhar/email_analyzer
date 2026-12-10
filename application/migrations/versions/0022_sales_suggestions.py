"""what the model suggests about a possible sale

Findings made before this have none until the email is analyzed again. Downgrading drops the columns.
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"

TABLES, COLUMNS = ("open_loop", "observation"), ("sale_type", "interest", "expected")


def upgrade() -> None:
    for table in TABLES:
        for column in COLUMNS:
            op.add_column(table, sa.Column(column, sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    for table in TABLES:
        for column in COLUMNS:
            op.drop_column(table, column)
