"""A briefing as it was built. Its lines hold words from mail, so clearing a mailbox takes them out."""

from datetime import datetime

from service_kit.columns import created, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Briefing(Base):
    __tablename__ = "briefing"
    # Two checks at once must not build it twice.
    __table_args__ = (UniqueConstraint("owner_username", "slot", name="uq_briefing_owner_slot"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text, default="")  # empty: the one for Management
    frequency: Mapped[str] = mapped_column(Text)
    slot: Mapped[str] = mapped_column(Text)  # the date it was due, YYYY-MM-DD
    sections: Mapped[str] = mapped_column(Text, default="[]")  # JSON, as `builder.build` gives them
    created_at: Mapped[datetime] = created()
