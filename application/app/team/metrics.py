"""How each person communicated, counted from their own mailboxes over 90 days. No model is asked, nothing is scored
and nobody is ranked: volume and speed are not productivity."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from app.replies import aware, turns

WINDOW = timedelta(days=90)


@dataclass(frozen=True)
class Mail:
    mailbox_id: str
    thread_key: str
    direction: str  # in | out
    sent_at: datetime
    mine: bool  # ours, and from this mailbox's own Sent folder


@dataclass(frozen=True)
class Loop:
    kind: str  # escalation | question | promise | opportunity
    opened_at: datetime
    due: str  # YYYY-MM-DD for a dated promise
    open: bool


@dataclass(frozen=True)
class Person:
    username: str
    mails: tuple[Mail, ...] | list[Mail] = ()
    loops: tuple[Loop, ...] | list[Loop] = ()  # not the ones marked not real
    appreciation: tuple[datetime, ...] | list[datetime] = ()


@dataclass(frozen=True)
class Figures:
    reply: timedelta | None  # the middle one; None when nothing sent can show it
    replies: int
    sent: int | None
    proactive: int | None  # we wrote first, or again without being asked
    reactive: int | None  # we answered the client
    waiting: int
    overdue: int
    escalations: int
    appreciation: int


def _sending(person: Person, now: datetime) -> tuple[list[timedelta], int, int] | None:
    """Reply times and the proactive and reactive counts; None for a mailbox whose sent mail is not seen."""
    if not any(m.mine for m in person.mails):
        return None
    # What a colleague sent still ends the client's wait, so it takes part in the conversation but is not counted.
    mails = sorted(person.mails, key=lambda m: aware(m.sent_at))
    times = [turn.answered - aware(turn.first.sent_at) for turn in turns(mails)
             if turn.direction == "in" and turn.answered and turn.answered >= now - WINDOW
             and any(m.mine and aware(m.sent_at) == turn.answered and (m.mailbox_id, m.thread_key)
                     == (turn.first.mailbox_id, turn.first.thread_key) for m in mails)]
    before: dict[tuple[str, str], str] = {}
    proactive = reactive = 0
    for item in mails:
        key = item.mailbox_id, item.thread_key
        if item.mine and aware(item.sent_at) >= now - WINDOW:
            if before.get(key) == "in":
                reactive += 1
            else:
                proactive += 1
        before[key] = item.direction
    return times, proactive, reactive


def together(people: Iterable[Person], now: datetime) -> Figures:
    """One set of figures for several people, as a team."""
    people = list(people)
    sending = [found for person in people if (found := _sending(person, now))]
    times = [wait for found, _, _ in sending for wait in found]
    proactive = sum(found[1] for found in sending) if sending else None
    reactive = sum(found[2] for found in sending) if sending else None
    loops = [loop for person in people for loop in person.loops]
    today = now.date().isoformat()
    return Figures(
        median(times) if times else None, len(times), None if proactive is None else proactive + reactive, proactive,
        reactive, sum(loop.open for loop in loops),
        sum(loop.open and loop.kind == "promise" and bool(loop.due) and loop.due < today for loop in loops),
        sum(loop.kind == "escalation" and aware(loop.opened_at) >= now - WINDOW for loop in loops),
        sum(aware(at) >= now - WINDOW for person in people for at in person.appreciation))


def figures(person: Person, now: datetime) -> Figures:
    return together([person], now)
