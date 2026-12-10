"""Something that is waiting for someone: an escalation, a question, a promise or an opportunity."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import DateTime, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

LOOP_KINDS = ("escalation", "question", "promise", "opportunity")
OPEN, DONE, DISMISSED, ARCHIVED = "open", "done", "dismissed", "archived"


class OpenLoop(Base):
    __tablename__ = "open_loop"
    __table_args__ = (UniqueConstraint("fingerprint", name="uq_open_loop_fingerprint"),
                      Index("ix_open_loop_status", "mailbox_id", "status"))

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    fingerprint: Mapped[str] = mapped_column(Text)  # mailbox, message, kind and quote: survives a rerun
    loop_kind: Mapped[str] = mapped_column(Text)  # one of LOOP_KINDS
    subtype: Mapped[str] = mapped_column(Text, default="")  # which sort of escalation
    client: Mapped[str] = mapped_column(Text)
    thread_key: Mapped[str] = mapped_column(Text)
    message_id: Mapped[str] = mapped_column(Text)
    result_id: Mapped[str] = mapped_column(Text)  # the analysis it was found by
    note: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text)  # the words in the email that prove it
    due: Mapped[str] = mapped_column(Text, default="")  # YYYY-MM-DD for a dated promise
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default=OPEN)
    closed_reason: Mapped[str] = mapped_column(Text, default="")  # replied | quote_sent | manual | not_real | expired
    # When it was closed; on an open row, when it was reopened: only what happens after that closes it again.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verdict: Mapped[str] = mapped_column(Text, default="")  # real | not_real: the labelled data
    verdict_by: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    owner: Mapped[str] = mapped_column(Text, default="", server_default="")  # the Staff username looking after it
    sale_type: Mapped[str] = mapped_column(Text, default="", server_default="")  # the model's suggestions
    interest: Mapped[str] = mapped_column(Text, default="", server_default="")
    expected: Mapped[str] = mapped_column(Text, default="", server_default="")  # YYYY-MM-DD
