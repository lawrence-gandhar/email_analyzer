"""Looking back: the last 90 days of analyzed mail is analyzed again for what it tells about clients."""

from datetime import UTC, datetime, timedelta

from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService, backfill_since
from app.runstate import RUNNING
from tests.pipeline.fakes import FakeLLM, failing
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_service import CATEGORIES, run


def world(tmp_path, *rows):
    url = f"sqlite:///{tmp_path}/b.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")),
                                  expire_on_commit=False)
    results = ResultRepository(sessions)
    run(results.add(*rows))
    return results


def old(uid, days=1, signals="{}", **extra):
    values = {"mailbox_id": "m1", "message_id": f"<{uid}@x>", "status": "done", "direction": "in", "signals": signals,
              "summary": "before", "received_at": datetime.now(UTC) - timedelta(days=days)} | extra
    return PipelineResult(**values)


def look_back(results, inbox, sources=None, llm=None):
    sources = sources or FakeSources(track_loops=True)
    run(PipelineService(sources, results, FetchingProvider(inbox), llm or FakeLLM(), CATEGORIES).backfill("m1"))
    return sources


def current(results):
    return {row.message_id: row.summary for row in run(results.for_mailboxes(["m1"]))}


def test_only_recent_analyzed_mail_without_observations_is_counted(tmp_path):
    results = world(tmp_path, old(1), old(2, days=120), old(3, signals='{"observations": []}'),
                    old(4, superseded=True), old(5, direction="out"), old(6, status="failed"),
                    old(7, received_at=None))
    found = run(results.unobserved("m1", backfill_since()))
    assert sorted(row.message_id for row in found) == ["<1@x>", "<7@x>"]


def test_they_are_analyzed_again_and_only_observations_are_handed_on(tmp_path):
    results = world(tmp_path, old(1), old(2), old(3))
    sources = look_back(results, [mail(1), mail(2)])  # 3 is no longer on the server
    assert current(results) == {"<1@x>": "A short summary.", "<2@x>": "A short summary.", "<3@x>": "before"}
    assert sorted(r["message_id"] for r in sources.seen) == ["<1@x>", "<2@x>"] and sources.records == []
    assert sources.mailbox.last_status == ("Looked back at 3 emails: 2 analyzed, 0 failed, "
                                           "1 no longer on the mail server.")
    assert sources.mailbox.last_uid is None
    history = run(results.history("m1", "<1@x>"))
    assert [row.superseded for row in history] == [False, True]


def test_a_failed_analysis_keeps_the_earlier_result_and_its_cost_is_still_counted(tmp_path):
    results = world(tmp_path, old(1))
    sources = look_back(results, [mail(1)], llm=FakeLLM(SentimentReply=failing()))
    assert current(results) == {"<1@x>": "before"} and sources.seen == []
    assert [row.status for row in run(results.find(PipelineResult, PipelineResult.superseded.is_(True)))] == ["failed"]


def test_it_does_not_start_over_another_run_or_without_tracking(tmp_path):
    results = world(tmp_path, old(1))
    busy = FakeSources(track_loops=True)
    busy.mailbox.last_status, busy.mailbox.last_run_at = RUNNING, datetime.now(UTC)
    for sources in (busy, FakeSources(track_loops=False)):
        look_back(results, [mail(1)], sources)
        assert current(results) == {"<1@x>": "before"} and sources.seen == []


def test_more_than_one_batch_is_all_looked_at(tmp_path):
    results = world(tmp_path, *[old(uid) for uid in range(1, 53)])
    sources = look_back(results, [mail(uid) for uid in range(1, 53)])
    assert len(sources.seen) == 52
