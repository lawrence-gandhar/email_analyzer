"""the companion app: its sign-ins, the mail it sends and its log

Additions only. Downgrading drops the uploaded mail; the companion app sends it again.
"""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"


def _own(table: str) -> list:
    return [sa.Column("id", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]


def _text(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _moment(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "companion_device", *_own("companion_device"),
        _text("uuid"), _text("owner_username"), _text("name"), _text("platform"), _text("app_version"),
        _text("refresh_hash"), _text("session_stamp"), _moment("expires_at"), _moment("revoked_at", True),
        _moment("last_seen_at", True), _moment("last_sync_at", True), _moment("created_at"),
        sa.UniqueConstraint("uuid", name="uq_companion_device_uuid"),
    )
    op.create_index("ix_companion_device_owner_username", "companion_device", ["owner_username"])
    op.create_table(
        "companion_message", *_own("companion_message"),
        _text("uuid"), _text("mailbox_id"), _text("folder"), _text("message_id"), _text("subject"), _text("sender"),
        _text("recipients_to"), _text("recipients_cc"), _text("in_reply_to"), _text("reference_ids"),
        _text("attachments"), sa.Column("automated", sa.Boolean(), nullable=False),
        sa.Column("carries_quote", sa.Boolean(), nullable=False), _moment("sent_at", True), _text("body_text"),
        _text("body_html"), sa.Column("matched", sa.Boolean(), nullable=False), _moment("created_at"),
        sa.UniqueConstraint("uuid", name="uq_companion_message_uuid"),
        sa.UniqueConstraint("mailbox_id", "folder", "message_id", name="uq_companion_message_mailbox_id"),
        sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid"], ondelete="CASCADE",
                                name="fk_companion_message_mailbox_id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_companion_message_mailbox_id", "companion_message", ["mailbox_id"])
    op.create_table(
        "companion_log", *_own("companion_log"),
        _text("owner_username"), _text("device_id"), _text("level"), _text("event"), _text("detail"),
        _moment("happened_at"), _moment("created_at"),
    )
    op.create_index("ix_companion_log_owner_username", "companion_log", ["owner_username"])
    op.add_column("mailbox", sa.Column("last_sent_uid", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("mailbox", "last_sent_uid")
    for table in ("companion_log", "companion_message", "companion_device"):
        op.drop_table(table)
