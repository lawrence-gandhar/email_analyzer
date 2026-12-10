"""The queue: what is recorded once, and what comes first."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.loops.repository import LoopRepository
from app.loops.service import Found, LoopService, ownership_gap, ranked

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


def at(days_ago):
    return NOW - timedelta(days=days_ago)


def settle(loops, replies=None, quotes=None):
    asyncio.run(loops.settle("m1", asyncio.run(loops.waiting("m1")), replies or {}, quotes or {}))


def reasons(loops):
    return {loop.quote: (loop.status, loop.closed_reason, loop.verdict) for loop in asyncio.run(loops.closed(["m1"]))}


def test_a_later_reply_closes_what_was_asked_but_not_an_opportunity(loops):
    record(loops, found("a question", days=3), found("the price", "opportunity", days=3),
           found("a promise", "promise", days=1))
    settle(loops, replies={"<1@x>": at(2)})
    assert reasons(loops) == {"a question": ("done", "replied", "")}  # the promise is newer than the reply
    settle(loops, quotes={"acme.com": at(0)})
    assert reasons(loops)["the price"] == ("done", "quote_sent", "real")
    assert [entry.loop.quote for entry in listed(loops)] == ["a promise"]


def test_what_nobody_touched_for_90_days_is_archived(loops):
    record(loops, found("ancient", days=91), found("recent", message="<2>", thread="<2>", days=89))
    settle(loops)
    assert reasons(loops) == {"ancient": ("archived", "expired", "")}


def test_a_verdict_is_kept_and_a_rerun_does_not_bring_it_back(loops):
    record(loops, found("not a real one"))
    [entry] = listed(loops)
    asyncio.run(loops.not_real(["m1"], entry.loop.uuid, "alice"))
    record(loops, found("Not a real one!", result="r2"))
    assert listed(loops) == []
    [closed] = asyncio.run(loops.closed(["m1"]))
    assert (closed.verdict, closed.verdict_by, closed.status) == ("not_real", "alice", "dismissed")


def test_undo_reopens_and_old_replies_do_not_close_it_again(loops):
    record(loops, found("a question", days=100))
    [entry] = listed(loops)
    asyncio.run(loops.done(["m1"], entry.loop.uuid, "alice"))
    asyncio.run(loops.reopen(["m1"], entry.loop.uuid))
    settle(loops, replies={"<1@x>": at(50)})
    assert [e.loop.verdict for e in listed(loops)] == [""]


def test_another_mailbox_cannot_decide(loops):
    record(loops, found("a question"))
    [entry] = listed(loops)
    with pytest.raises(LookupError):
        asyncio.run(loops.done(["m2"], entry.loop.uuid, "bob"))


def test_an_owner_is_named_only_on_a_loop_of_a_mailbox_you_may_change(loops):
    record(loops, found("send the invoice"))
    [only] = listed(loops)
    with pytest.raises(LookupError):
        asyncio.run(loops.assign(["m2"], only.loop.uuid, "bob"))
    asyncio.run(loops.assign(["m1"], only.loop.uuid, "bob"))
    assert listed(loops)[0].loop.owner == "bob"
    asyncio.run(loops.assign(["m1"], only.loop.uuid, ""))
    assert listed(loops)[0].loop.owner == ""


def test_an_item_nobody_owns_is_a_gap_after_two_days(loops):
    record(loops, found("old ask", days=3), found("new ask", message="<2@x>", thread="<2@x>", days=2))
    gaps = {e.loop.quote: ownership_gap(e.loop, NOW) for e in listed(loops)}
    assert gaps == {"old ask": True, "new ask": False}
    [old] = [e for e in listed(loops) if e.loop.quote == "old ask"]
    asyncio.run(loops.assign(["m1"], old.loop.uuid, "bob"))
    assert not any(ownership_gap(e.loop, NOW) for e in listed(loops))


def test_confirming_what_a_reply_closed_keeps_when_it_was_closed(loops):
    record(loops, found("by Friday", kind="promise"))
    [only] = listed(loops)
    replied = NOW + timedelta(days=1)
    asyncio.run(loops.settle("m1", [only.loop], {"<1@x>": replied}, {}))
    later = LoopService(loops._repository, clock=lambda: NOW + timedelta(days=30))
    [closed] = asyncio.run(loops.closed(["m1"]))
    asyncio.run(later.done(["m1"], closed.uuid, "alice"))
    [confirmed] = asyncio.run(later.closed(["m1"]))
    assert confirmed.closed_reason == "manual" and confirmed.closed_at == closed.closed_at
