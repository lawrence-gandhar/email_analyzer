"""What a person decided about an opportunity. The opportunity itself is worked out from what was found."""

from datetime import datetime

from service_kit.columns import owner, primary_id, reference_id, updated
from service_kit.db import Base
from sqlalchemy import DateTime, Index, Text
from sqlalchemy.orm import Mapped, mapped_column


class OpportunityDecision(Base):
    __tablename__ = "opportunity"
    __table_args__ = (Index("ix_opportunity_client", "mailbox_id", "client"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    client: Mapped[str] = mapped_column(Text)
    service: Mapped[str] = mapped_column(Text, default="")
    owner: Mapped[str] = mapped_column(Text, default="")  # the Staff username looking after it
    sale_type: Mapped[str] = mapped_column(Text, default="")  # empty: as the model suggested
    expected: Mapped[str] = mapped_column(Text, default="")  # YYYY-MM-DD, empty: as the model read it
    stage: Mapped[str] = mapped_column(Text, default="")  # "" | won | lost
    reason: Mapped[str] = mapped_column(Text, default="")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = updated()
