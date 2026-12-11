"""Moves what is already stored under the right client when the list changes."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class Rekey:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def __call__(self, owner: str, renamed: dict[str, str], addresses: set[str]) -> None:
        return None
