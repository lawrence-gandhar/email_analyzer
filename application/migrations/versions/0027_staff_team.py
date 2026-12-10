"""a team for each Staff account

Downgrading drops who was in which.
"""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"


def upgrade() -> None:
    op.add_column("staff", sa.Column("team", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("staff", "team")
