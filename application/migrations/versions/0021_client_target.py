"""a client's own reply target

Clients without one follow the general value on Settings. Downgrading drops the table and every value set.
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade() -> None:
    op.create_table(
        "client_target",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("reply_hours", sa.Integer(), nullable=False),
        sa.Column("set_by", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_client_target"),
        sa.UniqueConstraint("client", name="uq_client_target_client"),
    )


def downgrade() -> None:
    op.drop_table("client_target")
