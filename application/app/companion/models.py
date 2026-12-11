"""A signed-in companion app, the mail it sent and what happened to it."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class CompanionDevice(Base):
    """One sign-in from one computer. Only the hash of its refresh token is kept."""

    __tablename__ = "companion_device"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text, default="")
    platform: Mapped[str] = mapped_column(Text, default="")
    app_version: Mapped[str] = mapped_column(Text, default="")
    refresh_hash: Mapped[str] = mapped_column(Text)
    session_stamp: Mapped[str] = mapped_column(Text)  # the account's, so disabling or a role change ends this
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created()


class CompanionMessage(Base):
    """One uploaded email. Its `id` is its number in the mailbox (the UID), so a number is never used twice.
    Mail that matches no rule keeps its headers only: no subject, text or file name."""

    __tablename__ = "companion_message"
    __table_args__ = (UniqueConstraint("mailbox_id", "folder", "message_id",
                                       name="uq_companion_message_mailbox_id"),
                      {"sqlite_autoincrement": True})

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    folder: Mapped[str] = mapped_column(Text)  # inbox | sent
    message_id: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, default="")
    sender: Mapped[str] = mapped_column(Text, default="")
    recipients_to: Mapped[str] = mapped_column(Text, default="[]")  # the lists here are JSON
    recipients_cc: Mapped[str] = mapped_column(Text, default="[]")
    in_reply_to: Mapped[str] = mapped_column(Text, default="")
    reference_ids: Mapped[str] = mapped_column(Text, default="[]")
    attachments: Mapped[str] = mapped_column(Text, default="[]")
    automated: Mapped[bool] = mapped_column(Boolean, default=False)
    carries_quote: Mapped[bool] = mapped_column(Boolean, default=False)  # decided before the names are dropped
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    matched: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()


class CompanionLog(Base):
    """What a companion app and its requests did. Counts and codes, never mail or secrets."""

    __tablename__ = "companion_log"

    id: Mapped[int] = primary_id()
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    device_id: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(Text)
    event: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
