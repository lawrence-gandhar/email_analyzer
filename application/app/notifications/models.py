"""Something a Staff member should hear about later, such as a finished run."""

from datetime import datetime

from service_kit.columns import created, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column


class Notification(Base):
    __tablename__ = "notification"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    # The Staff username, as on a mailbox: no foreign key, Staff are only disabled.
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    tone: Mapped[str] = mapped_column(Text, default="success")  # success | danger
    link: Mapped[str] = mapped_column(Text, default="", server_default="")  # a page of ours that shows what happened
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()
