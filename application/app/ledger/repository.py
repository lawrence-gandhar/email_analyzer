"""Rows of the mail ledger."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ledger.models import MailMessage

_BATCH = 500  # how many ids go into one IN (...)


class LedgerRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def threads(self, mailbox_id: str, message_ids: list[str]) -> dict[str, str]:
        """The thread of each of these messages that is already recorded."""
        found: dict[str, str] = {}
        async with self._sessions() as session:
            for start in range(0, len(message_ids), _BATCH):
                query = select(MailMessage.message_id, MailMessage.thread_key).where(
                    MailMessage.mailbox_id == mailbox_id,
                    MailMessage.message_id.in_(message_ids[start:start + _BATCH]))
                found.update((await session.execute(query)).all())
        return found

    async def messages(self, mailbox_id: str, message_ids: list[str]) -> dict[str, MailMessage]:
        async with self._sessions() as session:
            found = await session.scalars(select(MailMessage).where(
                MailMessage.mailbox_id == mailbox_id, MailMessage.message_id.in_(message_ids)))
            return {row.message_id: row for row in found}

    async def traffic(self, mailbox_id: str, client: str) -> tuple[int, int]:
        """How many messages this client sent us, and we sent them."""
        query = select(MailMessage.direction, func.count()).where(
            MailMessage.mailbox_id == mailbox_id, MailMessage.client == client).group_by(MailMessage.direction)
        async with self._sessions() as session:
            counts = dict((await session.execute(query)).all())
        return counts.get("in", 0), counts.get("out", 0)

    async def add(self, rows: list[MailMessage]) -> None:
        if not rows:
            return
        async with self._sessions() as session:
            session.add_all(rows)
            await session.commit()
