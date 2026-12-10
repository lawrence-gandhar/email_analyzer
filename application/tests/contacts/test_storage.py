"""One role and influence for each address at a client, whoever set it last."""

import asyncio

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.contacts.repository import ContactRepository
from app.contacts.service import ContactService


@pytest.fixture
def service(tmp_path):
    url = f"sqlite:///{tmp_path}/c.db"
    Base.metadata.create_all(create_engine(url))
    return ContactService(ContactRepository(async_sessionmaker(
        create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)))


def test_a_role_is_kept_once_per_address_and_changed_in_place(service):
    async def run():
        await service.set("acme.com", "bob@acme.com", "alice", role="decision_maker")
        await service.set("acme.com", "bob@acme.com", "carl", influence="high")
        await service.set("other.com", "x@other.com", "alice", role="technical")
        return await service.of(["acme.com"])

    found = asyncio.run(run())
    assert list(found) == [("acme.com", "bob@acme.com")]
    row = found["acme.com", "bob@acme.com"]
    assert (row.role, row.influence, row.set_by) == ("decision_maker", "high", "carl")


def test_nothing_is_asked_about_no_clients(service):
    assert asyncio.run(service.of([])) == {}
