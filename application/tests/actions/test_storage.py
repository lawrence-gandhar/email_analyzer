"""What is stored: one open action per mailbox, client and rule, and what a person did with it."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.actions.repository import ActionRepository
from app.actions.rules import BY_KEY, Raised
from app.actions.service import ActionService
from app.insight import Evidence

NOW = datetime(2026, 6, 30, tzinfo=UTC)


@pytest.fixture
def clock():
    return [NOW]


@pytest.fixture
def service(tmp_path, clock):
    url = f"sqlite:///{tmp_path}/a.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    return ActionService(ActionRepository(sessions), clock=lambda: clock[0])


def raised(rule="engagement", days=5, reason="They need more.") -> Raised:
    at = NOW - timedelta(days=days)
    return Raised(BY_KEY[rule], reason, (Evidence("r1", f"<{days}@x>", "we need reports", at),), at)


def refresh(service, *items, box="m1", client="acme.com"):
    return asyncio.run(service.refresh(box, "alice", {client: list(items)} if items else {}))


def rows(service, box="m1"):
    return asyncio.run(service.listed([box]))


def finish(service, status, box="m1"):
    return asyncio.run(service.finish([box], rows(service, box)[0].uuid, status, "alice"))


def test_a_new_action_belongs_to_the_mailbox_owner_and_has_a_date(service):
    assert refresh(service, raised()) == 1
    [row] = rows(service)
    assert (row.client, row.rule, row.status, row.owner, row.due) == (
        "acme.com", "engagement", "open", "alice", "2026-07-14")
    assert row.quotes[0].quote == "we need reports" and row.quotes[0].date == NOW - timedelta(days=5)


def test_there_is_one_open_action_and_it_keeps_up_with_the_evidence(service):
    refresh(service, raised())
    assert refresh(service, raised(days=1, reason="They asked again.")) == 0
    [row] = rows(service)
    assert row.reason == "They asked again." and row.due == "2026-07-14"


def test_it_closes_itself_when_the_cause_goes_and_may_come_back(service):
    refresh(service, raised())
    refresh(service)
    assert [row.status for row in rows(service)] == ["cleared"]
    assert refresh(service, raised()) == 1


@pytest.mark.parametrize("status", ["done", "dismissed"])
def test_a_finished_action_returns_only_on_newer_evidence(service, status):
    refresh(service, raised())
    finish(service, status)
    assert refresh(service, raised()) == 0 and refresh(service, raised(days=9)) == 0
    assert refresh(service) == 0 and [row.status for row in rows(service)] == [status]
    assert refresh(service, raised(days=1)) == 1


def test_only_ones_own_open_action_can_be_finished_or_assigned(service):
    refresh(service, raised())
    row = rows(service)[0]
    for call in (service.finish(["m2"], row.uuid, "done", "bob"), service.assign(["m2"], row.uuid, "bob")):
        with pytest.raises(LookupError):
            asyncio.run(call)
    asyncio.run(service.assign(["m1"], row.uuid, "bob"))
    assert rows(service)[0].owner == "bob"
    finish(service, "done")
    with pytest.raises(LookupError):
        finish(service, "dismissed")


def test_each_mailbox_has_its_own(service):
    refresh(service, raised())
    refresh(service, raised(), box="m2")
    refresh(service, box="m2")
    assert rows(service)[0].status == "open" and rows(service, "m2")[0].status == "cleared"
