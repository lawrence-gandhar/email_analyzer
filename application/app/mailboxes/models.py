"""A mailbox a Staff member connected. The secret is only ever stored sealed."""

from datetime import datetime

from service_kit.columns import created, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Integer, Text, false
from sqlalchemy.orm import Mapped, mapped_column


class Mailbox(Base):
    __tablename__ = "mailbox"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    # The Staff username: unique and never changed, unlike the session stamp. No foreign key: Staff are only disabled.
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    provider_kind: Mapped[str] = mapped_column(Text, default="imap")
    host: Mapped[str] = mapped_column(Text)
    port: Mapped[int] = mapped_column(Integer)
    security: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(Text)
    secret_token: Mapped[str] = mapped_column(Text)
    secret_key_id: Mapped[str] = mapped_column(Text)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=15)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    track_loops: Mapped[bool] = mapped_column(Boolean, default=True)  # keep the ledger and open loops
    private: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # kept from Management
    ledger_state: Mapped[str] = mapped_column(Text, default="{}")  # JSON: how far each folder has been recorded
    last_uid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_sent_uid: Mapped[int | None] = mapped_column(Integer, nullable=True)  # how far into Sent
    last_status: Mapped[str] = mapped_column(Text, default="")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # the latest tracked run, to View
    created_at: Mapped[datetime] = created()
