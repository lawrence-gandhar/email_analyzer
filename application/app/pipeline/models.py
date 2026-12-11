"""What the pipeline learned about one email."""

from datetime import datetime
from decimal import Decimal

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Float, Index, Integer, Numeric, Text, text
from sqlalchemy.orm import Mapped, mapped_column


class PipelineResult(Base):
    __tablename__ = "pipeline_result"
    # Every analysis is kept; one per email is current, the others are its history.
    __table_args__ = (Index("uq_pipeline_result_current", "mailbox_id", "message_id", unique=True,
                            postgresql_where=text("superseded = false"), sqlite_where=text("superseded = 0")),
                      Index("ix_pipeline_result_body_hash", "mailbox_id", "body_hash"))

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    message_id: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, default="")
    sender: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sentiment_label: Mapped[str] = mapped_column(Text, default="")
    sentiment_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    category: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(Text)  # done | failed
    failure_code: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")  # the whole text the AI read
    summary: Mapped[str] = mapped_column(Text, default="")
    sentiment_reason: Mapped[str] = mapped_column(Text, default="")
    sentiment_evidence: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of quotes from the body
    category_reason: Mapped[str] = mapped_column(Text, default="")
    category_evidence: Mapped[str] = mapped_column(Text, default="[]")
    quoted: Mapped[str] = mapped_column(Text, default="")  # earlier messages the mail carried, not analyzed again
    body_hash: Mapped[str] = mapped_column(Text, default="")  # names the new text, so the same words are analyzed once
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # the run that produced it, to View
    direction: Mapped[str] = mapped_column(Text, default="in")  # in | out: a reply we sent, read for promises
    signals: Mapped[str] = mapped_column(Text, default="{}")  # JSON: frustration and what needs acting on
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)  # a later analysis took its place
    model: Mapped[str] = mapped_column(Text, default="")  # the model asked for
    model_version: Mapped[str] = mapped_column(Text, default="")  # the model the gateway says answered
    prompts: Mapped[str] = mapped_column(Text, default="{}")  # JSON: per task the prompt version and its tokens
    analysis_key: Mapped[str] = mapped_column(Text, default="")  # names model and prompts, to reuse like with like
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: not known
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 8), nullable=True)  # at the price in force then
    reused_from: Mapped[str] = mapped_column(Text, default="")  # the result whose answers were copied
    recipients: Mapped[str] = mapped_column(Text, default="", server_default="")  # of mail we sent: who it went to
    created_at: Mapped[datetime] = created()
    uid: Mapped[int | None] = mapped_column(Integer, nullable=True)  # its number on the mail server, to rewind to


class ClearedUsage(Base):
    """What is left of a deleted analysis: what it cost and when, so the Usage figures stay true. Nothing that says
    which email it was or what it held."""

    __tablename__ = "cleared_usage"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    status: Mapped[str] = mapped_column(Text)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[str] = mapped_column(Text, default="in")
    model: Mapped[str] = mapped_column(Text, default="")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 8), nullable=True)
    reused: Mapped[bool] = mapped_column(Boolean, default=False)
    prompts: Mapped[str] = mapped_column(Text, default="{}")  # JSON: per task the prompt version and its tokens
    created_at: Mapped[datetime] = created()  # when the analysis was made, not when it was deleted


class KeptUsage(Base):
    """What a deleted account's analyses cost. Its mailboxes are gone, so it names the person only, as
    `<username> (deleted)`: no account can take that name."""

    __tablename__ = "kept_usage"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    status: Mapped[str] = mapped_column(Text)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[str] = mapped_column(Text, default="in")
    model: Mapped[str] = mapped_column(Text, default="")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 8), nullable=True)
    reused: Mapped[bool] = mapped_column(Boolean, default=False)
    prompts: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = created()  # when the analysis was made
