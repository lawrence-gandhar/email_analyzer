"""What the pipeline learned about one email."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import DateTime, Float, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class PipelineResult(Base):
    __tablename__ = "pipeline_result"
    __table_args__ = (UniqueConstraint("mailbox_id", "message_id", name="uq_pipeline_result_message"),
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
    created_at: Mapped[datetime] = created()
