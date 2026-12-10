from service_kit.repository import Repository
from sqlalchemy import select

from app.settings.models import AppSetting, ClientTarget


class SettingsRepository(Repository):
    async def all(self) -> dict[str, AppSetting]:
        return {row.id: row for row in await self.find(AppSetting)}

    async def put(self, rows: list[AppSetting]) -> None:
        async with self._sessions.begin() as session:
            for row in rows:
                await session.merge(row)

    async def client_targets(self) -> list[ClientTarget]:
        return await self.find(ClientTarget)

    async def put_client_target(self, client: str, hours: int | None, username: str) -> None:
        """None takes the client's own value away."""
        async with self._sessions.begin() as session:
            row = await session.scalar(select(ClientTarget).where(ClientTarget.client == client))
            if hours is None:
                if row:
                    await session.delete(row)
            elif row:
                row.reply_hours, row.set_by = hours, username
            else:
                session.add(ClientTarget(client=client, reply_hours=hours, set_by=username))
