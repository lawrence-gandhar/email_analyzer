"""The people at a client, worked out from the mail ledger on reading. Counted; no model is asked."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from app.replies import aware

ROLES = {"decision_maker": "Decision maker", "influencer": "Influencer", "technical": "Technical",
         "procurement": "Procurement", "project": "Project"}
INFLUENCE = {"high": "High", "medium": "Medium", "low": "Low"}
ENOUGH_MESSAGES = 15
ONE_PERSON = 80  # percent of a client's messages that one colleague alone holds


@dataclass(frozen=True)
class Line:
    """One message of one mailbox. `contact` wrote it (empty for ours); `recipients` are theirs in To and Cc."""

    owner: str  # whose mailbox
    client: str
    message_id: str
    thread_key: str
    direction: str  # in | out
    sent_at: datetime
    contact: str = ""
    recipients: tuple[str, ...] = ()
    read: bool = True  # whether its addresses have been read
    score: float | None = None  # sentiment, of an analyzed email from them


@dataclass(frozen=True)
class Contact:
    client: str
    address: str
    wrote: int
    included: int  # messages addressed or copied to them
    last_wrote: datetime | None
    last_seen: datetime
    mean_score: float | None
    scored: int
    silent: bool  # quiet for longer than is usual for them
    owners: tuple[str, ...]  # whose mailboxes hold them


@dataclass(frozen=True)
class Dependency:
    total: int  # the client's messages, each once
    people: int  # whose mailboxes have seen the client
    person: str = ""  # who alone holds most of them
    share: int = 0
    only_contact: str = ""  # the one person at the client who ever writes


def _once(lines: Iterable[Line]) -> list[Line]:
    """Each message once, however many mailboxes hold it."""
    found: dict[str, Line] = {}
    for item in lines:
        kept = found.get(item.message_id)
        if kept is None or (kept.score is None and item.score is not None):
            found[item.message_id] = item
    return list(found.values())


def contacts(lines: Iterable[Line], now: datetime, silence: Callable) -> list[Contact]:
    """Those who write most first. `silence` takes (address, thread, direction, when) and says who has gone quiet."""
    lines = list(lines)
    wrote: dict[tuple[str, str], list[Line]] = {}
    included: dict[tuple[str, str], list[Line]] = {}
    owners: dict[tuple[str, str], set[str]] = {}
    for item in lines:
        for address in (item.contact, *item.recipients):
            if address:
                owners.setdefault((item.client, address), set()).add(item.owner)
    for item in _once(lines):
        if item.contact:
            wrote.setdefault((item.client, item.contact), []).append(item)
        for address in item.recipients:
            included.setdefault((item.client, address), []).append(item)
    quiet = silence([(address, item.thread_key, direction, item.sent_at)
                     for found, direction in ((wrote, "in"), (included, "out"))
                     for (_, address), items in found.items() for item in items
                     if direction == "in" or item.direction == "out"])
    people = []
    for key in owners:
        mine, sent = wrote.get(key, []), included.get(key, [])
        if not mine and not sent:
            continue
        scores = [item.score for item in mine if item.score is not None]
        people.append(Contact(
            *key, len(mine), len(sent), max((aware(i.sent_at) for i in mine), default=None),
            max(aware(i.sent_at) for i in (*mine, *sent)), sum(scores) / len(scores) if scores else None,
            len(scores), bool(quiet.get(key[1])), tuple(sorted(owners[key]))))
    return sorted(people, key=lambda c: (-c.wrote, -c.included, c.address))


def dependency(lines: Iterable[Line]) -> Dependency:
    """Of one client's lines, from the connected mailboxes only."""
    lines = list(lines)
    held: dict[str, set[str]] = {}
    for item in lines:
        held.setdefault(item.message_id, set()).add(item.owner)
    people = set().union(*held.values()) if held else set()
    total = len(held)
    found = Dependency(total, len(people))
    if total < ENOUGH_MESSAGES:
        return found
    alone: dict[str, int] = {}
    for owners in held.values():
        if len(owners) == 1:
            alone[next(iter(owners))] = alone.get(next(iter(owners)), 0) + 1
    person, count = max(alone.items(), key=lambda pair: pair[1], default=("", 0))
    incoming = [item for item in lines if item.direction == "in"]
    writers = {item.contact for item in incoming}
    only = next(iter(writers)) if len(writers) == 1 and all(item.read for item in incoming) else ""
    heavy = len(people) > 1 and count * 100 >= ONE_PERSON * total
    return Dependency(total, len(people), person if heavy else "", round(100 * count / total) if heavy else 0, only)
