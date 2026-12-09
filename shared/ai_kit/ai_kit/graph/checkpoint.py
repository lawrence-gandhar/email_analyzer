"""Where a batch's progress is saved: LangGraph's own tables in the application's PostgreSQL."""

from contextlib import AbstractAsyncContextManager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver


def plain_url(sqlalchemy_url: str) -> str:
    """The same address without SQLAlchemy's driver name, which the saver's own connection does not accept."""
    return sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)


def open_checkpointer(database_url: str) -> AbstractAsyncContextManager[AsyncPostgresSaver]:
    """A saver with its own connection, for the length of one job. Tables must already exist."""
    return AsyncPostgresSaver.from_conn_string(plain_url(database_url))


async def setup_checkpointer(database_url: str) -> None:
    """Create the saver's tables if they are missing. Run once by the migrate service, never by web or worker."""
    async with open_checkpointer(database_url) as saver:
        await saver.setup()
