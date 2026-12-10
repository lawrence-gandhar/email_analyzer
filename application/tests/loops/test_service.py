"""The queue: what is recorded once, and what comes first."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.loops.repository import LoopRepository
from app.loops.service import Found, LoopService, ranked

NOW = datetime(2026, 6, 10, tzinfo=UTC)


@pytest.fixture
def loops(tmp_path):
    url = f"sqlite:///{tmp_path}/o.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    return LoopService(LoopRepository(sessions), clock=lambda: NOW)


def found(quote, kind="question", message="<1@x>", thread="<1@x>", days=1, **extra):
    return Found(loop_kind=kind, subtype=extra.get("subtype", ""), client="acme.com", thread_key=thread,
                 message_id=message, result_id=extra.get("result", "r1"), note="note", quote=quote,
                 due=extra.get("due", ""), opened_at=NOW - timedelta(days=days))


def record(loops, *items):
    asyncio.run(loops.record("m1", list(items)))


def listed(loops, kind=""):
    return asyncio.run(loops.queue(["m1"], kind))


def test_the_same_ask_is_recorded_once_however_it_is_quoted(loops):
    record(loops, found("Can you send the invoice?"))
    record(loops, found("can you  send the invoice", result="r2"))
    record(loops, found("send the invoice", result="r3"))
    [only] = listed(loops)
    assert only.loop.result_id == "r3" and only.loop.status == "open"
    record(loops, found("Can you send the invoice?", message="<2@x>"))
    assert len(listed(loops)) == 2


def test_escalations_come_first_then_overdue_promises_then_asks_and_age(loops):
    record(loops, found("old single", message="<a>", thread="<a>", days=30),
           found("asked once", message="<b1>", thread="<b>", days=5),
           found("asked again", message="<b2>", thread="<b>", days=2),
           found("late promise", "promise", "<c>", "<c>", days=3, due="2026-06-01"),
           found("future promise", "promise", "<d>", "<d>", days=40, due="2026-07-01"),
           found("we will cancel", "escalation", "<e>", "<e>", days=1, subtype="cancellation_threat"))
    order = [entry.loop.quote for entry in listed(loops)]
    assert order == ["we will cancel", "late promise", "asked once", "asked again", "future promise", "old single"]
    assert [entry.asks for entry in listed(loops)][2:4] == [2, 2]
    assert listed(loops)[1].overdue
    assert [entry.loop.quote for entry in listed(loops, "promise")] == ["late promise", "future promise"]


def test_another_mailbox_sees_nothing(loops):
    record(loops, found("x y z"))
    assert asyncio.run(loops.queue(["m2"], "")) == []
