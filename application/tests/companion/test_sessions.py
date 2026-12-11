"""A computer's sign-in: a short access token, a refresh token that changes on every use, and an end at once."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from service_kit.db import Base, create_engine_and_sessions
from service_kit.permissions import Actor
from sqlalchemy import create_engine, text

from app.companion.repository import CompanionRepository
from app.companion.sessions import CompanionSessions, NotSignedIn

SAM = Actor("sam", session_id="stamp-1", staff=True)
KEY = b"k" * 32


def run(coroutine):
    return asyncio.run(coroutine)


class Accounts:
    def __init__(self) -> None:
        self.stamp = "stamp-1"

    async def verify(self, username, password):
        return SAM if (username, password) == ("sam", "right") else None

    async def actor_for(self, stamp):
        return SAM if stamp == self.stamp else None


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.moment

    def pass_(self, **delta) -> None:
        self.moment += timedelta(**delta)


@pytest.fixture
def parts(tmp_path):
    url = f"sqlite:///{tmp_path}/sessions.db"
    Base.metadata.create_all(create_engine(url))
    engine, sessions = create_engine_and_sessions(url.replace("sqlite:", "sqlite+aiosqlite:"))
    accounts, clock = Accounts(), Clock()
    yield CompanionSessions(CompanionRepository(sessions), accounts, KEY, clock=clock), accounts, clock, url
    run(engine.dispose())


def login(service):
    return run(service.login("sam", "right", "Laptop", "linux", "1.0.0"))


def refused(call):
    with pytest.raises(NotSignedIn):
        run(call)


def test_signing_in_gives_tokens_and_a_wrong_password_gives_none(parts):
    service, *_ = parts
    tokens = login(service)
    actor, device = run(service.actor(tokens.access_token))
    assert (actor.name, device.name, device.platform, tokens.expires_in) == ("sam", "Laptop", "linux", 900)
    refused(service.login("sam", "wrong", "Laptop", "linux", "1.0.0"))


def test_only_a_hash_of_the_refresh_token_is_stored(parts):
    service, _, _, url = parts
    tokens = login(service)
    secret = tokens.refresh_token.split(".", 1)[1]
    with create_engine(url).connect() as connection:
        row = connection.execute(text("SELECT * FROM companion_device")).mappings().one()
    assert secret not in str(dict(row))
    assert row["refresh_hash"] == hashlib.sha256(tokens.refresh_token.encode()).hexdigest()


def test_an_access_token_ends_after_900_seconds(parts):
    service, _, clock, _ = parts
    tokens = login(service)
    clock.pass_(seconds=899)
    run(service.actor(tokens.access_token))
    clock.pass_(seconds=2)
    refused(service.actor(tokens.access_token))


def test_refreshing_replaces_the_refresh_token_and_an_old_one_ends_the_session(parts):
    service, *_ = parts
    first = login(service)
    second = run(service.refresh(first.refresh_token))
    assert second.refresh_token != first.refresh_token
    run(service.actor(second.access_token))
    refused(service.refresh(first.refresh_token))
    refused(service.refresh(second.refresh_token))
    refused(service.actor(second.access_token))


def test_a_refresh_token_lasts_30_days_from_when_it_was_given(parts):
    service, _, clock, _ = parts
    tokens = login(service)
    clock.pass_(days=29)
    tokens = run(service.refresh(tokens.refresh_token))
    clock.pass_(days=29)
    tokens = run(service.refresh(tokens.refresh_token))
    clock.pass_(days=31)
    refused(service.refresh(tokens.refresh_token))


def test_a_changed_account_ends_the_session_at_once(parts):
    service, accounts, *_ = parts
    tokens = login(service)
    accounts.stamp = "stamp-2"  # disabled, or the role changed
    refused(service.actor(tokens.access_token))
    refused(service.refresh(tokens.refresh_token))


def test_revoking_ends_the_session_and_only_its_owner_may(parts):
    service, *_ = parts
    tokens = login(service)
    _, device = run(service.actor(tokens.access_token))
    run(service.revoke("someone-else", device.uuid))
    run(service.actor(tokens.access_token))
    run(service.revoke("sam", device.uuid))
    refused(service.actor(tokens.access_token))


@pytest.mark.parametrize("token", ["", "nonsense", "a.b.c", "unknown.secret"])
def test_a_made_up_token_is_refused(parts, token):
    service, *_ = parts
    refused(service.actor(token))
    refused(service.refresh(token))


def test_a_token_signed_with_another_key_is_refused(parts):
    service, accounts, clock, url = parts
    tokens = login(service)
    other = CompanionSessions(service._repository, accounts, b"x" * 32, clock=clock)
    refused(other.actor(tokens.access_token))
