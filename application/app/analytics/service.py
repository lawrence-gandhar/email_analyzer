"""What was processed and what it cost, from counts and labels only: no subject, sender or text is ever read.

An email counts once however often it was analyzed; tokens and money are summed over every analysis, reruns
included, because each one was paid for."""

import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.buckets import start, starts
from app.promptspec import NARRATIVE_TASKS, TASKS


@dataclass(frozen=True)
class UsageRow:
    """One analysis, as much of it as the figures need."""

    owner: str
    mailbox_id: str
    mailbox_name: str
    message_id: str
    status: str
    superseded: bool
    model: str
    input_tokens: int | None
    output_tokens: int | None
    cost: Decimal | None
    reused: bool
    prompts: str
    sentiment: str
    category: str
    created_at: datetime
    sent: bool = False  # a reply we sent, read for promises: paid for, but not an email processed


# (the earliest moment or None for all time, a Staff username or None for everyone) -> the analyses
Reader = Callable[[datetime | None, str | None], Awaitable[list[UsageRow]]]


@dataclass
class Totals:
    emails: int = 0
    analyses: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal(0)
    without_tokens: int = 0  # analyses whose tokens were never recorded
    without_cost: int = 0  # analyses with tokens but no money: no price was set

    def add(self, row: UsageRow) -> None:
        self.analyses += 1
        self.emails += not row.superseded and not row.sent
        self.failed += row.status != "done"
        self.input_tokens += row.input_tokens or 0
        self.output_tokens += row.output_tokens or 0
        self.cost += row.cost or 0
        if row.input_tokens is None:
            self.without_tokens += 1
        elif row.cost is None:
            self.without_cost += 1

    @property
    def per_email(self) -> Decimal | None:
        return self.cost / self.emails if self.emails else None


def totals(rows: Iterable[UsageRow]) -> Totals:
    found = Totals()
    for row in rows:
        found.add(row)
    return found


def grouped(rows: list[UsageRow], key: Callable[[UsageRow], str]) -> list[tuple[str, Totals]]:
    """Totals by group, the most expensive first, then the busiest."""
    groups: dict[str, Totals] = {}
    for row in rows:
        groups.setdefault(key(row), Totals()).add(row)
    return sorted(groups.items(), key=lambda item: (-item[1].cost, -item[1].emails, item[0]))


@dataclass(frozen=True)
class Bucket:
    start: date
    monthly: bool
    spend: Decimal
    emails: int


def over_time(rows: list[UsageRow], first: date | None, today: date) -> list[Bucket]:
    """Spend and emails for each day from `first` to today, empty days included; by month over a long span."""
    first = first or min((row.created_at.date() for row in rows), default=today)
    monthly = (today - first).days > 92
    size = "month" if monthly else "day"
    found: dict[date, tuple[Decimal, int]] = {key: (Decimal(0), 0) for key in starts(first, today, size)}
    for row in rows:
        key = start(row.created_at.date(), size)
        if key in found:
            spend, emails = found[key]
            found[key] = (spend + (row.cost or 0), emails + (not row.superseded and not row.sent))
    return [Bucket(key, monthly, spend, emails) for key, (spend, emails) in sorted(found.items())]


def tokens_by_task(rows: list[UsageRow]) -> dict[str, int]:
    found = dict.fromkeys((*TASKS, *NARRATIVE_TASKS), 0)
    for row in rows:
        try:
            tasks = json.loads(row.prompts or "{}").get("tasks", {})
            for task in found:
                spent = tasks.get(task, {})
                found[task] += (spent.get("input_tokens") or 0) + (spent.get("output_tokens") or 0)
        except (ValueError, AttributeError, TypeError):
            continue  # a damaged value adds nothing
    # Narratives are listed once one has been written.
    return {task: count for task, count in found.items() if task in TASKS or count}


def mix(rows: list[UsageRow], name: str) -> list[tuple[str, int]]:
    """How the current, finished results divide by `sentiment` or `category`, largest first."""
    found: dict[str, int] = {}
    for row in rows:
        value = getattr(row, name)
        if value and not row.sent and not row.superseded and row.status == "done":  # how clients write to us
            found[value] = found.get(value, 0) + 1
    return sorted(found.items(), key=lambda item: (-item[1], item[0]))


@dataclass
class Report:
    rows: list[UsageRow] = field(default_factory=list)
    totals: Totals = field(default_factory=Totals)
    buckets: list[Bucket] = field(default_factory=list)


class AnalyticsService:
    def __init__(self, reader: Reader, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._reader, self._clock = reader, clock

    async def report(self, days: int | None, owner: str | None = None) -> Report:
        """The last `days` days (today included), or everything; for one Staff username, or everyone."""
        today = self._clock().date()
        first = today - timedelta(days=days - 1) if days else None
        since = datetime(first.year, first.month, first.day, tzinfo=UTC) if first else None
        rows = await self._reader(since, owner)
        return Report(rows, totals(rows), over_time(rows, first, today))
