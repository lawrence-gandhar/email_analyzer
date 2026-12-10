"""Which way a client's feeling is moving: means of the scores of their own emails, never a model's opinion."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.buckets import start, starts
from app.health.facts import EmailFact

FALL = 0.3  # how far the mean score has to drop
# (days in each of the two windows compared, emails needed in each), the longer view first
WINDOWS = ((28, 3), (14, 2))


@dataclass(frozen=True)
class Point:
    start: date
    mean: float | None  # None where nothing was received
    count: int


@dataclass(frozen=True)
class Fall:
    days: int
    before: float
    recent: float
    emails: list[EmailFact]  # of the recent window, the most negative first


def mean(emails: list[EmailFact]) -> float:
    return sum(email.score for email in emails) / len(emails)


def scored(emails: Iterable[EmailFact], as_of: datetime, days: int, ending: int = 0) -> list[EmailFact]:
    """Those with a score received in the `days` that ended `ending` days before `as_of`."""
    last = as_of - timedelta(days=ending)
    return [e for e in emails if e.score is not None and last - timedelta(days=days) < e.date <= last]


def deteriorating(emails: list[EmailFact], as_of: datetime) -> Fall | None:
    for days, enough in WINDOWS:
        recent, before = scored(emails, as_of, days), scored(emails, as_of, days, ending=days)
        if min(len(recent), len(before)) >= enough and round(mean(before) - mean(recent), 6) >= FALL:
            return Fall(days, mean(before), mean(recent), sorted(recent, key=lambda e: (e.score, e.date)))
    return None


def over_time(emails: list[EmailFact], size: str, as_of: datetime) -> list[Point]:
    """The mean score for every week or month from the first scored email to `as_of`."""
    known = [e for e in emails if e.score is not None and e.date <= as_of]
    if not known:
        return []
    grouped: dict[date, list[EmailFact]] = {}
    for email in known:
        grouped.setdefault(start(email.date.date(), size), []).append(email)
    return [Point(key, mean(grouped[key]) if key in grouped else None, len(grouped.get(key, ())))
            for key in starts(min(e.date for e in known).date(), as_of.date(), size)]
