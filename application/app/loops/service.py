"""Records what is waiting and ranks it by counting, never by asking a model how urgent it is."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.loops.models import OPEN, OpenLoop
from app.loops.repository import LoopRepository


@dataclass(frozen=True)
class Found:
    """One thing an analysis found, with where it belongs."""

    loop_kind: str
    subtype: str
    client: str
    thread_key: str
    message_id: str
    result_id: str
    note: str
    quote: str
    due: str
    opened_at: datetime


@dataclass(frozen=True)
class Entry:
    loop: OpenLoop
    asks: int  # how many things are waiting on us in this conversation
    age_days: int
    overdue: bool


def _plain(text: str) -> str:
    return " ".join(text.lower().split()).strip(" .?!")


def _same(first: str, second: str) -> bool:
    first, second = _plain(first), _plain(second)
    return first in second or second in first


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def ranked(loops: list[OpenLoop], now: datetime) -> list[Entry]:
    """Escalations, then overdue promises, then the conversations asked about most, then the oldest."""
    asks: dict[tuple[str, str], int] = {}
    for loop in loops:
        if loop.loop_kind != "promise":
            key = loop.mailbox_id, loop.thread_key
            asks[key] = asks.get(key, 0) + 1
    today = now.date().isoformat()
    entries = [Entry(loop, 1 if loop.loop_kind == "promise" else asks[loop.mailbox_id, loop.thread_key],
                     max((now - _aware(loop.opened_at)).days, 0), bool(loop.due) and loop.due < today)
               for loop in loops]

    def order(entry: Entry):
        tier = 0 if entry.loop.loop_kind == "escalation" else 1 if entry.overdue else 2
        return tier, -entry.asks, _aware(entry.loop.opened_at), entry.loop.id

    return sorted(entries, key=order)


class LoopService:
    def __init__(self, repository: LoopRepository, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._repository, self._clock = repository, clock

    async def record(self, mailbox_id: str, items: list[Found]) -> list[OpenLoop]:
        """Add what is new. The same ask found again (a rerun, a longer or shorter quote) only points at the
        newest analysis, so a loop somebody closed or dismissed stays that way. Gives back the ones added."""
        added = []
        for item in items:
            known = await self._repository.for_message(mailbox_id, item.message_id)
            twin = next((loop for loop in known if (loop.loop_kind, loop.subtype) == (item.loop_kind, item.subtype)
                         and _same(loop.quote, item.quote)), None)
            if twin:
                await self._repository.change(OpenLoop, twin.uuid, result_id=item.result_id)
                continue
            fingerprint = hashlib.sha256("\x00".join(
                (mailbox_id, item.message_id, item.loop_kind, item.subtype, _plain(item.quote))).encode()).hexdigest()
            row = OpenLoop(mailbox_id=mailbox_id, fingerprint=fingerprint, status=OPEN, **vars(item))
            await self._repository.add(row)
            added.append(row)
        return added

    async def queue(self, mailbox_ids: list[str], kind: str = "") -> list[Entry]:
        entries = ranked(await self._repository.in_status(mailbox_ids, OPEN), self._clock())
        return [entry for entry in entries if not kind or entry.loop.loop_kind == kind]
