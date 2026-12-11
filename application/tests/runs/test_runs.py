"""A run's activity: reported to Redis while it goes, kept in the database once it ends."""

import asyncio
import json
from datetime import UTC, datetime

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService
from app.runs.models import PipelineRun
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.runs.tracker import RunTracker
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.fakes_redis import FakeRedis
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff
from tests.pipeline.fakes import FakeLLM, failing
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail

CATEGORIES = ["support", "sales", "billing", "spam", "other"]


@pytest.fixture
def sessions(tmp_path):
    url = f"sqlite:///{tmp_path}/r.db"
    Base.metadata.create_all(create_engine(url))
    return async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)


def run(coro):
    return asyncio.run(coro)


def tracked(sessions, sources, provider, llm=None):
    redis = FakeRedis()
    tracker = RunTracker(RunStore(redis), RunRepository(sessions))
    service = PipelineService(sources, ResultRepository(sessions), provider, llm or FakeLLM(), CATEGORIES,
                              tracker=tracker)
    return service, redis


def stored_runs(sessions) -> list[PipelineRun]:
    async def go():
        async with sessions() as session:
            return list(await session.scalars(select(PipelineRun)))
    return run(go())


def test_a_run_moves_from_redis_to_the_database_and_leaves_nothing_behind(sessions):
    sources = FakeSources()
    service, redis = tracked(sessions, sources, FetchingProvider([mail(1), mail(2, "Newsletter")]))
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    assert stored.status == "done" and stored.owner_username == "alice" and stored.mailbox_name == "Support"
    assert not redis.hashes and not redis.streams  # deleted from Redis once it is in the database
    log = json.loads(stored.log)
    assert [event["seq"] for event in log] == list(range(1, len(log) + 1))
    assert [event["node"] for event in log if event["state"] == "running"][:3] == ["run", "connect", "fetch"]
    assert {box: entry["state"] for box, entry in json.loads(stored.graph).items()} == {
        "connect": "done", "fetch": "done", "filter": "done", "dedupe": "done", "read": "done",
        "sentiment": "done", "classify": "done", "summary": "done", "signals": "done", "store": "done"}
    assert sources.mailbox.last_run_id == stored.uuid
    assert "1 of 1 done" in json.dumps(log)  # the per-email boxes count their emails


def test_the_results_remember_the_run_that_made_them(sessions):
    service, _ = tracked(sessions, FakeSources(), FetchingProvider([mail(1)]))
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)

    async def rows():
        async with sessions() as session:
            return list(await session.scalars(select(PipelineResult)))
    assert [row.run_id for row in run(rows())] == [stored.uuid]


def test_a_failing_email_shows_on_its_boxes_and_the_log_names_the_code(sessions):
    llm = FakeLLM(SentimentReply=failing("model_error"))
    service, _ = tracked(sessions, FakeSources(), FetchingProvider([mail(1)]), llm)
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    graph = json.loads(stored.graph)
    assert graph["sentiment"]["state"] == "failed" and "1 failed" in graph["sentiment"]["caption"]
    assert graph["read"]["state"] == "done"
    assert any("model_error" in event["text"] for event in json.loads(stored.log))


def test_a_broken_connection_fails_the_fetch_and_skips_the_rest(sessions):
    provider = FetchingProvider([mail(1)])
    provider.error = "Could not reach the mail server."
    service, _ = tracked(sessions, FakeSources(), provider)
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    graph = json.loads(stored.graph)
    assert stored.status == "failed" and graph["fetch"]["state"] == "failed"
    assert graph["read"]["state"] == graph["store"]["state"] == "skipped"
    assert stored.summary == "Could not reach the mail server."


def test_a_run_that_cannot_start_still_ends(sessions):
    sources = FakeSources()
    sources.mailbox.is_active = False
    service, redis = tracked(sessions, sources, FetchingProvider([]))
    run_id = run(RunStore(redis).create(owner="alice", mailbox_id="m1", mailbox_name="Support", kind="mailbox"))
    run(service.run_mailbox("m1", run_id))
    [stored] = stored_runs(sessions)
    assert stored.uuid == run_id and stored.status == "failed" and not redis.hashes


def test_nothing_is_recorded_without_a_tracker(sessions):
    sources = FakeSources()
    service = PipelineService(sources, ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(), CATEGORIES)
    run(service.run_mailbox("m1"))
    assert not hasattr(sources.mailbox, "last_run_id")


def test_one_email_is_analyzed_again_and_the_earlier_result_is_kept(sessions):
    sources = FakeSources()
    service, redis = tracked(sessions, sources, FetchingProvider([mail(1)]))
    run(service.run_mailbox("m1"))
    run_id = run(RunStore(redis).create(owner="alice", mailbox_id="m1", mailbox_name="Support", kind="email",
                                        target="<1@x>"))
    run(service.run_tracked(run_id))
    again = [r for r in stored_runs(sessions) if r.uuid == run_id][0]
    assert again.kind == "email" and again.status == "done"

    async def rows():
        async with sessions() as session:
            return list(await session.scalars(select(PipelineResult)))
    first, row = sorted(run(rows()), key=lambda r: r.id)
    assert first.superseded and not row.superseded
    assert row.run_id == run_id and sources.mailbox.last_uid == 1  # the bookmark is not moved by a re-analysis


def test_an_email_gone_from_the_server_fails_the_run_in_words(sessions):
    service, redis = tracked(sessions, FakeSources(), FetchingProvider([]))

    async def analyzed_before():
        async with sessions.begin() as session:
            session.add(PipelineResult(mailbox_id="m1", message_id="<gone@x>", status="done"))
    run(analyzed_before())
    run_id = run(RunStore(redis).create(owner="alice", mailbox_id="m1", mailbox_name="Support", kind="email",
                                        target="<gone@x>"))
    run(service.run_tracked(run_id))
    [stored] = stored_runs(sessions)
    assert stored.status == "failed" and stored.summary == "The email is no longer on the mail server."


def test_a_tracker_that_breaks_does_not_break_the_run(sessions):
    class Broken:
        async def meta(self, run_id): return None
        async def begin(self, *a, **k): raise RuntimeError("redis down")
        async def event(self, *a, **k): raise RuntimeError("redis down")
        async def queued(self, *a, **k): raise RuntimeError("redis down")
        async def finish(self, *a, **k): raise RuntimeError("redis down")

    sources = FakeSources()
    service = PipelineService(sources, ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(), CATEGORIES,
                              tracker=Broken())
    assert run(service.run_mailbox("m1")).done == 1


# ---- the pages

def alice_with_mailbox(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    return mailbox_id(web)


def seed_stored(web, owner="alice", run_id="r" * 32, log=None):
    log = log if log is not None else [
        {"seq": 1, "ts": "2026-01-01T00:00:00+00:00", "node": "run", "item": "", "state": "running",
         "text": "Run started.", "node_state": "", "caption": ""},
        {"seq": 2, "ts": "2026-01-01T00:00:01+00:00", "node": "fetch", "item": "", "state": "done",
         "text": "Fetched 3 emails.", "node_state": "done", "caption": "Fetched 3 emails."}]
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        session.add(PipelineRun(uuid=run_id, owner_username=owner, mailbox_id="m", mailbox_name="Support inbox",
                                kind="mailbox", status="done", summary="All good.", started_at=datetime.now(UTC),
                                finished_at=datetime.now(UTC), graph="{}", log=json.dumps(log)))
        session.commit()
    return run_id


def events_of(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ") and '"seq"' in line]


def test_analyze_now_opens_a_run_for_each_active_mailbox_and_queues_it(web, queue, redis):
    alice_with_mailbox(web)
    reply = post(web, "/results/analyze", {})
    assert reply.status_code == 200 and "Support inbox" in reply.text and "/stream" in reply.text
    [(kind, run_id)] = queue.sent
    assert kind == "pipeline.track" and asyncio.run(RunStore(redis).meta(run_id))["owner"] == "alice"
    page = web.get("/mailboxes").text
    assert f"/runs/{run_id}" in page  # the mailbox row can View it


def test_analyze_now_with_no_active_mailbox_says_so(web, queue):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert "no active mailbox" in post(web, "/results/analyze", {}).text and not queue.sent


def test_a_finished_run_is_read_from_the_database(web):
    alice_with_mailbox(web)
    run_id = seed_stored(web)
    assert "Support inbox" in get(web, f"/runs/{run_id}").text
    body = get(web, f"/runs/{run_id}/stream").text
    assert [e["seq"] for e in events_of(body)] == [1, 2] and "event: done" in body
    resumed = web.get(f"/runs/{run_id}/stream", headers={"Last-Event-ID": "1"})
    assert [e["seq"] for e in events_of(resumed.text)] == [2]  # picks up where the client left off


def test_a_running_run_is_read_from_redis_and_ends_with_its_last_event(web, redis):
    alice_with_mailbox(web)
    store = RunStore(redis)
    run_id = asyncio.run(store.create(owner="alice", mailbox_id="m", mailbox_name="Support inbox", kind="mailbox"))
    for seq, (node, state) in enumerate([("run", "running"), ("fetch", "done"), ("run", "done")], start=1):
        asyncio.run(store.add(run_id, {"seq": seq, "ts": "2026-01-01T00:00:00+00:00", "node": node, "item": "",
                                       "state": state, "text": "x", "node_state": "", "caption": ""}))
    body = get(web, f"/runs/{run_id}/stream").text
    assert [e["seq"] for e in events_of(body)] == [1, 2, 3] and "event: done" in body


def test_someone_elses_run_is_a_404_live_or_stored(web, redis):
    alice_with_mailbox(web)
    stored = seed_stored(web, owner="bob")
    live = asyncio.run(RunStore(redis).create(owner="bob", mailbox_id="m", mailbox_name="x", kind="mailbox"))
    for run_id in (stored, live):
        assert get(web, f"/runs/{run_id}").status_code == 404
        assert get(web, f"/runs/{run_id}/stream").status_code == 404
    assert get(web, f"/runs/{'z' * 32}").status_code == 404


def test_results_rows_offer_view_and_analyze_again(web):
    from tests.pipeline.test_results_web import add_result

    ident = alice_with_mailbox(web)
    add_result(web, ident)
    page = web.get("/results").text
    assert "Analyze Now" in page and "/reanalyze" in page and "la-eye" not in page  # no run recorded yet


def test_analyze_again_opens_a_single_email_run(web, queue, redis):
    from tests.pipeline.test_results_web import add_result

    ident = alice_with_mailbox(web)
    result = add_result(web, ident, "<9@x>")
    reply = post(web, f"/results/{result}/reanalyze", {})
    assert reply.status_code == 200 and "Re-analysis of one email" in reply.text
    [(_, run_id)] = queue.sent
    meta = asyncio.run(RunStore(redis).meta(run_id))
    assert meta["kind"] == "email" and meta["target"] == "<9@x>"
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert post(web, f"/results/{result}/reanalyze", {}).status_code == 404


def test_a_long_email_shows_its_paragraphs_in_the_log_and_the_boxes(sessions):
    from dataclasses import replace

    long = replace(mail(1), text="\n\n".join(f"Paragraph {n}. " + "word " * 200 for n in range(9)))
    service, _ = tracked(sessions, FakeSources(), FetchingProvider([long]))
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    log = json.loads(stored.log)
    read = next(e for e in log if e["node"] == "read" and e["state"] == "done")
    assert "9 paragraphs" in read["text"] and "parts" in read["text"]
    lines = [e["text"] for e in log if e["node"] == "sentiment" and e["state"] == "progress"]
    assert lines[0] == "0 of 9 paragraphs processed." and lines[-1] == "9 of 9 paragraphs processed."
    final = next(e for e in log if e["node"] == "sentiment" and e["state"] == "done")
    assert final["caption"] == "1 of 1 done · 9 of 9 paragraphs"


def test_received_and_sent_mail_are_counted_together(sessions):
    inbox, sent = [mail(1), mail(2), mail(3)], [mail(9, "Refund sent", "support@example.com")]
    service, _ = tracked(sessions, FakeSources(), FetchingProvider(inbox, sent))
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    graph = json.loads(stored.graph)
    assert graph["classify"]["caption"].startswith("4 of 4 done")
    assert graph["read"]["caption"].startswith("4 of 4 done")


def test_a_box_an_email_never_reached_does_not_stay_running(sessions):
    redis = FakeRedis()
    tracker = RunTracker(RunStore(redis), RunRepository(sessions))

    async def go():
        await tracker.begin("r1", owner="alice", mailbox_id="m1", mailbox_name="Support", kind="mailbox")
        await tracker.event("r1", "sentiment", "running", total=2)
        await tracker.event("r1", "sentiment", "done", total=2)  # the other email failed at Read
        await tracker.finish("r1", "done", "ok")
    run(go())
    assert json.loads(stored_runs(sessions)[0].graph)["sentiment"]["state"] == "done"


def test_a_failure_kept_by_an_earlier_version_is_said_in_words(web):
    alice_with_mailbox(web)
    run_id = seed_stored(web, log=[{"seq": 1, "ts": "2026-01-01T00:00:00+00:00", "node": "classify", "item": "x",
                                    "state": "failed", "text": "Failed (model_timeout).", "node_state": "failed",
                                    "caption": ""}])
    assert "the model did not answer in time (model_timeout)" in get(web, f"/runs/{run_id}/stream").text
