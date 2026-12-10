"""Stored briefings."""

from service_kit.repository import Repository

from app.dashboards.models import Briefing

KEPT = 30  # listed on the page


class BriefingRepository(Repository):
    async def has(self, owner: str, slot: str) -> bool:
        return bool(await self.find(Briefing, Briefing.owner_username == owner, Briefing.slot == slot))

    async def latest(self, owner: str) -> list[Briefing]:
        """Newest first."""
        found = await self.find(Briefing, Briefing.owner_username == owner, order=Briefing.slot.desc())
        return found[:KEPT]
