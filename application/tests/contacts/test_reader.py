"""Ledger lines as contacts read them: only from the mailboxes asked about, with whose they are and their score."""

import asyncio
from datetime import UTC, datetime, timedelta

from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ledger.models import MailMessage
from app.mailboxes.models import Mailbox
from app.pipeline.models import PipelineResult
from app.wiring import contact_reader

NOW = datetime.now(UTC)


def box(uuid, owner):
    return Mailbox(uuid=uuid, owner_username=owner, name=uuid, provider_kind="imap", host="h", port=993,
                   security="ssl", username=owner, secret_token="x", secret_key_id="k")


def message(box_id, ident, client="acme.com", **values):
    return MailMessage(mailbox_id=box_id, message_id=ident, thread_key=ident, direction="in", client=client,
                       sent_at=NOW - timedelta(days=1), **values)


def test_a_line_knows_whose_it_is_who_wrote_and_how_it_felt(tmp_path):
    url = f"sqlite:///{tmp_path}/c.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)

    async def run():
        async with sessions.begin() as session:
            session.add_all([box("m1", "alice"), box("m2", "carl"),
                             message("m1", "<1>", contact="bob@acme.com", recipients="carol@acme.com"),
                             message("m1", "<2>"), message("m2", "<3>", "bolt.com", contact="x@bolt.com"),
                             PipelineResult(mailbox_id="m1", message_id="<1>", status="done", direction="in",
                                            sentiment_score=0.4)])
        return await contact_reader(sessions)(["m1"]), await contact_reader(sessions)(["m1", "m2"], "bolt.com")

    mine, bolt = asyncio.run(run())
    assert [(l.owner, l.contact, l.recipients, l.read, l.score) for l in mine] == [
        ("alice", "bob@acme.com", ("carol@acme.com",), True, 0.4), ("alice", "", (), False, None)]
    assert [(l.owner, l.client) for l in bolt] == [("carl", "bolt.com")]


def test_our_own_sent_mail_gives_a_contact_no_score(tmp_path):
    url = f"sqlite:///{tmp_path}/o.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)

    async def run():
        async with sessions.begin() as session:
            session.add_all([box("m1", "alice"), message("m1", "<1>"), PipelineResult(
                mailbox_id="m1", message_id="<1>", status="done", direction="out", sentiment_score=-1.0)])
        return await contact_reader(sessions)(["m1"])

    assert [line.score for line in asyncio.run(run())] == [None]
