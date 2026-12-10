"""who looks after a waiting item

Existing loops start with nobody. Downgrading drops the column, and with it every named owner.
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.add_column("open_loop", sa.Column("owner", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("open_loop", "owner")
