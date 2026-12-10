"""A next best action: what a rule raised for one client in one mailbox, and what a person did with it."""

import json
from datetime import datetime

from service_kit.columns import created, owner, primary_id, reference_id, updated
from service_kit.db import Base
from sqlalchemy import DateTime, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.insight import Evidence

OPEN, DONE, DISMISSED = "open", "done", "dismissed"
CLEARED = "cleared"  # its cause went away
FINISHED = (DONE, DISMISSED)


class Action(Base):
    __tablename__ = "action"
    # Two refreshes at once must not both raise it.
    __table_args__ = (Index("uq_action_open", "mailbox_id", "client", "rule", unique=True,
                            sqlite_where=text("status = 'open'"), postgresql_where=text("status = 'open'")),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    mailbox_id: Mapped[str] = owner("mailbox")
    client: Mapped[str] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)  # a key of `rules.BY_KEY`
    status: Mapped[str] = mapped_column(Text, default=OPEN)
    owner: Mapped[str] = mapped_column(Text, default="")  # the Staff username to do it
    due: Mapped[str] = mapped_column(Text, default="")  # YYYY-MM-DD
    reason: Mapped[str] = mapped_column(Text)  # what is happening
    evidence: Mapped[str] = mapped_column(Text, default="[]")  # JSON: result_id, message_id, quote, date
    evidence_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # only something newer raises it again
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str] = mapped_column(Text, default="")

    @property
    def quotes(self) -> list[Evidence]:
        return [Evidence(item["result_id"], item["message_id"], item["quote"],
                         datetime.fromisoformat(item["date"]) if item["date"] else None)
                for item in json.loads(self.evidence or "[]")]


def stored(evidence: tuple[Evidence, ...]) -> str:
    return json.dumps([{"result_id": e.result_id, "message_id": e.message_id, "quote": e.quote,
                        "date": e.date.isoformat() if e.date else ""} for e in evidence])
