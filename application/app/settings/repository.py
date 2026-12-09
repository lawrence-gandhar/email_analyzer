from service_kit.repository import Repository

from app.settings.models import AppSetting


class SettingsRepository(Repository):
    async def all(self) -> dict[str, AppSetting]:
        return {row.id: row for row in await self.find(AppSetting)}

    async def put(self, rows: list[AppSetting]) -> None:
        async with self._sessions.begin() as session:
            for row in rows:
                await session.merge(row)
