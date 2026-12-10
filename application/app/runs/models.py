"""A finished run, kept for good. While a run is going its log lives in Redis; this is where it ends up."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column


class PipelineRun(Base):
    __tablename__ = "pipeline_run"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    # The Staff username, as on a mailbox: no foreign key, Staff are only disabled.
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    mailbox_id: Mapped[str] = owner("mailbox")
    mailbox_name: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(Text, default="mailbox")  # mailbox | email | backfill
    target: Mapped[str] = mapped_column(Text, default="")  # the message id of a single-email run
    status: Mapped[str] = mapped_column(Text)  # done | failed
    summary: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    graph: Mapped[str] = mapped_column(Text, default="{}")  # JSON: node -> {state, caption}
    log: Mapped[str] = mapped_column(Text, default="[]")  # JSON: every event, oldest first
    created_at: Mapped[datetime] = created()
