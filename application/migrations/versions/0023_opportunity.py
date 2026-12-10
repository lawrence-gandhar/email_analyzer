"""decisions about opportunities

The pipeline itself is worked out from loops, observations and the ledger. Downgrading drops every owner, type, date
and won or lost a person recorded.
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"


def upgrade() -> None:
    op.create_table(
        "opportunity",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("mailbox_id", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("service", sa.Text(), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("sale_type", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid"], name="fk_opportunity_mailbox_id",
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_opportunity"),
        sa.UniqueConstraint("uuid", name="uq_opportunity_uuid"),
    )
    op.create_index("ix_opportunity_mailbox_id", "opportunity", ["mailbox_id"])
    op.create_index("ix_opportunity_client", "opportunity", ["mailbox_id", "client"])


def downgrade() -> None:
    op.drop_table("opportunity")
