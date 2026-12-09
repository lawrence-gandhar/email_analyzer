from service_kit.repository import Repository
from sqlalchemy import func, select, update

from app.notifications.models import Notification

SHOWN = 20


class NotificationRepository(Repository):
    async def latest(self, username: str) -> list[Notification]:
        async with self._sessions() as session:
            result = await session.scalars(select(Notification).where(Notification.owner_username == username)
                                           .order_by(Notification.id.desc()).limit(SHOWN))
            return list(result)

    async def unread_count(self, username: str) -> int:
        async with self._sessions() as session:
            return await session.scalar(select(func.count()).select_from(Notification).where(
                Notification.owner_username == username, Notification.is_read.is_(False))) or 0

    async def mark_all_read(self, username: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(update(Notification).where(
                Notification.owner_username == username, Notification.is_read.is_(False)).values(is_read=True))
