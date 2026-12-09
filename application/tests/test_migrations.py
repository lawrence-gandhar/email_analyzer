"""The migrations build exactly the tables the models describe."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from service_kit.db import Base
from sqlalchemy import create_engine, inspect

APPLICATION = Path(__file__).resolve().parents[1]


@pytest.fixture
def upgraded(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/migrated.db"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config(str(APPLICATION / "alembic.ini")), "head")
    return inspect(create_engine(url))


def test_every_model_table_exists_with_its_columns(upgraded):
    import app.accounts.models  # noqa: F401  registers tables
    import app.filters.models  # noqa: F401
    import app.mailboxes.models  # noqa: F401
    from service_kit.audit import models  # noqa: F401

    for name, table in Base.metadata.tables.items():
        assert upgraded.has_table(name), name
        assert {c["name"] for c in upgraded.get_columns(name)} == {c.name for c in table.columns}, name


def test_staff_usernames_are_unique(upgraded):
    assert any(set(u["column_names"]) == {"username"} for u in upgraded.get_unique_constraints("staff"))
