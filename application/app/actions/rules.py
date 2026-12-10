"""The next best action: the project plan's eight observations and what to do about each, written as data.

A rule says nothing without an email to point at, and no model is asked what to do."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.actions.facts import Facts, Seen
from app.actions.risk import latest, shown
from app.insight import Evidence
from app.replies import aware

NO_UPDATE_DAYS = 15
STILL_TALKING = timedelta(days=90)  # a client silent for longer is not owed an update
REPEATED = 3  # emails in the last 90 days
PROPOSAL_DAYS = 7
SOON = timedelta(days=30)  # how long a drop in trust or confidence calls for a conversation


@dataclass(frozen=True)
class Found:
    reason: str  # what is happening, counted or quoted
    evidence: tuple[Evidence, ...]
    at: datetime  # the newest thing it rests on: only something newer raises it again


@dataclass(frozen=True)
class Rule:
    key: str
    title: str  # what to do, in a few words
    why: str
    action: str
    outcome: str
    due_days: int
    find: Callable[[Facts, datetime], Found | None]


@dataclass(frozen=True)
class Raised:
    rule: Rule
    reason: str
    evidence: tuple[Evidence, ...]
    at: datetime


def _from(reason: str, items: list) -> Found | None:
    """`items` are newest first."""
    return Found(reason, shown(items), aware(items[0].at)) if items else None


def _observed(facts: Facts, now: datetime, kind: str, within: timedelta = STILL_TALKING) -> list[Seen]:
    return latest((o for o in facts.observations if o.kind == kind), now, within)


def _emails(items: list[Seen]) -> list[Seen]:
    """One for each email that holds one."""
    found: dict[str, Seen] = {}
    for item in items:
        found.setdefault(item.message_id or item.result_id, item)
    return list(found.values())


def _status_update(facts: Facts, now: datetime) -> Found | None:
    if not (facts.last_out and facts.last_in and facts.emails):
        return None
    silent = (now - aware(facts.last_out)).days
    if silent <= NO_UPDATE_DAYS or now - aware(facts.last_in) > STILL_TALKING:
        return None
    newest = sorted(facts.emails, key=lambda e: aware(e.at), reverse=True)[:1]
    return _from(f"We have not written to them for {silent} days.", newest)


def _progress(facts: Facts, now: datetime) -> Found | None:
    asked = _emails(_observed(facts, now, "progress_question"))
    if len(asked) < REPEATED:
        return None
    return _from(f"{len(asked)} emails in the last 90 days asked how work is progressing.", asked)


def _expand(facts: Facts, now: datetime) -> Found | None:
    praise = [o for o in _observed(facts, now, "appreciation") if o.topic]
    return _from(f"They praised {praise[0].topic}.", [o for o in praise if o.topic == praise[0].topic]) \
        if praise else None


def _initiative(facts: Facts, now: datetime) -> Found | None:
    planned = _observed(facts, now, "future_initiative")
    return _from(f"They mentioned something they plan to start: {planned[0].note or planned[0].topic}",
                 planned) if planned else None


def _dissatisfaction(facts: Facts, now: datetime) -> Found | None:
    items = [e for e in facts.escalations if e.open]
    items += _observed(facts, now, "trust_concern", SOON) + _observed(facts, now, "confidence_down", SOON)
    if facts.fall:
        items += list(facts.fall_emails)
    items.sort(key=lambda item: aware(item.at), reverse=True)
    said = ([f"Their sentiment fell {facts.fall}."] if facts.fall else []) \
        + ([] if len(items) == len(facts.fall_emails) and facts.fall else ["They have shown they are unhappy."])
    return _from(" ".join(said), items)


def _proposal(facts: Facts, now: datetime) -> Found | None:
    if not (facts.proposal_at and facts.proposal_emails):
        return None
    waited = (now - aware(facts.proposal_at)).days
    if waited < PROPOSAL_DAYS:
        return None
    return Found(f"A proposal was sent {waited} days ago and nothing has come back.", shown(facts.proposal_emails),
                 aware(facts.proposal_at))


def _root_cause(facts: Facts, now: datetime) -> Found | None:
    issues: dict[str, list[Seen]] = {}
    for item in _observed(facts, now, "technical_issue"):
        if item.topic:
            issues.setdefault(item.topic.casefold(), []).append(item)
    for group in issues.values():  # the most recently raised first
        emails = _emails(group)
        if len(emails) >= REPEATED:
            return _from(f"{len(emails)} emails in the last 90 days report the same issue: {emails[0].topic}.", emails)
    return None


def _engagement(facts: Facts, now: datetime) -> Found | None:
    needed = _observed(facts, now, "unmet_requirement")
    return _from(f"They need something they do not get: {needed[0].note or needed[0].quote}", needed) \
        if needed else None


RULES = (
    Rule("status_update", "Send a status update", "Silence from us is read as nothing happening.",
         "Schedule a proactive status update.", "They know where things stand without having to ask.", 7,
         _status_update),
    Rule("progress_review", "Arrange a progress review", "Asking again and again shows they cannot see progress.",
         "Arrange a progress review.", "Fewer chasing emails and a shared view of what comes next.", 7, _progress),
    Rule("expand_service", "Explore expanding a service", "A service they value is the easiest one to grow.",
         "Explore opportunities to expand that service.", "More of a service that already works for them.", 14, _expand),
    Rule("initiative", "Start a business discussion", "Early talk shapes a plan before another supplier does.",
         "Initiate a business discussion about what they plan.", "We are part of the plan from the start.", 14,
         _initiative),
    Rule("dissatisfaction", "Arrange a management conversation", "Unhappiness left alone becomes a lost client.",
         "Arrange a management-level conversation.", "The complaint is heard and a way forward agreed.", 2,
         _dissatisfaction),
    Rule("proposal", "Follow up on the proposal", "A proposal left unanswered tends to die.",
         "Initiate a follow-up.", "A decision, or knowing what stands in its way.", 2, _proposal),
    Rule("root_cause", "Arrange a root-cause analysis", "A problem that returns was not solved.",
         "Arrange a root-cause analysis.", "The issue stops coming back.", 7, _root_cause),
    Rule("engagement", "Explore a new engagement", "A need we do not meet is one somebody else may.",
         "Explore a potential new engagement.", "A new piece of work, or a clear answer that we do not offer it.", 14,
         _engagement),
)
BY_KEY = {rule.key: rule for rule in RULES}


def raised(facts: Facts, now: datetime) -> list[Raised]:
    found = ((rule, rule.find(facts, now)) for rule in RULES)
    return [Raised(rule, hit.reason, hit.evidence, hit.at) for rule, hit in found if hit]
