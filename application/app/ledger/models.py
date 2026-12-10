"""One line per message to or from a client: who and when, never what it said. Of the people, only the client's
addresses are kept, never ours."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Index, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column


class MailMessage(Base):
    __tablename__ = "mail_message"
    __table_args__ = (UniqueConstraint("mailbox_id", "message_id", name="uq_mail_message_id"),
                      Index("ix_mail_message_thread", "mailbox_id", "thread_key"))

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    message_id: Mapped[str] = mapped_column(Text)
    thread_key: Mapped[str] = mapped_column(Text)  # the Message-ID that names its conversation
    direction: Mapped[str] = mapped_column(Text)  # in | out
    client: Mapped[str] = mapped_column(Text)  # the other side's domain, or its address at a free-mail provider
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    carries_quote: Mapped[bool] = mapped_column(Boolean, default=False)
    has_attachment: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()
    contact: Mapped[str] = mapped_column(Text, default="", server_default="")  # the client's address that wrote
    recipients: Mapped[str | None] = mapped_column(Text, nullable=True)  # theirs in To and Cc; None: not read yet
    sent_here: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # in this Sent folder
