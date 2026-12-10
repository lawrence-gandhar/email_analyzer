"""Written narratives, and what each call for one cost."""

from datetime import datetime
from decimal import Decimal

from service_kit.columns import created, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Integer, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Narrative(Base):
    __tablename__ = "narrative"
    # One per person, view, kind and client: writing it again takes its place.
    __table_args__ = (UniqueConstraint("owner_username", "view", "kind", "client", name="uq_narrative_subject"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text)  # who asked for it
    view: Mapped[str] = mapped_column(Text)  # own: their mailboxes | shared: Management's view
    kind: Mapped[str] = mapped_column(Text)
    client: Mapped[str] = mapped_column(Text)
    sections: Mapped[str] = mapped_column(Text, default="{}")  # JSON: what the model wrote and what each part cites
    facts: Mapped[str] = mapped_column(Text, default="[]")  # JSON: the numbered facts it was given
    digest: Mapped[str] = mapped_column(Text, default="")  # names the facts and the prompt it was written from
    created_at: Mapped[datetime] = created()


class NarrativeUsage(Base):
    """What one call cost. Nothing of what was read or written, so deleting mail leaves it."""

    __tablename__ = "narrative_usage"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)  # done | failed
    model: Mapped[str] = mapped_column(Text, default="")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: not known
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 8), nullable=True)
    created_at: Mapped[datetime] = created()
