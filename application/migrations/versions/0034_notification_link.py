"""where a notification leads

Additions only. Downgrading drops the links.
"""

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"


def upgrade() -> None:
    op.add_column("notification", sa.Column("link", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("notification", "link")
