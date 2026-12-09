"""Runs a service's Alembic migrations against DATABASE_URL."""

import os

from alembic import context
from sqlalchemy import MetaData, create_engine


def run_migrations(metadata: MetaData) -> None:
    # psycopg 3 serves both the async application and this synchronous run.
    url = os.environ["DATABASE_URL"].replace("+aiosqlite", "")
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
