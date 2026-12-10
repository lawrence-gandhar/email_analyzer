"""Where we have been late: client mail nobody answered, replies slower than the target and clients who had to write
again. Counted from the ledger's dates and directions; no model is asked.

A mailbox with no sent mail recorded (a POP3 one has no Sent folder) cannot show that anything was answered, so
nothing is claimed about it. Times are calendar time."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.ledger.silence import Message, one_way
from app.replies import Turn, aware, turns
from app.scope import once_per_email

WINDOW = timedelta(days=90)


@dataclass(frozen=True)
class Late:
    client: str
    mailbox_id: str
    thread_key: str
    message_id: str  # their latest message of this wait
    since: datetime  # when the wait began
    waited: timedelta  # until our reply, or until now
    messages: int  # how many they sent before we answered
    answered: bool


@dataclass(frozen=True)
class Delivery:
    unanswered: list[Late] = field(default_factory=list)  # the longest wait first
    delayed: list[Late] = field(default_factory=list)  # the latest first, like repeated
    repeated: list[Late] = field(default_factory=list)
    unjudged: set[str] = field(default_factory=set)  # mailboxes with no sent mail


def _late(turn: Turn, now: datetime) -> Late:
    since = aware(turn.first.sent_at)
    return Late(turn.first.client, turn.last.mailbox_id, turn.last.thread_key, turn.last.message_id, since,
                (turn.answered or now) - since, turn.count, turn.answered is not None)


def delivery(messages: Iterable[Message], hours: Callable[[str], int], now: datetime) -> Delivery:
    """`hours` is the reply target of a client."""
    messages = sorted(messages, key=lambda m: aware(m.sent_at))
    counts: dict[tuple[str, str], list[int]] = {}
    for message in messages:
        received_sent = counts.setdefault((message.mailbox_id, message.client), [0, 0])
        received_sent[message.direction == "out"] += 1
    answering = {mailbox for (mailbox, _), (_, sent) in counts.items() if sent}
    judged = [m for m in messages if m.mailbox_id in answering and not one_way(*counts[m.mailbox_id, m.client])]
    # The same email can sit in several mailboxes: a reply from any of them answers it.
    waits = [_late(turn, now) for turn in turns(once_per_email(judged), key=lambda m: m.thread_key)
             if turn.direction == "in" and aware(turn.first.sent_at) >= now - WINDOW]

    def over(wait: Late) -> bool:
        return wait.waited > timedelta(hours=hours(wait.client))

    latest = sorted(waits, key=lambda w: w.since, reverse=True)
    return Delivery(sorted((w for w in waits if not w.answered and over(w)), key=lambda w: w.since),
                    [w for w in latest if w.answered and over(w)], [w for w in latest if w.messages > 1],
                    {m.mailbox_id for m in messages} - answering)
