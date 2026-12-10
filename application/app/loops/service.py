"""Records what is waiting and ranks it by counting, never by asking a model how urgent it is."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.evidence import plain, same
from app.loops.models import ARCHIVED, DISMISSED, DONE, OPEN, OpenLoop
from app.loops.repository import LoopRepository


UNTOUCHED = timedelta(days=90)  # a loop this old with nothing happening is put away
UNOWNED = timedelta(days=2)  # waiting longer than this with no owner is a gap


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
    sale_type: str = ""  # these three are the model's suggestions about an opportunity
    interest: str = ""
    expected: str = ""


@dataclass(frozen=True)
class Entry:
    loop: OpenLoop
    asks: int  # how many things are waiting on us in this conversation
    age_days: int
    overdue: bool


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def ownership_gap(loop: OpenLoop, now: datetime) -> bool:
    return loop.status == OPEN and not loop.owner and now - _aware(loop.opened_at) > UNOWNED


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
                         and same(loop.quote, item.quote)), None)
            if twin:
                newer = {name: getattr(item, name) for name in ("sale_type", "interest", "expected")
                         if getattr(item, name)}
                await self._repository.change(OpenLoop, twin.uuid, result_id=item.result_id, **newer)
                continue
            fingerprint = hashlib.sha256("\x00".join(
                (mailbox_id, item.message_id, item.loop_kind, item.subtype, plain(item.quote))).encode()).hexdigest()
            row = OpenLoop(mailbox_id=mailbox_id, fingerprint=fingerprint, status=OPEN, **vars(item))
            await self._repository.add(row)
            added.append(row)
        return added

    async def settle(self, mailbox_id: str, loops: list[OpenLoop], replies: dict[str, datetime],
                     quotes: dict[str, datetime]) -> None:
        """Close what we have since answered. `replies` is our latest mail in each conversation, `quotes` our latest
        quote to each client. No model decides any of this."""
        now = self._clock()
        for loop in loops:
            since = _aware(loop.closed_at or loop.opened_at)
            by_quote = loop.loop_kind == "opportunity"
            answered = quotes.get(loop.client) if by_quote else replies.get(loop.thread_key)
            if answered and _aware(answered) > since:
                await self._repository.change(
                    OpenLoop, loop.uuid, status=DONE, closed_at=now,
                    closed_reason="quote_sent" if by_quote else "replied", verdict="real" if by_quote else "")
            elif since < now - UNTOUCHED:
                await self._repository.change(OpenLoop, loop.uuid, status=ARCHIVED, closed_at=now,
                                              closed_reason="expired")

    async def waiting(self, mailbox_id: str) -> list[OpenLoop]:
        return await self._repository.in_status([mailbox_id], OPEN)

    async def done(self, mailbox_ids: list[str], loop_id: str, username: str) -> None:
        """Also confirms one a reply had closed, which keeps its time: confirming late does not make it late."""
        loop = await self._repository.get(OpenLoop, loop_id)
        closed = {} if loop and loop.status == DONE else {"closed_at": self._clock()}
        await self._decide(mailbox_ids, loop_id, status=DONE, closed_reason="manual", verdict="real",
                           verdict_by=username, **closed)

    async def not_real(self, mailbox_ids: list[str], loop_id: str, username: str) -> None:
        """The finding was wrong. The row stays, as a labelled example."""
        await self._decide(mailbox_ids, loop_id, status=DISMISSED, closed_reason="not_real", verdict="not_real",
                           verdict_by=username, closed_at=self._clock())

    async def reopen(self, mailbox_ids: list[str], loop_id: str) -> None:
        await self._decide(mailbox_ids, loop_id, status=OPEN, closed_reason="", verdict="", verdict_by="",
                           closed_at=self._clock())

    async def assign(self, mailbox_ids: list[str], loop_id: str, owner: str) -> OpenLoop:
        """Say who looks after it; an empty name takes the owner away. The caller has checked the name."""
        return await self._decide(mailbox_ids, loop_id, owner=owner)

    async def _decide(self, mailbox_ids: list[str], loop_id: str, **values) -> OpenLoop:
        loop = await self._repository.get(OpenLoop, loop_id)
        if loop is None or loop.mailbox_id not in mailbox_ids:
            raise LookupError(loop_id)
        await self._repository.change(OpenLoop, loop.uuid, **values)
        return loop

    async def closed(self, mailbox_ids: list[str], kind: str = "") -> list[OpenLoop]:
        """What is no longer waiting, the latest first."""
        loops = await self._repository.closed(mailbox_ids)
        return [loop for loop in loops if not kind or loop.loop_kind == kind]

    async def queue(self, mailbox_ids: list[str], kind: str = "") -> list[Entry]:
        entries = ranked(await self._repository.in_status(mailbox_ids, OPEN), self._clock())
        return [entry for entry in entries if not kind or entry.loop.loop_kind == kind]
