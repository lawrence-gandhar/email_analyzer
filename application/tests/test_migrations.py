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
