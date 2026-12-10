"""Rows of the mail ledger."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ledger.models import MailMessage
from app.ledger.silence import Message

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

    async def history(self, mailbox_ids: list[str], since: datetime) -> list[Message]:
        if not mailbox_ids:
            return []
        query = select(MailMessage.mailbox_id, MailMessage.thread_key, MailMessage.direction, MailMessage.client,
                       MailMessage.sent_at, MailMessage.message_id).where(MailMessage.mailbox_id.in_(mailbox_ids), MailMessage.sent_at >= since)
        async with self._sessions() as session:
            return [Message(*row) for row in await session.execute(query)]

    async def traffic(self, mailbox_id: str, client: str) -> tuple[int, int]:
        """How many messages this client sent us, and we sent them."""
        query = select(MailMessage.direction, func.count()).where(
            MailMessage.mailbox_id == mailbox_id, MailMessage.client == client).group_by(MailMessage.direction)
        async with self._sessions() as session:
            counts = dict((await session.execute(query)).all())
        return counts.get("in", 0), counts.get("out", 0)

    async def latest_replies(self, mailbox_id: str, thread_keys: list[str]) -> dict[str, datetime]:
        """When we last wrote in each of these conversations."""
        return await self._latest_out(MailMessage.thread_key, mailbox_id, thread_keys)

    async def latest_quotes(self, mailbox_id: str, clients: list[str]) -> dict[str, datetime]:
        """When we last sent each of these clients a quote or proposal."""
        return await self._latest_out(MailMessage.client, mailbox_id, clients, MailMessage.carries_quote.is_(True))

    async def _latest_out(self, column, mailbox_id: str, values: list[str], *extra) -> dict[str, datetime]:
        if not values:
            return {}
        query = select(column, func.max(MailMessage.sent_at)).where(
            MailMessage.mailbox_id == mailbox_id, MailMessage.direction == "out", column.in_(values),
            *extra).group_by(column)
        async with self._sessions() as session:
            return dict((await session.execute(query)).all())

    async def fill(self, mailbox_id: str, people: dict[str, dict[str, str]], sent_here: bool) -> None:
        """Addresses for rows that have none yet."""
        async with self._sessions.begin() as session:
            for message_id, values in people.items():
                mine = (MailMessage.mailbox_id == mailbox_id, MailMessage.message_id == message_id)
                await session.execute(update(MailMessage).where(*mine, MailMessage.recipients.is_(None))
                                      .values(**values))
                if sent_here:
                    await session.execute(update(MailMessage).where(*mine).values(sent_here=True))

    async def sent_here(self, mailbox_id: str, message_ids: list[str]) -> None:
        async with self._sessions.begin() as session:
            for start in range(0, len(message_ids), _BATCH):
                await session.execute(update(MailMessage).where(
                    MailMessage.mailbox_id == mailbox_id,
                    MailMessage.message_id.in_(message_ids[start:start + _BATCH])).values(sent_here=True))

    async def add(self, rows: list[MailMessage]) -> None:
        if not rows:
            return
        async with self._sessions() as session:
            session.add_all(rows)
            await session.commit()
