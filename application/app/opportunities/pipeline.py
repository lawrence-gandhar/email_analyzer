"""The pipeline, worked out on reading. Only what a person decided is stored (a `Decision`), so a rerun cannot add
an opportunity twice and deleted emails leave nothing behind. No model is asked here."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from app.replies import aware

OPEN_STAGES = ("identified", "followed_up", "proposal_sent")
CLOSED_STAGES = ("won", "lost")
NO_FOLLOW_UP, UNANSWERED = "No follow-up", "Proposal unanswered"
INTEREST_ORDER = ("high", "medium", "low", "")
_ALWAYS = datetime.max.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Signal:
    """One thing that shows a possible sale. `kind` is "request" for an opportunity loop, else the observation's."""

    mailbox_id: str
    client: str
    service: str  # empty when the email named none
    kind: str
    message_id: str
    thread_key: str
    result_id: str
    quote: str
    at: datetime
    sale_type: str = ""
    interest: str = ""
    expected: str = ""  # YYYY-MM-DD
    unnamed: bool = False  # it named no service itself and was given one from its email or conversation


@dataclass(frozen=True)
class Detail:
    """A budget or timeline mention: it adds to an opportunity and never makes one."""

    mailbox_id: str
    client: str
    kind: str  # budget | timeline
    value: str
    message_id: str
    thread_key: str
    at: datetime
    expected: str = ""


@dataclass(frozen=True)
class Mail:
    mailbox_id: str
    thread_key: str
    direction: str  # in | out
    client: str
    sent_at: datetime
    carries_quote: bool


@dataclass(frozen=True)
class Decision:
    """What a person said about one opportunity. Won or lost has `closed_at`."""

    mailbox_id: str
    client: str
    service: str
    owner: str = ""
    sale_type: str = ""
    expected: str = ""
    stage: str = ""  # "" | won | lost
    reason: str = ""
    closed_at: datetime | None = None
    uuid: str = ""


@dataclass(frozen=True)
class Opportunity:
    mailbox_id: str  # empty for one merged across mailboxes
    client: str
    service: str
    signals: tuple[Signal, ...]
    stage: str
    sale_type: str = ""
    interest: str = ""
    expected: str = ""
    timeline: str = ""
    budget: str = ""
    owner: str = ""
    reason: str = ""
    leak: str = ""
    unanswered_since: datetime | None = None  # when a proposal nothing has been heard about was sent
    set_type: bool = False  # the type was chosen by a person, not suggested
    set_expected: bool = False
    closed_at: datetime | None = None
    uuid: str = ""  # of the stored decision, if any

    @property
    def last_discussed(self) -> datetime:
        return max(s.at for s in self.signals)


def _key(mailbox_id: str, client: str, service: str) -> tuple[str, str, str]:
    return mailbox_id, client, service.casefold()


def _grouped(signals: Iterable[Signal], held: dict[tuple[str, str], datetime]
             ) -> dict[tuple[str, str, str], list[Signal]]:
    """By mailbox, client and service, each piece of evidence once. One naming no service joins the service named
    in its email, or else in its conversation, unless it was already won or lost without a name (`held`: until
    when, by mailbox and client)."""
    unique: dict[tuple, Signal] = {}
    for signal in signals:
        unique.setdefault((signal.mailbox_id, signal.message_id, signal.kind, signal.service.casefold(),
                           signal.quote), signal)
    by_email, by_thread = {}, {}
    for signal in sorted(unique.values(), key=lambda s: aware(s.at)):
        if signal.service:
            by_email[signal.mailbox_id, signal.client, signal.message_id] = signal.service
            by_thread[signal.mailbox_id, signal.client, signal.thread_key] = signal.service
    found: dict[tuple[str, str, str], list[Signal]] = {}
    for signal in sorted(unique.values(), key=lambda s: aware(s.at)):
        service, unnamed = signal.service, False
        until = held.get((signal.mailbox_id, signal.client))
        if not service and not (until and aware(signal.at) <= until):
            service = (by_email.get((signal.mailbox_id, signal.client, signal.message_id))
                       or by_thread.get((signal.mailbox_id, signal.client, signal.thread_key)) or "")
            unnamed = bool(service)
        found.setdefault(_key(signal.mailbox_id, signal.client, service), []).append(
            replace(signal, service=service, unnamed=unnamed))
    return found


def _latest(values: Iterable[str]) -> str:
    return next((value for value in reversed(list(values)) if value), "")


def _progress(signals: list[Signal], mails: list[Mail], leak_days: int,
              now: datetime) -> tuple[str, str, datetime | None]:
    """The stage of an open one, why it counts as leaked when it has been left alone too long, and since when its
    proposal has had no answer."""
    first = min(aware(s.at) for s in signals)
    threads = {s.thread_key for s in signals}
    after = [m for m in mails if aware(m.sent_at) > first]
    quoted = [aware(m.sent_at) for m in after if m.direction == "out" and m.carries_quote]
    ours = [aware(m.sent_at) for m in after if m.direction == "out" and m.thread_key in threads]
    limit = timedelta(days=leak_days)
    if quoted:
        proposal = max(quoted)
        heard = any(m.direction == "in" and aware(m.sent_at) > proposal for m in mails)
        waiting = None if heard else proposal
        return "proposal_sent", UNANSWERED if waiting and now - waiting > limit else "", waiting
    theirs = [aware(s.at) for s in signals] + [aware(m.sent_at) for m in after
                                               if m.direction == "in" and m.thread_key in threads]
    leak = NO_FOLLOW_UP if now - max(theirs + ours) > limit else ""
    return ("followed_up" if ours else "identified"), leak, None


def _one(signals: list[Signal], details: list[Detail], decision: Decision | None, stage: str, leak: str,
         unanswered_since: datetime | None = None) -> Opportunity:
    first = signals[0]
    threads = {s.thread_key for s in signals}
    messages = {s.message_id for s in signals}
    added = sorted((d for d in details if d.message_id in messages or d.thread_key in threads),
                   key=lambda d: aware(d.at))
    chosen = decision or Decision(first.mailbox_id, first.client, first.service)
    suggested = _latest(s.sale_type for s in signals) or ("renewal" if any(s.kind == "renewal" for s in signals)
                                                          else "")
    interest = min((s.interest for s in signals), key=INTEREST_ORDER.index)
    dated = sorted([(aware(item.at), item.expected) for item in (*signals, *added)])
    return Opportunity(
        first.mailbox_id, first.client, signals[-1].service, tuple(signals), stage,
        sale_type=chosen.sale_type or suggested, interest=interest,
        expected=chosen.expected or _latest(day for _, day in dated),
        timeline=_latest(d.value for d in added if d.kind == "timeline"),
        budget=_latest(d.value for d in added if d.kind == "budget"),
        owner=chosen.owner, reason=chosen.reason, leak=leak, unanswered_since=unanswered_since, set_type=bool(chosen.sale_type),
        set_expected=bool(chosen.expected), closed_at=chosen.closed_at, uuid=chosen.uuid)


def build(signals: Iterable[Signal], details: Iterable[Detail], decisions: Iterable[Decision], mails: Iterable[Mail],
          leak_days: int, now: datetime) -> list[Opportunity]:
    """Every opportunity of these mailboxes. A closed one keeps the evidence up to when it was closed; what comes
    later starts a new one."""
    chosen: dict[tuple, list[Decision]] = {}
    for decision in decisions:
        chosen.setdefault(_key(decision.mailbox_id, decision.client, decision.service), []).append(decision)
    near: dict[tuple[str, str], list[Mail]] = {}
    for mail in mails:
        near.setdefault((mail.mailbox_id, mail.client), []).append(mail)
    extra: dict[tuple[str, str], list[Detail]] = {}
    for detail in details:
        extra.setdefault((detail.mailbox_id, detail.client), []).append(detail)
    held = {key[:2]: max(aware(d.closed_at) for d in group if d.closed_at)
            for key, group in chosen.items() if not key[2] and any(d.closed_at for d in group)}
    found = []
    for key, group in _grouped(signals, held).items():
        who = key[0], key[1]
        closed = sorted((d for d in chosen.get(key, []) if d.closed_at), key=lambda d: aware(d.closed_at))
        rest = group
        for decision in closed:
            until = aware(decision.closed_at)
            mine = [s for s in rest if aware(s.at) <= until]
            rest = [s for s in rest if aware(s.at) > until]
            if mine:
                found.append(_one(mine, extra.get(who, []), decision, decision.stage, ""))
        if rest:
            decision = next((d for d in chosen.get(key, []) if not d.closed_at), None)
            if decision is None and any(s.unnamed for s in rest):  # decided before the service had a name
                decision = next((d for d in chosen.get(_key(*who, ""), []) if not d.closed_at), None)
            found.append(_one(rest, extra.get(who, []), decision,
                              *_progress(rest, near.get(who, []), leak_days, now)))
    return found


def merge(found: list[Opportunity]) -> list[Opportunity]:
    """One row where several mailboxes hold the same client and service, as far on as the furthest of them. Won and
    lost ones stay as each person recorded them. It has leaked only when every copy has."""
    groups: dict[tuple, list[Opportunity]] = {}
    for item in found:
        groups.setdefault((item.client, item.service.casefold(), item.uuid if item.closed_at else ""), []).append(item)
    merged = []
    for group in groups.values():
        furthest = max(group, key=lambda o: OPEN_STAGES.index(o.stage) if o.stage in OPEN_STAGES else 0)
        evidence: dict[tuple, Signal] = {}
        for signal in sorted((s for o in group for s in o.signals), key=lambda s: aware(s.at)):
            evidence.setdefault((signal.message_id, signal.kind, signal.quote), signal)
        merged.append(replace(
            furthest, mailbox_id="", signals=tuple(evidence.values()),
            interest=min((o.interest for o in group), key=INTEREST_ORDER.index),
            sale_type=furthest.sale_type or _latest(o.sale_type for o in group),
            expected=min((o.expected for o in group if o.expected), default=""),
            timeline=furthest.timeline or _latest(o.timeline for o in group),
            budget=furthest.budget or _latest(o.budget for o in group),
            owner=", ".join(sorted({o.owner for o in group if o.owner})),
            leak=furthest.leak if all(o.leak for o in group) else ""))
    return merged


def growth(of_client: list[Opportunity]) -> str:
    """A client's growth potential, counted from their opportunities. Never part of the health score."""
    open_ones = [o for o in of_client if o.stage in OPEN_STAGES]
    if len(open_ones) >= 2 or any(o.interest == "high" for o in open_ones):
        return "High"
    if open_ones:
        return "Medium"
    return "Low" if of_client else "Not enough data"
