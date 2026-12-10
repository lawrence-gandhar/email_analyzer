"""the client's addresses on the mail ledger

Rows that exist have none until their mailbox's next runs read the headers again. Downgrading drops the addresses.
"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"


def upgrade() -> None:
    op.add_column("mail_message", sa.Column("contact", sa.Text(), nullable=False, server_default=""))
    op.add_column("mail_message", sa.Column("recipients", sa.Text(), nullable=True))
    op.add_column("mail_message", sa.Column("sent_here", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for column in ("sent_here", "recipients", "contact"):
        op.drop_column("mail_message", column)
