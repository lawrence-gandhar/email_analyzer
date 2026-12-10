"""What is stored: the model's suggestions beside the finding, a person's decisions, and nothing after deletion."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from ai_kit.errors import Rejected
from service_kit.db import Base
from sqlalchemy import create_engine, delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.clearing import Clearing
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.loops.repository import LoopRepository
from app.loops.service import Found, LoopService
from app.observations.models import Observation
from app.observations.repository import ObservationRepository
from app.observations.service import Noticed, ObservationService
from app.opportunities.models import OpportunityDecision
from app.opportunities.repository import OpportunityRepository
from app.opportunities.service import OpportunityService
from app.wiring import opportunity_reader

NOW = datetime.now(UTC)


@pytest.fixture
def sessions(tmp_path):
    url = f"sqlite:///{tmp_path}/o.db"
    Base.metadata.create_all(create_engine(url))
    return async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)


async def seed(sessions):
    when = NOW - timedelta(days=3)
    await LoopService(LoopRepository(sessions)).record("m1", [Found(
        "opportunity", "", "acme.com", "<1>", "<1>", "r1", "Quote for Azure", "please quote", "", when,
        sale_type="new_project", interest="high", expected="2027-01-01")])
    await ObservationService(ObservationRepository(sessions)).record("m1", "<1>", "r1", [
        Noticed("service_interest", "", "Cloud migration", "", "move to Azure", None, False, "acme.com", when),
        Noticed("timeline", "", "next year", "", "next year", None, False, "acme.com", when, expected="2027-01-01"),
        Noticed("competitor", "Cloud migration", "Rival Ltd", "cheaper", "Rival quoted less", None, False,
                "acme.com", when)])
    async with sessions.begin() as session:
        session.add(MailMessage(mailbox_id="m1", message_id="<1>", thread_key="<1>", direction="in",
                                client="acme.com", sent_at=when))


async def read(sessions, mailboxes=("m1",), days=14):
    return await opportunity_reader(sessions, lambda: _days(days))(list(mailboxes))


async def _days(days):
    return days


def test_a_request_and_what_was_noticed_make_one_opportunity(sessions):
    async def run():
        await seed(sessions)
        return await read(sessions), await read(sessions, ("m2",))

    report, other = asyncio.run(run())
    [only] = report.opportunities
    assert (only.service, only.sale_type, only.interest, only.expected, only.timeline) == (
        "Cloud migration", "new_project", "high", "2027-01-01", "next year")
    assert [c.name for c in report.competitors] == ["Rival Ltd"]
    assert other.opportunities == [] and other.competitors == []


def test_a_decision_is_stored_once_and_closing_keeps_it(sessions):
    async def run():
        await seed(sessions)
        service = OpportunityService(OpportunityRepository(sessions))
        key = ("m1", "acme.com", "Cloud migration")
        await service.decide(*key, owner="bob")
        await service.decide(*key, expected="2027-03-01")
        [open_one] = (await read(sessions)).opportunities
        await service.close(*key, "won", "good fit", "alice")
        [closed] = (await read(sessions)).opportunities
        await service.reopen(["m1"], closed.uuid)
        [again] = (await read(sessions)).opportunities
        with pytest.raises(LookupError):
            await service.reopen(["m2"], closed.uuid)
        return open_one, closed, again

    open_one, closed, again = asyncio.run(run())
    assert (open_one.owner, open_one.expected) == ("bob", "2027-03-01")
    assert (closed.stage, closed.reason, closed.owner) == ("won", "good fit", "bob")
    assert again.stage == "identified" and again.owner == "bob"


def test_what_a_person_called_wrong_makes_nothing(sessions):
    async def run():
        await seed(sessions)
        async with sessions.begin() as session:
            from sqlalchemy import update

            await session.execute(update(OpenLoop).values(status="dismissed", verdict="not_real"))
            await session.execute(update(Observation).values(verdict="not_real"))
        return await read(sessions)

    report = asyncio.run(run())
    assert report.opportunities == [] and report.competitors == []


def test_deleting_the_emails_takes_the_decision_with_the_last_evidence(sessions):
    async def run():
        await seed(sessions)
        service = OpportunityService(OpportunityRepository(sessions))
        await service.decide("m1", "acme.com", "Cloud migration", owner="bob")
        await service.decide("m1", "other.com", "Training", owner="bob")  # no evidence at all
        async with sessions.begin() as session:
            await Clearing._decisions(session, "m1", False)
            kept = [row.client for row in await session.scalars(select(OpportunityDecision))]
            await session.execute(delete(Observation))
            await session.execute(delete(OpenLoop))
            await Clearing._decisions(session, "m1", False)
            left = list(await session.scalars(select(OpportunityDecision)))
        return kept, left

    kept, left = asyncio.run(run())
    assert kept == ["acme.com"] and left == []


def test_undo_takes_back_only_the_latest_and_keeps_what_was_chosen_since(sessions):
    async def run():
        service = OpportunityService(OpportunityRepository(sessions))
        key = ("m1", "acme.com", "Training")
        await service.close(*key, "lost", "price", "alice")
        await service.close(*key, "won", "second try", "alice")
        repository = OpportunityRepository(sessions)
        first, second = await repository.for_client("m1", "acme.com")
        with pytest.raises(Rejected):
            await service.reopen(["m1"], first.uuid)
        await service.decide(*key, owner="bob")
        await service.reopen(["m1"], second.uuid)
        return await repository.for_client("m1", "acme.com")

    rows = asyncio.run(run())
    assert [(r.stage, r.owner) for r in rows] == [("lost", ""), ("", "bob")]
