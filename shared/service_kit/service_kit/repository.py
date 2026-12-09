"""Data access every module needs. A module adds its own queries in a subclass."""

from typing import TypeVar

from service_kit.columns import now
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

Row = TypeVar("Row")


def _reference(model):
    return model.uuid if hasattr(model, "uuid") else model.id


class Repository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, model: type[Row], row_id: str) -> Row | None:
        """By reference: the `uuid` column when the model has one, otherwise its primary key."""
        if hasattr(model, "uuid"):
            found = await self.find(model, model.uuid == row_id)
            return found[0] if found else None
        async with self._sessions() as session:
            return await session.get(model, row_id)

    async def find(self, model: type[Row], *where, order=None) -> list[Row]:
        query = select(model).where(*where)
        if order is not None:
            query = query.order_by(order)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def add(self, *rows) -> None:
        async with self._sessions.begin() as session:
            session.add_all(rows)

    async def change(self, model: type[Row], row_id: str, **values) -> bool:
        """Update a row only if it still exists, so a late job cannot bring one back."""
        if hasattr(model, "updated_at"):
            values.setdefault("updated_at", now())
        async with self._sessions.begin() as session:
            result = await session.execute(update(model).where(_reference(model) == row_id).values(**values))
        return result.rowcount > 0

    async def remove(self, model, *where) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(model).where(*where))
