"""Seeding writes version 1 of each system prompt once, and never over what the Admin saved."""

from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.prompts.models import PromptVersion
from app.promptspec import DEFAULTS
from app.seed import SEEDERS, seed


def test_seeding_writes_the_default_prompts_once_and_keeps_later_edits(tmp_path, monkeypatch):
    path = tmp_path / "seed.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
    assert seed() == len(SEEDERS)
    with Session(engine) as session:
        session.add(PromptVersion(task="summary", mailbox_id="", version=2, instructions="Mine.", created_by="Admin"))
        session.commit()
    seed()
    with Session(engine) as session:
        rows = list(session.scalars(select(PromptVersion).order_by(PromptVersion.task, PromptVersion.version)))
    assert [(r.task, r.version) for r in rows] == [("category", 1), ("promises", 1), ("sentiment", 1), ("signals", 1), ("summary", 1), ("summary", 2)]
    assert rows[0].instructions == DEFAULTS["category"] and rows[-1].instructions == "Mine."
