"""Uploaded mail goes through the same pipeline as mail read from a server, with no button to press."""

import asyncio
import re

import pytest
from service_kit.crypto import AesGcmCipher
from service_kit.db import create_engine_and_sessions
from sqlalchemy import create_engine, text

from app.companion.provider import LocalProvider
from app.companion.repository import CompanionRepository
from app.filters.repository import FilterRepository
from app.ledger.repository import LedgerRepository
from app.ledger.service import LedgerService
from app.loops.repository import LoopRepository
from app.loops.service import LoopService
from app.mailboxes.models import Mailbox
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from app.observations.repository import ObservationRepository
from app.observations.service import ObservationService
from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService
from app.prompts.repository import PromptRepository
from app.wiring import PipelineSources, analyzed_threads, local_follow_up, local_pending
from tests.companion.test_api_auth import API, bearer
from tests.companion.test_intake import App, mail
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.fakes import resolver
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.fakes import FakeLLM, failing


class Worker:
    """The worker's pipeline over the test database."""

    def __init__(self, app: App, llm=None) -> None:
        self.app = app
        url = app.web.db_url.replace("+aiosqlite", "").replace("sqlite:", "sqlite+aiosqlite:")
        _, self.sessions = create_engine_and_sessions(url)
        boxes, ledger = MailboxRepository(self.sessions), LedgerRepository(self.sessions)
        service = MailboxService(boxes, AesGcmCipher({"k": b"k" * 32}, "k"), _Audit(), resolve=resolver("93.184.216.34"))
        sources = PipelineSources(boxes, service, FilterRepository(self.sessions), PromptRepository(self.sessions),
                                  LedgerService(ledger), ledger, LoopService(LoopRepository(self.sessions)),
                                  ObservationService(ObservationRepository(self.sessions)),
                                  analyzed_threads(self.sessions), uploads=CompanionRepository(self.sessions))
        self.llm, self.told = llm or FakeLLM(), []

        async def notify(owner, title, body, tone):
            self.told.append((title, tone))

        self.service = PipelineService(sources, ResultRepository(self.sessions), _never, self.llm,
                                       ["support", "other"], notify=notify,
                                       after_run=local_follow_up(self.sessions, app.queue.enqueue))

    def run(self):
        return asyncio.run(self.service.run_mailbox(self.app.mailbox))

    def read(self, query):
        with create_engine(self.app.web.db_url.replace("+aiosqlite", "")).connect() as connection:
            return list(connection.execute(text(query)).mappings())


class _Audit:
    async def record(self, *args, **kwargs):
        return None


def _never(kind, connection):
    raise AssertionError("a local mailbox has no server to connect to")


@pytest.fixture
def app(web, queue):
    return App(web, queue)


def upload(app, count, start=1):
    for first in range(start, start + count, 10):
        numbers = range(first, min(first + 10, start + count))
        assert app.send(*[mail(n, text=f"Please send quote {n}.") for n in numbers]).status_code == 200


def finish(app, **counts):
    body = {"sent": 0, "matched": 0, "failed": 0, "duration_ms": 5} | counts
    return app.web.post(f"{API}/mailboxes/{app.mailbox}/sync/finish", json=body, headers=bearer(app.tokens))


def test_every_upload_is_analyzed_oldest_first_fifty_a_run_without_anyone_asking(app):
    upload(app, 120)
    worker = Worker(app)
    app.queue.sent.clear()
    assert worker.run().done == 50
    assert [r["message_id"] for r in worker.read("SELECT message_id FROM pipeline_result ORDER BY uid")][:2] == \
        ["<1@client.com>", "<2@client.com>"]
    assert app.queue.sent == [("pipeline.run_mailbox", app.mailbox)]  # more is waiting
    assert (worker.run().done, worker.run().done) == (50, 20)
    app.queue.sent.clear()
    assert worker.run().done == 0 and app.queue.sent == []  # nothing waiting: the queue goes quiet


def test_a_run_that_fails_does_not_queue_itself_again(app):
    upload(app, 60)
    worker = Worker(app)

    async def broken(*args):
        raise RuntimeError("database gone")

    worker.service._results.existing_ids = broken
    app.queue.sent.clear()
    worker.run()
    assert app.queue.sent == []


def test_a_model_failure_is_recorded_and_the_run_moves_on(app):
    upload(app, 3)
    worker = Worker(app, FakeLLM(SentimentReply=failing()))
    assert worker.run().failed == 3
    app.queue.sent.clear()
    assert worker.run().fetched == 0


def test_the_client_history_is_recorded_from_both_folders(app):
    upload(app, 1)
    app.send(mail(2, folder="sent", sender="me@company.com", to=["ann@client.com"], subject="Re: Quote please",
                  text="I'll send it.", in_reply_to="<1@client.com>"))
    worker = Worker(app)
    worker.run()
    assert [(r["direction"], r["client"]) for r in worker.read("SELECT * FROM mail_message ORDER BY id")] == \
        [("in", "client.com"), ("out", "client.com")]


def test_an_email_without_a_date_is_analyzed_and_left_out_of_the_history(app):
    app.send(mail(date=None))
    worker = Worker(app)
    assert worker.run().done == 1 and worker.read("SELECT * FROM mail_message") == []


def test_a_successful_run_says_nothing_and_a_sync_says_it_once(app):
    upload(app, 3)
    worker = Worker(app)
    worker.run()
    assert worker.told == []
    assert finish(app, sent=3, matched=3).status_code == 204
    assert finish(app).status_code == 204  # an empty sync says nothing
    sign_in(app.web, "alice", STAFF_PASSWORD)
    page = get(app.web, "/notifications").text
    assert page.count("3 emails received, 3 matched your rules") == 1


def test_finishing_a_sync_queues_a_run_only_when_something_waits(app):
    upload(app, 2)
    worker = Worker(app)
    app.queue.sent.clear()
    finish(app, sent=2, matched=2)
    assert app.queue.sent == [("pipeline.run_mailbox", app.mailbox)]
    worker.run()
    app.queue.sent.clear()
    finish(app)
    assert app.queue.sent == []


def test_an_email_can_be_analyzed_again(app):
    upload(app, 1)
    worker = Worker(app)
    worker.run()
    asyncio.run(worker.service.analyze_one(app.mailbox, "", "<1@client.com>"))
    assert len(worker.read("SELECT * FROM pipeline_result")) == 2


def results_page_delete_all(app):
    sign_in(app.web, "alice", STAFF_PASSWORD)
    reply = post(app.web, "/results/clear", {})
    assert reply.status_code in (200, 204, 303), reply.text
    sign_out(app.web)


def test_clearing_results_removes_the_uploaded_mail(app):
    upload(app, 2)
    app.send(mail(3, sender="zed@elsewhere.com"))
    worker = Worker(app)
    worker.run()
    results_page_delete_all(app)
    assert app.rows() == []


def test_the_provider_reads_like_a_mail_server(app):
    upload(app, 3)
    app.send(mail(4, folder="sent", sender="me@company.com", to=["ann@client.com"], subject="Proposal",
                  attachments=["proposal.pdf"]))
    worker = Worker(app)

    async def read():
        provider = LocalProvider(CompanionRepository(worker.sessions), app.mailbox, asyncio.get_running_loop())
        first = await asyncio.to_thread(provider.fetch, None, 2)
        rest = await asyncio.to_thread(provider.fetch, first[-1].uid, 50)
        found = await asyncio.to_thread(provider.find, "<2@client.com>")
        validity, uids = await asyncio.to_thread(provider.list_uids, "sent", first[0].date.date())
        headers = await asyncio.to_thread(provider.fetch_uids, "sent", uids, False)
        return first, rest, found, validity, headers

    first, rest, found, validity, headers = asyncio.run(read())
    assert [m.message_id for m in first + rest] == ["<1@client.com>", "<2@client.com>", "<3@client.com>"]
    assert found.text == "Please send quote 2." and validity == "local"
    assert [(m.message_id, m.text, m.quote) for m in headers] == [("<4@client.com>", None, True)]


def test_deleting_the_account_removes_its_sessions_and_uploaded_mail(app):
    upload(app, 2)
    worker = Worker(app)
    sign_in(app.web, ADMIN_USERNAME, ADMIN_PASSWORD)
    page = app.web.get("/staff").text
    ident = re.search(r"/staff/([0-9a-f]{32})", page).group(1)
    reply = post(app.web, f"/staff/{ident}/delete", {})
    assert reply.status_code in (200, 204, 303), reply.text
    assert app.rows() == [] and worker.read("SELECT * FROM companion_device") == []


def test_the_provider_gives_matched_sent_mail_only(app):
    ours = {"folder": "sent", "sender": "me@company.com"}
    app.send(mail(1, **ours, to=["ann@client.com"]), mail(2, **ours, to=["zed@elsewhere.com"]),
             mail(3, **ours, to=["x@y.com"], cc=["ann@client.com"]), mail(4))
    worker = Worker(app)

    async def read():
        provider = LocalProvider(CompanionRepository(worker.sessions), app.mailbox, asyncio.get_running_loop())
        first = await asyncio.to_thread(provider.fetch_sent, None, 50)
        rest = await asyncio.to_thread(provider.fetch_sent, first[0].uid, 50)
        return first, rest

    first, rest = asyncio.run(read())
    assert [m.message_id for m in first] == ["<1@client.com>", "<3@client.com>"]
    assert [m.message_id for m in rest] == ["<3@client.com>"] and first[0].text


def test_matched_sent_mail_is_pending_until_read(app):
    app.send(mail(1, folder="sent", sender="me@company.com", to=["ann@client.com"]))
    worker = Worker(app)
    pending = local_pending(worker.sessions)

    async def check(bookmark):
        await MailboxRepository(worker.sessions).change(Mailbox, app.mailbox, last_sent_uid=bookmark, track_loops=False)
        return await pending(app.mailbox)

    assert asyncio.run(check(None)) is True
    assert asyncio.run(check(10)) is False


def test_an_uploaded_sent_email_is_analyzed_end_to_end(app):
    app.send(mail(1, folder="sent", sender="me@company.com", to=["ann@client.com"]))
    worker = Worker(app)
    worker.run()
    row, = worker.read("SELECT direction, status, summary FROM pipeline_result")
    assert (row["direction"], row["status"]) == ("out", "done") and row["summary"]
    assert worker.read("SELECT last_sent_uid FROM mailbox")[0]["last_sent_uid"] == 1
