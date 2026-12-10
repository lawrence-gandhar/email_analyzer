"""Who answered whom, and how long it took, from the dates and directions of a conversation's messages."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta


def aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def replies(messages: Iterable) -> dict[str, list[tuple[datetime, timedelta]]]:
    """For each side, (when it answered, how long after the other first wrote). `messages` are in date order and
    each has a `mailbox_id`, `thread_key`, `direction` and `sent_at`."""
    found: dict[str, list[tuple[datetime, timedelta]]] = {"in": [], "out": []}
    waiting: dict[tuple[str, str], tuple[str, datetime]] = {}  # who spoke first of those not yet answered
    for message in messages:
        key, moment = (message.mailbox_id, message.thread_key), aware(message.sent_at)
        first = waiting.get(key)
        if first is None or first[0] != message.direction:
            if first:
                found[message.direction].append((moment, moment - first[1]))
            waiting[key] = message.direction, moment
    return found
