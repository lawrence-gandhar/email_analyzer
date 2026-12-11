"""What is read about a client: only from the mailboxes asked about, and each email once."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from app.pipeline.models import PipelineResult
from app.wiring import client_reader

NOW = datetime.now(UTC)


def message(box, ident, client="acme.com", direction="in", days=1):
    return MailMessage(mailbox_id=box, message_id=ident, thread_key=ident, direction=direction, client=client,
                       sent_at=NOW - timedelta(days=days))


def result(box, ident, score=0.5, **extra):
    return PipelineResult(mailbox_id=box, message_id=ident, status="done", direction="in", subject=f"about {ident}",
                          sentiment_label="positive", sentiment_score=score, **extra)


def loop(box, ident, verdict=""):
    return OpenLoop(mailbox_id=box, fingerprint=box + ident, loop_kind="question", client="acme.com", thread_key=ident,
                    message_id=ident, result_id="r", quote="where is it?", opened_at=NOW, verdict=verdict)


def seen(box, ident, kind="appreciation", verdict=""):
    return Observation(mailbox_id=box, fingerprint=box + ident + kind, message_id=ident, result_id="r",
                       client="acme.com", kind=kind, quote="great work", observed_at=NOW, verdict=verdict)


@pytest.fixture
def read(tmp_path):
    url = f"sqlite:///{tmp_path}/c.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)

    def go(rows, mailboxes, client=None):
        async def run():
            async with sessions.begin() as session:
                session.add_all(rows)
            return await client_reader(sessions)(mailboxes, client)

        return asyncio.run(run())

    return go


def test_an_email_in_two_mailboxes_counts_once_and_other_mailboxes_are_not_read(read):
    rows = [message("m1", "<1>"), message("m2", "<1>"), message("m3", "<9>", "secret.com"),
            result("m1", "<1>"), result("m2", "<1>"), result("m3", "<9>"),
            loop("m1", "<1>"), loop("m2", "<1>"), loop("m3", "<9>"),
            seen("m1", "<1>"), seen("m2", "<1>"), seen("m3", "<9>")]
    found = read(rows, ["m1", "m2"])
    assert list(found) == ["acme.com"]
    acme = found["acme.com"]
    assert [len(acme.messages), len(acme.emails), len(acme.loops), len(acme.observations)] == [1, 1, 1, 1]
    assert acme.emails[0].subject == "about <1>" and acme.emails[0].score == 0.5 and acme.emails[0].date.tzinfo


def test_what_a_person_called_not_real_is_left_out_whichever_copy_they_judged(read):
    rows = [message("m1", "<1>"), message("m2", "<1>"), loop("m1", "<1>"), loop("m2", "<1>", "not_real"),
            seen("m1", "<1>", "budget", "not_real"), seen("m2", "<1>", "budget"), seen("m1", "<1>")]
    acme = read(rows, ["m1", "m2"])["acme.com"]
    assert acme.loops == [] and [o.kind for o in acme.observations] == ["appreciation"]


def test_one_client_can_be_asked_for_and_replaced_or_failed_analyses_are_not_counted(read):
    rows = [message("m1", "<1>"), message("m1", "<2>", "bolt.com"), result("m1", "<1>", 0.2),
            result("m1", "<1>", -0.9, superseded=True), message("m1", "<3>"),
            PipelineResult(mailbox_id="m1", message_id="<3>", status="failed", direction="in")]
    found = read(rows, ["m1"], "acme.com")
    assert list(found) == ["acme.com"] and [e.score for e in found["acme.com"].emails] == [0.2]
    assert read([], []) == {}


def test_each_promise_and_ask_says_how_it_stands(read):
    promise = OpenLoop(mailbox_id="m1", fingerprint="p", loop_kind="promise", client="acme.com", thread_key="<1>",
                       message_id="<2>", result_id="r", quote="by Friday", opened_at=NOW - timedelta(days=3),
                       status="done", closed_reason="replied")
    ask = OpenLoop(mailbox_id="m1", fingerprint="a", loop_kind="escalation", client="acme.com", thread_key="<1>",
                   message_id="<1>", result_id="r", quote="not good", opened_at=NOW - timedelta(days=3),
                   status="open")
    found = read([message("m1", "<1>"), promise, ask], ["m1"])
    states = {loop.kind: (loop.state, loop.message_id) for loop in found["acme.com"].loops}
    assert states == {"promise": ("unconfirmed", "<2>"), "escalation": ("waiting", "<1>")}


def test_our_own_sent_mail_is_never_counted_as_the_clients_feeling(read):
    ours = PipelineResult(mailbox_id="m1", message_id="<2>", status="done", direction="out", subject="our reply",
                          sentiment_label="negative", sentiment_score=-1.0)
    acme = read([message("m1", "<1>"), message("m1", "<2>", direction="out"), result("m1", "<1>", 0.5), ours],
                ["m1"])["acme.com"]
    assert [e.score for e in acme.emails] == [0.5] and len(acme.messages) == 2
