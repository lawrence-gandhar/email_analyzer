"""Data access for the companion app."""

from datetime import datetime

from service_kit.repository import Repository
from sqlalchemy import delete, or_, select, update

from app.companion.models import CompanionDevice, CompanionLog, CompanionMessage


class CompanionRepository(Repository):
    async def rotate(self, device_id: str, old_hash: str, new_hash: str, expires_at: datetime,
                     seen_at: datetime) -> bool:
        """Replace the refresh token only while the old one is still the current one."""
        async with self._sessions.begin() as session:
            result = await session.execute(update(CompanionDevice).where(
                CompanionDevice.uuid == device_id, CompanionDevice.refresh_hash == old_hash,
                CompanionDevice.revoked_at.is_(None)
            ).values(refresh_hash=new_hash, expires_at=expires_at, last_seen_at=seen_at))
        return result.rowcount > 0

    async def message(self, mailbox_id: str, folder: str, message_id: str) -> CompanionMessage | None:
        found = await self.find(CompanionMessage, CompanionMessage.mailbox_id == mailbox_id,
                                CompanionMessage.folder == folder, CompanionMessage.message_id == message_id)
        return found[0] if found else None

    async def store(self, row: CompanionMessage, replaces: CompanionMessage | None = None) -> None:
        async with self._sessions.begin() as session:
            if replaces is not None:
                await session.execute(delete(CompanionMessage).where(CompanionMessage.id == replaces.id))
            session.add(row)

    async def matched_incoming(self, mailbox_id: str, message_ids: list[str]) -> bool:
        query = select(CompanionMessage.id).where(
            CompanionMessage.mailbox_id == mailbox_id, CompanionMessage.folder == "inbox",
            CompanionMessage.matched.is_(True), CompanionMessage.message_id.in_(message_ids[-200:])).limit(1)
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def matched_after(self, mailbox_id: str, number: int, limit: int,
                            folder: str = "inbox") -> list[CompanionMessage]:
        query = select(CompanionMessage).where(
            CompanionMessage.mailbox_id == mailbox_id, CompanionMessage.folder == folder,
            CompanionMessage.matched.is_(True), CompanionMessage.id > number
        ).order_by(CompanionMessage.id).limit(limit)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def with_text(self, mailbox_id: str, message_id: str) -> CompanionMessage | None:
        """The stored email with this Message-ID that still has its words, the received copy first."""
        rows = await self.find(
            CompanionMessage, CompanionMessage.mailbox_id == mailbox_id, CompanionMessage.message_id == message_id,
            or_(CompanionMessage.body_text != "", CompanionMessage.body_html != ""), order=CompanionMessage.folder)
        return rows[0] if rows else None

    async def numbers(self, mailbox_id: str, folder: str, since: datetime) -> list[int]:
        query = select(CompanionMessage.id).where(
            CompanionMessage.mailbox_id == mailbox_id, CompanionMessage.folder == folder,
            or_(CompanionMessage.sent_at.is_(None), CompanionMessage.sent_at >= since)
        ).order_by(CompanionMessage.id)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def by_numbers(self, mailbox_id: str, folder: str, numbers: list[int]) -> list[CompanionMessage]:
        found: list[CompanionMessage] = []
        for start in range(0, len(numbers), 500):
            found += await self.find(
                CompanionMessage, CompanionMessage.mailbox_id == mailbox_id, CompanionMessage.folder == folder,
                CompanionMessage.id.in_(numbers[start:start + 500]), order=CompanionMessage.id)
        return found

    async def recent_log(self, owner: str | None, limit: int) -> list[CompanionLog]:
        query = select(CompanionLog).order_by(CompanionLog.id.desc()).limit(limit)
        if owner is not None:
            query = query.where(CompanionLog.owner_username == owner)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def signed_in(self, owner: str, moment: datetime) -> list[CompanionDevice]:
        return await self.find(
            CompanionDevice, CompanionDevice.owner_username == owner, CompanionDevice.revoked_at.is_(None),
            CompanionDevice.expires_at > moment, order=CompanionDevice.created_at)
