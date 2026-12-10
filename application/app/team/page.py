"""The figures as a table, listed by name."""

from ui_kit import Column, Stacked, Table

from app.replies import took
from app.team.metrics import Figures

CAUTION = ("Counted over the last 90 days from email only. Listed by name and not ranked: volume and speed are not "
           "productivity, and calls and meetings are not seen.")
UNKNOWN = "Not known"


def _number(value: int | None) -> str:
    return UNKNOWN if value is None else str(value)


def table(name: str, rows: list[tuple[str, str, Figures]], empty: str) -> Table:
    """`rows` are (name, a line under it, figures)."""
    shown = [{
        "name": Stacked(who, under),
        "reply": Stacked(took(found.reply), f"middle of {found.replies}") if found.reply is not None else UNKNOWN,
        "sent": _number(found.sent), "proactive": _number(found.proactive), "reactive": _number(found.reactive),
        "waiting": str(found.waiting), "overdue": str(found.overdue), "escalations": str(found.escalations),
        "appreciation": str(found.appreciation)} for who, under, found in rows]
    return Table(name, [Column("name", "Name"), Column("reply", "Reply time"), Column("sent", "Sent"),
                        Column("proactive", "Proactive"), Column("reactive", "Reactive"),
                        Column("waiting", "Waiting on us"), Column("overdue", "Promises overdue"),
                        Column("escalations", "Escalations"), Column("appreciation", "Appreciation")], shown, empty)
