"""The platform KPIs of the project plan, each for the chosen period and the one before. Counted, with no model.

A figure with nothing to count reads "Not enough data", never zero, and so does a period that starts before the
mail held does."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.dashboards.facts import Opportunity
from app.replies import aware, replies, took

NONE = "Not enough data"
PERIODS = (7, 30, 90)


@dataclass(frozen=True)
class Message:
    mailbox_id: str
    thread_key: str
    direction: str  # in | out
    sent_at: datetime


@dataclass(frozen=True)
class Promise:
    due: date
    on_time: bool | None  # None when nobody has confirmed it either way


@dataclass(frozen=True)
class Ask:
    """An escalation or question."""

    opened_at: datetime
    open: bool


@dataclass
class KpiFacts:
    messages: list[Message] = field(default_factory=list)  # in date order
    opportunities: list[Opportunity] = field(default_factory=list)
    scores: list[tuple[datetime, float]] = field(default_factory=list)  # of analyzed incoming mail
    promises: list[Promise] = field(default_factory=list)  # the dated ones
    asks: list[Ask] = field(default_factory=list)
    bands: dict[int, dict[str, str]] = field(default_factory=dict)  # days ago -> client -> health band then


@dataclass(frozen=True)
class Kpi:
    key: str
    name: str
    definition: str
    value: str
    previous: str


def _share(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else NONE


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _within(moment: datetime, start: datetime, end: datetime) -> bool:
    return start < aware(moment) <= end


def _identified(facts, start, end, back) -> str:
    return str(sum(_within(o.first_seen, start, end) for o in facts.opportunities))


def _converted(facts, start, end, back) -> str:
    return str(sum(o.stage == "won" and o.closed_at is not None and _within(o.closed_at, start, end)
                   for o in facts.opportunities))


def _followed_up(facts, start, end, back) -> str:
    new = [o for o in facts.opportunities if _within(o.first_seen, start, end)]
    return _share(sum(o.stage != "identified" for o in new), len(new))


def _recovery(facts, start, end, back) -> str:
    before, after = facts.bands.get(back[0], {}), facts.bands.get(back[1], {})
    risky = [client for client, band in before.items() if band == "At risk" and after.get(client)]
    return f"{sum(after[client] != 'At risk' for client in risky)} of {len(risky)}" if risky else NONE


def _sentiment(facts, start, end, back) -> str:
    now = _mean([s for at, s in facts.scores if _within(at, start, end)])
    then = _mean([s for at, s in facts.scores if _within(at, start - (end - start), start)])
    return NONE if now is None or then is None else f"{now - then:+.2f}"


def _commitments(facts, start, end, back) -> str:
    decided = [p.on_time for p in facts.promises
               if p.on_time is not None and start.date() < p.due <= end.date()]
    return _share(sum(decided), len(decided))


def _response(facts, start, end, back) -> str:
    waits = [wait for answered, wait in replies(facts.messages)["out"] if _within(answered, start, end)]
    return took(sum(waits, timedelta()) / len(waits)) if waits else NONE


def _proactive(facts, start, end, back) -> str:
    before: dict[tuple[str, str], str] = {}
    ours = unprompted = 0
    for message in facts.messages:
        key = message.mailbox_id, message.thread_key
        if message.direction == "out" and _within(message.sent_at, start, end):
            ours += 1
            unprompted += before.get(key) != "in"
        before[key] = message.direction
    return _share(unprompted, ours)


def _unresolved(facts, start, end, back) -> str:
    raised = [a for a in facts.asks if _within(a.opened_at, start, end)]
    return _share(sum(a.open for a in raised), len(raised))


KPIS = (
    ("identified", "Opportunities identified", "Opportunities first seen in the period.", _identified),
    ("converted", "Opportunities converted", "Opportunities marked won in the period.", _converted),
    ("followed_up", "Opportunity follow-up rate",
     "Of those first seen in the period, the share we have written about or closed since.", _followed_up),
    ("recovery", "At-risk client recovery",
     "Clients At risk when the period began who are no longer At risk when it ended.", _recovery),
    ("sentiment", "Client sentiment change",
     "Mean sentiment score of client emails in the period, less that of the period before. -2 to +2.", _sentiment),
    ("commitments", "Commitment fulfilment rate",
     "Promises due in the period confirmed kept by their date, out of those confirmed kept, overdue or lapsed.",
     _commitments),
    ("response", "Average response time", "Mean time from a client's first unanswered email to our reply.",
     _response),
    ("proactive", "Proactive communication", "Share of our emails that were not a reply to the client.", _proactive),
    ("unresolved", "Unresolved issue rate",
     "Escalations and questions raised in the period that are still open today.", _unresolved),
)


def kpis(facts: KpiFacts, now: datetime, days: int) -> list[Kpi]:
    span = timedelta(days=days)
    oldest = min((aware(m.sent_at) for m in facts.messages), default=None)

    def counted(function, back: int) -> str:
        """The period that ended `back` days ago."""
        end = now - timedelta(days=back)
        if oldest is None or (back and oldest > end - span):
            return NONE
        return function(facts, end - span, end, (back + days, back))

    return [Kpi(key, name, definition, counted(function, 0), counted(function, days))
            for key, name, definition, function in KPIS]
