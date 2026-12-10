"""A client's health out of 100, counted from stored facts so any past date can be scored. No model is asked.

A part without enough data is left out and the others rescaled; with too little there is no score at all."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.health.facts import ClientFacts
from app.health.trend import mean, scored
from app.insight import Evidence
from app.replies import replies

ENOUGH_MESSAGES = 15
ENOUGH_DIMENSIONS = 2
WINDOW = 90  # days of feeling and of replies that count
ENOUGH_EMAILS = 3
ENOUGH_REPLIES = 5
RECENT = 30  # days of mail compared with the monthly rate of the 90 before
HISTORY_NEEDED = 60
DECIDED_WINDOW = 180  # days: long enough that one left to lapse after 90 days still counts
ENOUGH_DECIDED = 3
WEIGHTS = {"sentiment": ("Sentiment", 25), "responsiveness": ("Responsiveness", 15),
           "commitment": ("Commitments kept", 20), "engagement": ("Engagement", 15),
           "resolution": ("Issues resolved", 15)}


@dataclass(frozen=True)
class Targets:
    reply_hours: int = 24
    healthy: int = 80
    attention: int = 60
    own_hours: Mapping[str, int] = field(default_factory=dict)  # clients with a reply target of their own

    def hours_for(self, client: str) -> int:
        return self.own_hours.get(client, self.reply_hours)


@dataclass(frozen=True)
class Dimension:
    key: str
    name: str
    weight: int
    value: int | None  # None when it is left out
    reason: str
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class Health:
    score: int | None
    band: str  # empty without a score
    dimensions: list[Dimension]
    why_not: str = ""


def _dimension(key: str, value: float | None, reason: str, evidence: tuple[Evidence, ...] = ()) -> Dimension:
    name, weight = WEIGHTS[key]
    return Dimension(key, name, weight, None if value is None else round(value), reason, evidence)


def _sentiment(facts: ClientFacts, as_of: datetime) -> Dimension:
    emails = scored(facts.emails, as_of, WINDOW)
    if len(emails) < ENOUGH_EMAILS:
        return _dimension("sentiment", None, f"Needs {ENOUGH_EMAILS} or more analyzed emails in the last {WINDOW} days.")
    lowest = sorted((e for e in emails if e.quote), key=lambda e: (e.score, e.date))[:3]
    return _dimension("sentiment", (mean(emails) + 1) * 50,
                      f"Mean score {mean(emails):+.2f} over {len(emails)} emails in the last {WINDOW} days.",
                      tuple(Evidence(e.result_id, e.message_id, e.quote, e.date) for e in lowest))


def _responsiveness(messages: list, as_of: datetime, hours: int) -> Dimension:
    since = as_of - timedelta(days=WINDOW)
    ours = [took for when, took in replies(messages)["out"] if when > since]
    if len(ours) < ENOUGH_REPLIES:
        return _dimension("responsiveness", None,
                          f"Needs {ENOUGH_REPLIES} or more of our replies in the last {WINDOW} days.")
    quick = sum(took <= timedelta(hours=hours) for took in ours)
    return _dimension("responsiveness", 100 * quick / len(ours),
                      f"{quick} of {len(ours)} replies within {hours} h in the last {WINDOW} days.")


def _engagement(messages: list, as_of: datetime) -> Dimension:
    recent_from = as_of - timedelta(days=RECENT)
    if not messages or messages[0].sent_at > as_of - timedelta(days=HISTORY_NEEDED):
        return _dimension("engagement", None, f"Needs mail going back {HISTORY_NEEDED} days or more.")
    span = min(timedelta(days=WINDOW), recent_from - messages[0].sent_at)
    past = sum(recent_from - span <= m.sent_at <= recent_from for m in messages)
    if not past:
        return _dimension("engagement", None, f"No mail in the {WINDOW} days before to compare with.")
    recent = sum(m.sent_at > recent_from for m in messages)
    monthly = past / (span / timedelta(days=RECENT))
    return _dimension("engagement", min(recent / monthly, 1) * 100,
                      f"{recent} messages in the last {RECENT} days against {monthly:.1f} a month before.")


def _decided(key: str, loops: list, as_of: datetime, kinds: tuple[str, ...], good: str, bad: tuple[str, ...],
             words: tuple[str, str]) -> Dimension:
    """The share that went well of those that are decided. One nobody has confirmed either way is left out.

    How each stands is as of today, so a past `as_of` only drops what was raised after it."""
    since = as_of - timedelta(days=DECIDED_WINDOW)
    counted = [loop for loop in loops if loop.kind in kinds and since < loop.opened_at <= as_of
               and loop.state in (good, *bad)]
    if len(counted) < ENOUGH_DECIDED:
        return _dimension(key, None, f"Needs {ENOUGH_DECIDED} or more {words[0]} in the last six months.")
    missed = sorted((loop for loop in counted if loop.state != good), key=lambda loop: loop.opened_at, reverse=True)
    kept = len(counted) - len(missed)
    return _dimension(key, 100 * kept / len(counted),
                      f"{kept} of {len(counted)} {words[1]}, from the last six months.",
                      tuple(Evidence(loop.result_id, loop.message_id, loop.quote, loop.opened_at)
                            for loop in missed[:3]))


def score(facts: ClientFacts, as_of: datetime, targets: Targets = Targets()) -> Health:
    messages = sorted((m for m in facts.messages if m.sent_at <= as_of), key=lambda m: m.sent_at)
    dimensions = [
        _sentiment(facts, as_of), _responsiveness(messages, as_of, targets.hours_for(facts.client)),
        _decided("commitment", facts.loops, as_of, ("promise",), "fulfilled", ("overdue", "lapsed"),
                 ("promises confirmed kept, overdue or lapsed", "decided promises were kept")),
        _engagement(messages, as_of),
        _decided("resolution", facts.loops, as_of, ("escalation", "question"), "done", ("came back", "lapsed"),
                 ("escalations or questions done, come back or lapsed", "decided issues were resolved"))]
    measured = [d for d in dimensions if d.value is not None]
    if len(messages) < ENOUGH_MESSAGES:
        return Health(None, "", dimensions, f"Not enough mail: a score needs {ENOUGH_MESSAGES} messages or more.")
    if len(measured) < ENOUGH_DIMENSIONS:
        return Health(None, "", dimensions, "Not enough data: a score needs at least two of its parts.")
    total = round(sum(d.weight * d.value for d in measured) / sum(d.weight for d in measured))
    band = ("Healthy" if total >= targets.healthy
            else "Needs attention" if total >= targets.attention else "At risk")
    return Health(total, band, dimensions)
