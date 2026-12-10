"""Who has gone quiet and where our replies are slowing, counted from the ledger. No model is asked.

Each client is compared with their own past, never with other clients. Times are calendar time."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median

ENOUGH_MESSAGES = 15  # fewer make too thin a baseline to claim anything
ENOUGH_GAPS = 4
QUIET_SHARE = 0.9  # quieter now than in this share of their own past gaps
QUIET_DAYS = 7  # and never less than this
RECENT = timedelta(days=30)
SLOWER = 1.5
ENOUGH_REPLIES = 5


@dataclass(frozen=True)
class Message:
    mailbox_id: str
    thread_key: str
    direction: str  # in | out
    client: str
    sent_at: datetime


@dataclass(frozen=True)
class Client:
    name: str
    messages: int
    judged: bool  # enough mail, and mail we answer, for the flags to mean anything
    last_heard: datetime | None
    days_quiet: int | None
    usual_gap: float | None  # days between the days they write on, the middle one
    gone_quiet: bool
    our_reply: timedelta | None  # the middle one of the last 30 days
    our_reply_before: timedelta | None
    their_reply: timedelta | None
    their_reply_before: timedelta | None
    slowing: bool


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _replies(messages: list[Message]) -> dict[str, list[tuple[datetime, timedelta]]]:
    """For each side, (when it answered, how long after the other first wrote)."""
    found: dict[str, list[tuple[datetime, timedelta]]] = {"in": [], "out": []}
    waiting: dict[tuple[str, str], tuple[str, datetime]] = {}  # who spoke first of those not yet answered
    for message in messages:
        key, moment = (message.mailbox_id, message.thread_key), _aware(message.sent_at)
        first = waiting.get(key)
        if first is None or first[0] != message.direction:
            if first:
                found[message.direction].append((moment, moment - first[1]))
            waiting[key] = message.direction, moment
    return found


def _middle(replies: list[tuple[datetime, timedelta]]) -> timedelta | None:
    return median(took for _, took in replies) if replies else None


def _client(name: str, messages: list[Message], now: datetime) -> Client:
    messages = sorted(messages, key=lambda m: _aware(m.sent_at))
    heard = [_aware(m.sent_at) for m in messages if m.direction == "in"]
    days = sorted({moment.date() for moment in heard})  # several mails in a day are one time of writing
    gaps = [(later - earlier).days for earlier, later in zip(days, days[1:], strict=False)]
    quiet = max((now.date() - days[-1]).days, 0) if days else None
    judged = len(messages) >= ENOUGH_MESSAGES and any(m.direction == "out" for m in messages)
    gone = (judged and len(gaps) >= ENOUGH_GAPS and quiet >= QUIET_DAYS
            and sum(gap < quiet for gap in gaps) >= QUIET_SHARE * len(gaps))
    replies = _replies(messages)
    ours = [r for r in replies["out"] if r[0] >= now - RECENT], [r for r in replies["out"] if r[0] < now - RECENT]
    theirs = [r for r in replies["in"] if r[0] >= now - RECENT], [r for r in replies["in"] if r[0] < now - RECENT]
    slowing = (judged and min(map(len, ours)) >= ENOUGH_REPLIES and _middle(ours[0]) > SLOWER * _middle(ours[1]))
    return Client(name, len(messages), judged, heard[-1] if heard else None, quiet,
                  median(gaps) if gaps else None, gone, _middle(ours[0]), _middle(ours[1]), _middle(theirs[0]),
                  _middle(theirs[1]), slowing)


def clients(messages: Iterable[Message], now: datetime) -> list[Client]:
    """Those gone quiet first, then those we are slower with, then the rest we can judge, quietest first."""
    grouped: dict[str, list[Message]] = {}
    for message in messages:
        grouped.setdefault(message.client, []).append(message)
    found = [_client(name, group, now) for name, group in grouped.items()]
    return sorted(found, key=lambda c: (not c.gone_quiet, not c.slowing, not c.judged, -(c.days_quiet or 0), c.name))
