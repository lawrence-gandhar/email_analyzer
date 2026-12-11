"""the client list and what is held of a removed client

Additions only. Downgrading drops the list and, with it, the data of clients waiting to be restored.
"""

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"


def _own(table: str) -> list:
    return [sa.Column("id", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
            sa.Column("uuid", sa.Text(), nullable=False),
            sa.UniqueConstraint("uuid", name=f"uq_{table}_uuid")]


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _moment(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _of_client(table: str) -> list:
    return [_text("client_id"), sa.ForeignKeyConstraint(["client_id"], ["client.uuid"], ondelete="CASCADE",
                                                        name=f"fk_{table}_client_id")]


def upgrade() -> None:
    op.create_table(
        "client", *_own("client"), _text("owner_username"), _text("name"), _text("status"),
        sa.Column("retention_amount", sa.Integer(), nullable=False), _text("retention_unit"),
        _moment("removed_at", True), _moment("purge_at", True), _text("bookmarks"), _moment("created_at"),
        _moment("updated_at"), sa.UniqueConstraint("owner_username", "name", name="uq_client_name"),
    )
    op.create_index("ix_client_owner_username", "client", ["owner_username"])
    op.create_table(
        "client_email", *_own("client_email"), *_of_client("client_email"), _text("owner_username"), _text("address"),
        sa.UniqueConstraint("owner_username", "address", name="uq_client_email_address"),
    )
    op.create_index("ix_client_email_client_id", "client_email", ["client_id"])
    op.create_table("client_trash", *_own("client_trash"), *_of_client("client_trash"), _text("mailbox_id"),
                    _text("table_name"), _text("row"))
    op.create_index("ix_client_trash_client_id", "client_trash", ["client_id"])
    op.add_column("pipeline_result", sa.Column("recipients", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("pipeline_result", "recipients")
    for table in ("client_trash", "client_email", "client"):
        op.drop_table(table)
