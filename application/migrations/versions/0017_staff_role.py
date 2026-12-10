"""staff role

Whether a Staff account is also Management. Existing accounts stay plain Staff.
Downgrading drops the column, and with it who was Management.
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.add_column("staff", sa.Column("role", sa.Text(), nullable=False, server_default="staff"))


def downgrade() -> None:
    op.drop_column("staff", "role")
