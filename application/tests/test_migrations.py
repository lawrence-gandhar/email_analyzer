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


def test_integer_ids_keep_the_old_key_as_a_unique_uuid(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/ids.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(APPLICATION / "alembic.ini"))
    command.upgrade(config, "0006")
    engine = create_engine(url)
    with engine.begin() as db:
        for key, at in (("bbb", "2026-01-02"), ("aaa", "2026-01-01")):
            db.exec_driver_sql(
                "INSERT INTO mailbox VALUES (?, 'alice', 'n', 'imap', 'h', 993, 'ssl', 'u', 't', 'k', 15, 1, NULL, '', NULL, ?)",
                (key, at))
        db.exec_driver_sql("INSERT INTO filter_rule VALUES ('r1', 'bbb', 'subject', 'contains', 'x', 1, '2026-01-03')")
    command.upgrade(config, "head")
    with engine.connect() as db:
        assert db.exec_driver_sql("SELECT id, uuid FROM mailbox ORDER BY id").all() == [(1, "aaa"), (2, "bbb")]
        assert db.exec_driver_sql("SELECT mailbox_id FROM filter_rule").scalar() == "bbb"
    found = inspect(engine)
    assert found.get_pk_constraint("mailbox")["constrained_columns"] == ["id"]
    assert any(u["column_names"] == ["uuid"] for u in found.get_unique_constraints("mailbox"))
    command.downgrade(config, "0006")
    with engine.connect() as db:
        assert db.exec_driver_sql("SELECT id FROM mailbox ORDER BY id").scalars().all() == ["aaa", "bbb"]
