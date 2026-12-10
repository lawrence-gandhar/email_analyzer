"""One thing an email tells about the client: praise, a competitor, a budget and so on."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Float, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Observation(Base):
    __tablename__ = "observation"
    __table_args__ = (UniqueConstraint("fingerprint", name="uq_observation_fingerprint"),
                      Index("ix_observation_message", "mailbox_id", "message_id"))

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    fingerprint: Mapped[str] = mapped_column(Text)  # mailbox, message, kind, value, topic and quote
    result_id: Mapped[str] = mapped_column(Text)  # the analysis it was last found by
    message_id: Mapped[str] = mapped_column(Text)
    client: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # one of promptspec.OBSERVATIONS
    topic: Mapped[str] = mapped_column(Text, default="")
    value: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text)  # the words in the email that prove it
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # the AI's own, when it gave one
    unlisted: Mapped[bool] = mapped_column(Boolean, default=False)  # a service not on the Admin's list
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when the email was sent
    verdict: Mapped[str] = mapped_column(Text, default="")  # "" or not_real: the labelled data
    verdict_by: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    sale_type: Mapped[str] = mapped_column(Text, default="", server_default="")  # the model's suggestions
    interest: Mapped[str] = mapped_column(Text, default="", server_default="")
    expected: Mapped[str] = mapped_column(Text, default="", server_default="")  # YYYY-MM-DD
