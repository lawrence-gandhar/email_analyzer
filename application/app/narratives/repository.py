from datetime import datetime
from decimal import Decimal

from service_kit.repository import Repository
from sqlalchemy import delete, func, select

from app.narratives.models import Narrative, NarrativeUsage


class NarrativeRepository(Repository):
    async def one(self, owner: str, view: str, kind: str, client: str) -> Narrative | None:
        found = await self.find(Narrative, Narrative.owner_username == owner, Narrative.view == view,
                                Narrative.kind == kind, Narrative.client == client)
        return found[0] if found else None

    async def replace(self, row: Narrative) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Narrative).where(
                Narrative.owner_username == row.owner_username, Narrative.view == row.view,
                Narrative.kind == row.kind, Narrative.client == row.client))
            session.add(row)

    async def usage(self) -> list[NarrativeUsage]:
        return await self.find(NarrativeUsage, order=NarrativeUsage.id)

    async def spent_since(self, since: datetime) -> Decimal:
        async with self._sessions() as session:
            found = await session.scalar(select(func.sum(NarrativeUsage.cost)).where(
                NarrativeUsage.created_at >= since))
        return Decimal(found or 0)

    async def count(self, model) -> int:
        return len(await self.find(model))
