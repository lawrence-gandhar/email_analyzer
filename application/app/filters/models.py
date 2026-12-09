"""The rules that decide which emails of a mailbox are read."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column


class FilterRule(Base):
    __tablename__ = "filter_rule"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    field: Mapped[str] = mapped_column(Text)  # subject | from
    match: Mapped[str] = mapped_column(Text)  # contains | equals | domain
    value: Mapped[str] = mapped_column(Text)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = created()
