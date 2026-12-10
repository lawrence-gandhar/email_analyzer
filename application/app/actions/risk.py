"""Early warnings about a client, counted from stored facts. Each is a reason to look, not proof of trouble."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.actions.facts import Email, Facts, evidence
from app.insight import Evidence
from app.replies import aware

RECENT = timedelta(days=90)
SHOWN = 3


@dataclass(frozen=True)
class Flag:
    kind: str
    title: str
    warning: str
    evidence: tuple[Evidence, ...] = ()


def latest(items: Iterable, now: datetime, within: timedelta = RECENT) -> list:
    """Those of the last `within`, the newest first."""
    return sorted((item for item in items if now - aware(item.at) <= within), key=lambda item: aware(item.at),
                  reverse=True)


def shown(items: Iterable) -> tuple[Evidence, ...]:
    return tuple(evidence(item) for item in list(items)[:SHOWN])


def flags(facts: Facts, now: datetime) -> list[Flag]:
    last: list[Email] = sorted(facts.emails, key=lambda e: aware(e.at), reverse=True)[:1]
    found = []
    if facts.band == "At risk":
        found.append(Flag("at_risk", "At-risk score", f"The health score is {facts.score} of 100.", shown(last)))
    if facts.fall:
        found.append(Flag("deteriorating", "Sentiment falling", f"The mean sentiment score fell {facts.fall}.",
                          shown(facts.fall_emails)))
    if facts.dependency:
        found.append(Flag("dependency", "Depends on one person", facts.dependency, shown(last)))
    if facts.gone_quiet:
        found.append(Flag("gone_quiet", "Gone quiet", "They have been quiet for longer than is usual for them.",
                          shown(last)))
    if facts.slowing:
        found.append(Flag("slowing", "Replies slowing", "Our replies have become much slower than they were.",
                          shown(last)))
    threats = latest((e for e in facts.escalations if e.subtype == "cancellation_threat"), now)
    if threats:
        found.append(Flag("cancellation", "Cancellation threat", "They may cancel or leave.", shown(threats)))
    for kind, observed, title, warning in (
            ("trust", "trust_concern", "Trust concern", "They have voiced doubt about us."),
            ("competitor", "competitor", "Competitor named", "Another supplier was mentioned.")):
        said = latest((o for o in facts.observations if o.kind == observed), now)
        if said:
            found.append(Flag(kind, title, warning, shown(said)))
    return found
