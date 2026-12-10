"""Who answered whom, and how long it took, from the dates and directions of a conversation's messages."""

from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


def aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def conversation(message) -> Hashable:
    return message.mailbox_id, message.thread_key


@dataclass
class Turn:
    """What one side wrote in a conversation before the other answered."""

    first: object  # the message that started the wait
    last: object
    count: int = 1
    answered: datetime | None = None  # when the other side wrote back

    @property
    def direction(self) -> str:
        return self.first.direction


def turns(messages: Iterable, key: Callable = conversation) -> list[Turn]:
    """Every turn, answered or still waiting. `messages` are in date order and each has a `direction`, a `sent_at`
    and what `key` reads to tell conversations apart."""
    found: list[Turn] = []
    latest: dict[Hashable, Turn] = {}
    for message in messages:
        turn = latest.get(key(message))
        if turn and turn.direction == message.direction:
            turn.last, turn.count = message, turn.count + 1
            continue
        if turn:
            turn.answered = aware(message.sent_at)
        latest[key(message)] = turn = Turn(message, message)
        found.append(turn)
    return found


def replies(messages: Iterable) -> dict[str, list[tuple[datetime, timedelta]]]:
    """For each side, (when it answered, how long after the other first wrote), the earliest answer first."""
    found: dict[str, list[tuple[datetime, timedelta]]] = {"in": [], "out": []}
    for turn in turns(messages):
        if turn.answered:
            answerer = "out" if turn.direction == "in" else "in"
            found[answerer].append((turn.answered, turn.answered - aware(turn.first.sent_at)))
    return {side: sorted(answers, key=lambda answer: answer[0]) for side, answers in found.items()}


def took(duration: timedelta | None) -> str:
    if duration is None:
        return "—"
    minutes = int(duration.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} days"
