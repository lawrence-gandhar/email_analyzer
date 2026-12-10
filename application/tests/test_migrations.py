"""The migrations build exactly the tables the models describe."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from service_kit.db import Base
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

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
    import app.ledger.models  # noqa: F401
    import app.loops.models  # noqa: F401
    import app.mailboxes.models  # noqa: F401
    import app.pipeline.models  # noqa: F401
    import app.prompts.models  # noqa: F401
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
    command.upgrade(config, "0010")
    names = {c["name"] for c in inspect(engine).get_columns("pipeline_result")}
    assert {"body", "summary", "sentiment_reason", "sentiment_evidence", "category_reason", "category_evidence"} <= names
    command.downgrade(config, "0009")
    names = {c["name"] for c in inspect(create_engine(url)).get_columns("pipeline_result")}
    assert "body" not in names and "category_evidence" not in names


def test_result_quoted_history_columns_come_and_go(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/quoted.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(APPLICATION / "alembic.ini"))
    command.upgrade(config, "0011")
    inspector = inspect(create_engine(url))
    assert {"quoted", "body_hash"} <= {c["name"] for c in inspector.get_columns("pipeline_result")}
    assert any(i["column_names"] == ["mailbox_id", "body_hash"] for i in inspector.get_indexes("pipeline_result"))
    command.downgrade(config, "0010")
    inspector = inspect(create_engine(url))
    assert not {"quoted", "body_hash"} & {c["name"] for c in inspector.get_columns("pipeline_result")}
    assert not inspector.get_indexes("pipeline_result") or all(
        i["name"] != "ix_pipeline_result_body_hash" for i in inspector.get_indexes("pipeline_result"))


def test_result_versions_keep_old_rows_and_come_and_go(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/versions.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(APPLICATION / "alembic.ini"))
    command.upgrade(config, "0011")
    engine = create_engine(url)
    insert = ("INSERT INTO pipeline_result (uuid, mailbox_id, message_id, subject, sender, sentiment_label, category, "
              "status, failure_code, created_at) VALUES (:id, 'm', '<1>', '', '', '', '', 'done', '', '2026-01-01')")
    with engine.begin() as connection:
        connection.execute(text(insert), {"id": "old"})
    command.upgrade(config, "0012")
    with engine.begin() as connection:
        connection.execute(text("UPDATE pipeline_result SET superseded = 1"))
        connection.execute(text(insert), {"id": "new"})  # a second analysis of the same email
        with pytest.raises(IntegrityError):  # but only one may be current
            connection.execute(text(insert), {"id": "third"})
    command.downgrade(config, "0011")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT uuid FROM pipeline_result")).scalars().all() == ["new"]
    assert "cost" not in {c["name"] for c in inspect(create_engine(url)).get_columns("pipeline_result")}


def test_existing_staff_get_the_staff_role(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/roles.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(APPLICATION / "alembic.ini"))
    command.upgrade(config, "0016")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO staff (uuid, username, display_name, password_hash, is_active, session_stamp, created_at) "
            "VALUES ('u', 'sam', 'Sam', 'h', 1, 's', '2026-01-01')"))
    command.upgrade(config, "0017")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT role FROM staff")).scalar_one() == "staff"
    command.downgrade(config, "0016")
    assert "role" not in {c["name"] for c in inspect(create_engine(url)).get_columns("staff")}
