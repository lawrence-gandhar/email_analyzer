"""the ignore list

Additions only. Downgrading drops the list.
"""

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"


def upgrade() -> None:
    op.create_table(
        "ignore_rule",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uuid", sa.Text(), nullable=False),
        sa.Column("owner_username", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_ignore_rule"),
        sa.UniqueConstraint("uuid", name="uq_ignore_rule_uuid"),
        sa.UniqueConstraint("owner_username", "kind", "value", name="uq_ignore_rule_value"))
    op.create_index("ix_ignore_rule_owner_username", "ignore_rule", ["owner_username"])


def downgrade() -> None:
    op.drop_table("ignore_rule")
