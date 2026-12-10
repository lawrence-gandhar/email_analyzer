"""From what is stored for a mailbox to its actions, with one notification for the new ones."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.actions.repository import ActionRepository
from app.actions.service import ActionService
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from app.pipeline.models import PipelineResult
from app.wiring import action_refresher

NOW = datetime.now(UTC)


def ago(days):
    return NOW - timedelta(days=days)


def message(ident, days, direction="in", client="acme.com", **extra):
    return MailMessage(mailbox_id="m1", message_id=ident, thread_key=ident, direction=direction, client=client,
                       sent_at=ago(days), **extra)


class Settings:
    async def live(self):
        return SimpleNamespace(reply_hours=24, healthy_at=80, attention_at=60, leak_days=14)

    async def client_hours(self):
        return {}


def box(**values):
    return SimpleNamespace(**{"uuid": "m1", "name": "Support", "owner_username": "alice", "is_active": True,
                              "track_loops": True, **values})


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path}/r.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    sent = []

    async def notify(*args):
        sent.append(args)

    actions = ActionService(ActionRepository(sessions))
    refresh = action_refresher(sessions, Settings(), actions, notify)
    rows = [message("<out>", 20, "out"), message("<asked>", 18), message("<quote>", 16, "out", carries_quote=True),
            PipelineResult(mailbox_id="m1", message_id="<asked>", status="done", direction="in", subject="Reports",
                           summary="They want reports."),
            Observation(mailbox_id="m1", fingerprint="a", message_id="<asked>", result_id="r", client="acme.com",
                        kind="unmet_requirement", quote="we need reports", observed_at=ago(18)),
            OpenLoop(mailbox_id="m1", fingerprint="b", loop_kind="opportunity", client="acme.com",
                     thread_key="<asked>", message_id="<asked>", result_id="r", quote="please quote",
                     opened_at=ago(18))]

    async def seed():
        async with sessions.begin() as session:
            session.add_all(rows)

    asyncio.run(seed())
    return refresh, actions, sent


def test_actions_are_raised_once_and_their_owner_is_told_once(world):
    refresh, actions, sent = world
    assert asyncio.run(refresh([box()])) == 3
    found = asyncio.run(actions.listed(["m1"]))
    assert {row.rule for row in found} == {"status_update", "engagement", "proposal"}
    assert {row.owner for row in found} == {"alice"} and all(row.quotes[0].quote for row in found)
    assert sent == [("alice", "New next best actions", "3 new in Support.", "success")]
    assert asyncio.run(refresh([box()])) == 0 and len(sent) == 1


def test_a_mailbox_that_is_off_or_tracks_nothing_is_left_alone(world):
    refresh, actions, sent = world
    assert asyncio.run(refresh([box(is_active=False), box(track_loops=False)])) == 0
    assert asyncio.run(actions.listed(["m1"])) == [] and sent == []
