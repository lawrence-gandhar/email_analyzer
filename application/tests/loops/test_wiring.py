"""What reaches the model from the Sent folder, and what reaches the queue from an analysis."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ledger.models import MailMessage
from app.ledger.repository import LedgerRepository
from app.ledger.service import Sent, Synced
from app.loops.repository import LoopRepository
from app.loops.service import LoopService
from app.observations.repository import ObservationRepository
from app.observations.service import ObservationService
from app.pipeline.models import PipelineResult
from app.wiring import PipelineSources, analyzed_threads

NOW = datetime(2026, 6, 10, tzinfo=UTC)
ROW = SimpleNamespace(uuid="m1", username="me@agency.com", track_loops=True)


class Mailboxes:
    async def change(self, model, ident, **values):
        self.saved = values


class Ledger:
    def __init__(self, new_sent):
        self.new_sent = new_sent

    async def sync(self, mailbox, provider, ours, book=None):
        return Synced(state="{}", new_sent=self.new_sent)


@pytest.fixture
def world(tmp_path):
    url = f"sqlite:///{tmp_path}/w.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    mail, loops = LedgerRepository(sessions), LoopService(LoopRepository(sessions), clock=lambda: NOW)

    observations = ObservationService(ObservationRepository(sessions))

    def sources(new_sent=()):
        return PipelineSources(Mailboxes(), None, None, None, Ledger(list(new_sent)), mail, loops,
                               observations, analyzed_threads(sessions))

    return SimpleNamespace(sessions=sessions, mail=mail, loops=loops, sources=sources, observations=observations)


def message(ident, direction="in", client="acme.com", thread=None):
    return MailMessage(mailbox_id="m1", message_id=ident, thread_key=thread or ident, direction=direction,
                       client=client, sent_at=NOW)


async def analyzed(sessions, ident, direction="in"):
    async with sessions() as session:
        session.add(PipelineResult(mailbox_id="m1", message_id=ident, status="done", direction=direction))
        await session.commit()


def record(*kinds, ident="<1@x>", direction="in"):
    return {"id": "r1", "message_id": ident, "direction": direction, "sender": "Bob <bob@acme.com>", "date": NOW,
            "signals": {"items": [{"kind": kind, "note": "n", "quote": f"words about {kind}", "due": ""}
                                  for kind in kinds]}}


def queued(world):
    return [(e.loop.loop_kind, e.loop.subtype, e.loop.client) for e in asyncio.run(world.loops.queue(["m1"]))]


def test_only_replies_in_analyzed_conversations_reach_the_model(world):
    async def go():
        await world.mail.add([message("<in>"), message("<private>")])
        await analyzed(world.sessions, "<in>")
        sent = [Sent(None, "<in>", "acme.com"), Sent(None, "<private>", "acme.com")]
        return await world.sources(sent).track(ROW, None)

    assert [item.thread_key for item in asyncio.run(go())] == ["<in>"]


def test_a_mailbox_that_does_not_track_is_left_alone(world):
    off = SimpleNamespace(uuid="m1", username="me@agency.com", track_loops=False)
    assert asyncio.run(world.sources([Sent(None, "<in>", "acme.com")]).track(off, None)) == []
    asyncio.run(world.sources().found(off, [record("question")]))
    assert queued(world) == []


def test_findings_are_queued_under_their_kind_and_client(world):
    asyncio.run(world.mail.add([message("<1@x>")]))
    asyncio.run(world.sources().found(ROW, [record("cancellation_threat", "question")]))
    assert queued(world) == [("escalation", "cancellation_threat", "acme.com"), ("question", "", "acme.com")]


def test_mail_the_ledger_missed_still_counts_unless_nobody_is_waiting(world):
    missed = record("question", ident="<2@x>")
    robot = record("question", ident="<3@x>") | {"sender": "no-reply@acme.com"}
    colleague = record("question", ident="<4@x>") | {"sender": "pat@agency.com"}
    asyncio.run(world.sources().found(ROW, [missed, robot, colleague]))
    assert queued(world) == [("question", "", "acme.com")]


def test_a_sender_who_is_never_answered_gets_no_reply_based_loops(world):
    asyncio.run(world.mail.add([message(f"<{n}@x>") for n in range(1, 22)]))
    asyncio.run(world.sources().found(ROW, [record("question", "opportunity", "cancellation_threat")]))
    assert queued(world) == []


def test_a_reply_in_the_ledger_closes_the_question(world):
    reply = message("<out>", "out", thread="<1@x>")
    reply.sent_at = datetime(2026, 6, 11, tzinfo=UTC)
    asyncio.run(world.mail.add([message("<1@x>"), reply]))
    asyncio.run(world.sources().found(ROW, [record("question")]))
    assert queued(world) == []


def observed(*kinds, ident="<1@x>", direction="in"):
    seen = [{"kind": kind, "topic": "", "value": "", "note": "", "quote": f"words about {kind}", "confidence": None}
            for kind in kinds]
    return record(ident=ident, direction=direction) | {"signals": {"items": [], "observations": seen}}


def noticed(world, ident="<1@x>"):
    return [(row.kind, row.client) for row in asyncio.run(world.observations.for_email("m1", ident))]


def test_observations_are_stored_and_never_become_loops(world):
    asyncio.run(world.mail.add([message("<1@x>")]))
    asyncio.run(world.sources().found(ROW, [observed("appreciation", "budget")]))
    assert noticed(world) == [("appreciation", "acme.com"), ("budget", "acme.com")] and queued(world) == []
    asyncio.run(world.sources().found(ROW, [observed()]))  # analyzed again, and nothing noticed
    assert noticed(world) == []


def test_a_result_from_before_observations_leaves_the_rows_alone(world):
    asyncio.run(world.sources().found(ROW, [observed("budget")]))  # the ledger missed it: the sender places it
    asyncio.run(world.sources().found(ROW, [record()]))
    assert noticed(world) == [("budget", "acme.com")]


def test_nothing_is_noticed_for_replies_one_way_senders_or_mailboxes_that_do_not_track(world):
    off = SimpleNamespace(uuid="m1", username="me@agency.com", track_loops=False)
    asyncio.run(world.sources().found(off, [observed("budget")]))
    asyncio.run(world.sources().found(ROW, [observed("budget", direction="out")]))
    assert noticed(world) == []
    asyncio.run(world.mail.add([message(f"<{n}@x>") for n in range(1, 22)]))
    asyncio.run(world.sources().found(ROW, [observed("budget")]))
    assert noticed(world) == []
