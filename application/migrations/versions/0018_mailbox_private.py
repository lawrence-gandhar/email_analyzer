"""private mailbox

The owner's switch that keeps a mailbox out of Management's view. Existing mailboxes are visible.
Downgrading drops the column, and with it every owner's choice: a later upgrade makes them all visible again.
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.add_column("mailbox", sa.Column("private", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("mailbox", "private")
