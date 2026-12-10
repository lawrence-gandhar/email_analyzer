"""Builds the briefings that are due and tells their readers."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.dashboards.builder import build
from app.dashboards.models import Briefing
from app.dashboards.repository import BriefingRepository
from app.schedule import DAYS, latest_slot


@dataclass(frozen=True)
class Audience:
    owner: str  # the Staff username, or empty for the one Management shares
    mailbox_ids: list[str]
    notify: list[str]


class BriefingService:
    def __init__(self, repository: BriefingRepository, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._repository, self._clock = repository, clock

    async def build_due(self, frequency: str, hour: int, zone: str, audiences: list[Audience],
                        overview: Callable[..., Awaitable], notify: Callable[..., Awaitable[None]]) -> int:
        """`overview(mailbox_ids, merged, now)` reads what to say. Gives back how many were built."""
        now = self._clock()
        slot = latest_slot(now, frequency, hour, zone)
        built = 0
        for audience in audiences:
            if await self._repository.has(audience.owner, slot):
                continue
            found = await overview(audience.mailbox_ids, not audience.owner, now)
            sections = build(found, now - timedelta(days=DAYS[frequency]), now)
            try:
                await self._repository.add(Briefing(owner_username=audience.owner, frequency=frequency, slot=slot,
                                                    sections=json.dumps(sections)))
            except IntegrityError:  # another check built it first
                continue
            built += 1
            count = sum(len(section["lines"]) for section in sections)
            if count:
                for username in audience.notify:
                    await notify(username, f"Your {frequency} briefing is ready",
                                 f"{count} item{'s' if count != 1 else ''} to look at.", "success")
        return built

    async def latest(self, owner: str) -> list[Briefing]:
        return await self._repository.latest(owner)
