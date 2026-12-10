"""Which day, week or month a date is counted in, for anything shown over time."""

from datetime import date, timedelta


def start(day: date, size: str) -> date:
    """`size` is day, week (from Monday) or month."""
    if size == "month":
        return day.replace(day=1)
    return day - timedelta(days=day.weekday()) if size == "week" else day


def starts(first: date, last: date, size: str) -> list[date]:
    """The start of every bucket from `first` to `last`, those with nothing in them included."""
    found: dict[date, None] = {}
    day = first
    while day <= last:
        found.setdefault(start(day, size))
        day += timedelta(days=1)
    return list(found)
