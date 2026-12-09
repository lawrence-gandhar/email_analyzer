from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from service_kit.audit.models import AuditEvent


class AuditRepository(Protocol):
    async def add(self, event: AuditEvent) -> None: ...

    async def recent(self, limit: int, offset: int = 0) -> list[AuditEvent]: ...

    async def count(self) -> int: ...


class SqlAuditRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, event: AuditEvent) -> None:
        async with self._sessions.begin() as session:
            session.add(event)

    async def recent(self, limit: int, offset: int = 0) -> list[AuditEvent]:
        async with self._sessions() as session:
            query = select(AuditEvent).order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            return list(await session.scalars(query.limit(limit).offset(offset)))

    async def count(self) -> int:
        async with self._sessions() as session:
            return await session.scalar(select(func.count()).select_from(AuditEvent))
