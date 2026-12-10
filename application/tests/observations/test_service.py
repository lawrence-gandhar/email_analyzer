"""What is kept of each email's observations, and what a second analysis does to it."""

import asyncio
from datetime import UTC, datetime

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.observations.repository import ObservationRepository
from app.observations.service import Noticed, ObservationService

NOW = datetime(2026, 6, 10, tzinfo=UTC)


@pytest.fixture
def observations(tmp_path):
    url = f"sqlite:///{tmp_path}/o.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    return ObservationService(ObservationRepository(sessions))


def noticed(quote, kind="competitor", value="Acme", topic="Hosting", **extra):
    return Noticed(kind=kind, topic=topic, value=value, note=extra.get("note", "price"), quote=quote,
                   confidence=extra.get("confidence", 0.8), unlisted=extra.get("unlisted", False),
                   client="client.com", observed_at=NOW)


def record(service, *items, message="<1@x>", result="r1", mailbox="m1"):
    asyncio.run(service.record(mailbox, message, result, list(items)))


def kept(service, message="<1@x>", mailbox="m1"):
    return asyncio.run(service.for_email(mailbox, message))


def test_an_observation_is_stored_with_where_it_belongs(observations):
    record(observations, noticed("Acme is cheaper", unlisted=True))
    [only] = kept(observations)
    assert (only.client, only.kind, only.value, only.topic, only.quote, only.confidence, only.unlisted) == (
        "client.com", "competitor", "Acme", "Hosting", "Acme is cheaper", 0.8, True)
    assert only.result_id == "r1" and only.verdict == "" and only.message_id == "<1@x>"
    assert kept(observations, mailbox="m2") == []


def test_a_rerun_points_the_same_observation_at_the_new_analysis_and_drops_what_is_gone(observations):
    record(observations, noticed("Acme is cheaper."), noticed("we like Bolt", value="Bolt"))
    record(observations, noticed("acme is  cheaper", value="ACME", confidence=0.4), result="r2")
    [only] = kept(observations)
    assert (only.result_id, only.value, only.confidence) == ("r2", "ACME", 0.4)
    record(observations, result="r3")  # a rerun that notices nothing
    assert kept(observations) == []


def test_not_real_stays_through_any_rerun_and_can_be_undone(observations):
    record(observations, noticed("Acme is cheaper"))
    [only] = kept(observations)
    asyncio.run(observations.not_real(["m1"], only.uuid, "alice"))
    record(observations, result="r2")
    [still] = kept(observations)
    assert (still.verdict, still.verdict_by) == ("not_real", "alice")
    record(observations, noticed("Acme is cheaper"), result="r3")
    [again] = kept(observations)
    assert (again.verdict, again.result_id) == ("not_real", "r3")
    asyncio.run(observations.undo(["m1"], again.uuid))
    assert kept(observations)[0].verdict == ""


def test_the_same_words_about_two_things_are_two_rows(observations):
    record(observations, noticed("they are cheaper"), noticed("they are cheaper", value="Bolt"),
           noticed("they are cheaper", kind="budget", value="40k", topic=""))
    assert len(kept(observations)) == 3


def test_only_the_owners_mailboxes_can_judge(observations):
    record(observations, noticed("Acme is cheaper"))
    [only] = kept(observations)
    with pytest.raises(LookupError):
        asyncio.run(observations.not_real(["m2"], only.uuid, "mallory"))
    with pytest.raises(LookupError):
        asyncio.run(observations.undo(["m1"], "nothing"))
