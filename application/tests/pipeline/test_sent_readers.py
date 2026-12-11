"""A result for our own mail neither marks a conversation as analyzed nor counts as received mail."""

import asyncio

from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ledger.models import MailMessage
from app.pipeline.models import PipelineResult
from app.wiring import analyzed_threads, left_out_reader
from tests.health.test_reader import message


def test_sent_results_are_not_analyzed_conversations_or_left_out_mail(tmp_path):
    url = f"sqlite:///{tmp_path}/s.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)

    def out(ident):
        return PipelineResult(mailbox_id="m1", message_id=ident, status="done", direction="out")

    async def run():
        async with sessions.begin() as session:
            session.add_all([message("m1", "<1>", direction="out"), out("<1>"), out("<not in the ledger>")])
        return await analyzed_threads(sessions)("m1", ["<1>"]), await left_out_reader(sessions)(["m1"])

    assert asyncio.run(run()) == (set(), 0)
