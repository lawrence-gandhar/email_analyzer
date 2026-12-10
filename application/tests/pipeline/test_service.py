"""One run of one mailbox: fetch, filter, skip what is stored, analyze, store, move the bookmark."""

import asyncio

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.mail_providers.base import ProviderError
from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService
from tests.pipeline.fakes import FakeLLM
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail

CATEGORIES = ["support", "sales", "billing", "spam", "other"]


@pytest.fixture
def sessions(tmp_path):
    url = f"sqlite:///{tmp_path}/p.db"
    Base.metadata.create_all(create_engine(url))
    return async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)


def service(sessions, sources, provider, llm=None):
    return PipelineService(sources, ResultRepository(sessions), provider, llm or FakeLLM(), CATEGORIES,
                           max_concurrency=2)


def run(coro):
    return asyncio.run(coro)


def count(sessions) -> int:
    async def go():
        async with sessions() as s:
            return await s.scalar(select(func.count()).select_from(PipelineResult))
    return run(go())


def test_only_matching_emails_processed(sessions):
    sources = FakeSources()
    provider = FetchingProvider([mail(1), mail(2, "Newsletter"), mail(3, "REFUND again")])
    summary = run(service(sessions, sources, provider).run_mailbox("m1"))
    assert (summary.fetched, summary.matched, summary.done, summary.failed, summary.skipped) == (3, 2, 2, 0, 0)
    assert count(sessions) == 2


def test_rerun_skips_existing_message_ids(sessions):
    sources = FakeSources()
    inbox = [mail(1), mail(2)]
    svc = service(sessions, sources, FetchingProvider(inbox))
    run(svc.run_mailbox("m1"))
    sources.mailbox.last_uid = None  # as if the bookmark were lost: the same emails come back
    summary = run(svc.run_mailbox("m1"))
    assert summary.skipped == summary.matched == 2 and summary.done == 0 and count(sessions) == 2


def test_last_uid_advances(sessions):
    sources = FakeSources()
    provider = FetchingProvider([mail(5), mail(9, "Newsletter")])
    svc = service(sessions, sources, provider)
    run(svc.run_mailbox("m1"))
    assert sources.mailbox.last_uid == 9 and sources.mailbox.last_run_at is not None
    run(svc.run_mailbox("m1"))
    assert provider.asked == [None, 9]


def test_provider_error_sets_last_status_and_raises_nothing_into_job(sessions):
    sources = FakeSources()
    provider = FetchingProvider([mail(1)])
    provider.error = "Could not reach the mail server."
    summary = run(service(sessions, sources, provider).run_mailbox("m1"))
    assert summary.fetched == 0 and sources.mailbox.last_status == "Could not reach the mail server."
    assert sources.mailbox.last_uid is None


def test_no_rules_reads_nothing(sessions):
    sources = FakeSources(rules=[])
    provider = FetchingProvider([mail(1)])
    summary = run(service(sessions, sources, provider).run_mailbox("m1"))
    assert summary.fetched == 0 and provider.asked == [] and "rule" in sources.mailbox.last_status.lower()


def test_a_failing_email_is_stored_as_failed_with_its_code(sessions):
    from tests.pipeline.fakes import failing

    sources = FakeSources()
    llm = FakeLLM(SentimentReply=failing("model_error"))
    summary = run(service(sessions, sources, FetchingProvider([mail(1)]), llm).run_mailbox("m1"))
    assert summary.failed == 1 and summary.done == 0

    async def rows():
        async with sessions() as s:
            return list(await s.scalars(select(PipelineResult)))
    [row] = run(rows())
    assert row.status == "failed" and row.failure_code == "model_error"


def test_a_disabled_or_unknown_mailbox_does_nothing(sessions):
    sources = FakeSources()
    sources.mailbox.is_active = False
    provider = FetchingProvider([mail(1)])
    assert run(service(sessions, sources, provider).run_mailbox("m1")).fetched == 0
    assert run(service(sessions, sources, provider).run_mailbox("nope")).fetched == 0 and provider.asked == []


def test_a_finished_run_notifies_the_owner(sessions):
    sent = []

    async def notify(*args):
        sent.append(args)

    svc = PipelineService(FakeSources(), ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(), CATEGORIES,
                          notify=notify)
    run(svc.run_mailbox("m1"))
    assert sent == [("alice", "Run finished: Support", "Read 1 new email: 1 analyzed, 0 failed, 0 already known.",
                     "success")]


def test_a_broken_run_notifies_as_a_problem_and_a_broken_notifier_does_not_fail_the_run(sessions):
    sent = []

    async def notify(*args):
        sent.append(args)

    provider = FetchingProvider([mail(1)])
    provider.error = "Could not reach the mail server."
    run(PipelineService(FakeSources(), ResultRepository(sessions), provider, FakeLLM(), CATEGORIES,
                        notify=notify).run_mailbox("m1"))
    assert sent[0][2:] == ("Could not reach the mail server.", "danger")

    async def broken(*args):
        raise RuntimeError("down")

    assert run(PipelineService(FakeSources(), ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(),
                               CATEGORIES, notify=broken).run_mailbox("m1")).done == 1


def test_a_result_keeps_the_whole_text_the_summary_and_the_evidence(sessions):
    import json

    llm = FakeLLM(SentimentReply={"label": "negative", "score": -0.6, "reason": "Angry.", "evidence": ["money back"]},
                  CategoryReply={"category": "billing", "confidence": 0.8, "reason": "Refund.", "evidence": ["refund"]},
                  SummaryReply={"summary": "Wants a refund."})
    run(service(sessions, FakeSources(), FetchingProvider([mail(1)]), llm).run_mailbox("m1"))

    async def rows():
        async with sessions() as s:
            return list(await s.scalars(select(PipelineResult)))
    [row] = run(rows())
    assert row.body and row.summary == "Wants a refund."
    assert row.sentiment_reason == "Angry." and json.loads(row.sentiment_evidence) == ["money back"]
    assert row.category_reason == "Refund." and json.loads(row.category_evidence) == ["refund"]


# -- a chain: each mail is analyzed for what it newly says, and the same words once -----------------------------

def chain_mail(uid: int, text: str):
    from dataclasses import replace

    return replace(mail(uid), text=text)


def stored(sessions) -> list[PipelineResult]:
    async def go():
        async with sessions() as s:
            return list(await s.scalars(select(PipelineResult).order_by(PipelineResult.id)))
    return run(go())


def test_a_reply_sends_the_model_only_what_its_sender_newly_wrote(sessions):
    first = "Please send the refund for order 77."
    second = f"Sent it today.\n\nOn Mon, Bob <b@x.com> wrote:\n> {first}\n"
    llm = FakeLLM()
    run(service(sessions, FakeSources(), FetchingProvider([chain_mail(1, first), chain_mail(2, second)]), llm)
        .run_mailbox("m1"))
    assert all("refund for order 77" not in user for name, _, user in llm.calls if "Sent it today" in user)
    one, two = stored(sessions)
    assert two.body == "Sent it today." and "refund for order 77" in two.quoted and one.quoted == ""


def test_the_same_words_under_another_message_id_reuse_the_earlier_results(sessions):
    llm = FakeLLM()
    sources = FakeSources()
    svc = service(sessions, sources, FetchingProvider([chain_mail(1, "Refund me today.")]), llm)
    run(svc.run_mailbox("m1"))
    asked = llm.count()
    svc2 = service(sessions, sources, FetchingProvider([chain_mail(2, "refund  me TODAY.")]), llm)
    sources.mailbox.last_uid = None
    run(svc2.run_mailbox("m1"))
    assert llm.count() == asked  # no new model call
    first, second = stored(sessions)
    assert second.message_id != first.message_id and second.status == "done"
    assert (second.summary, second.sentiment_label, second.category) == (first.summary, first.sentiment_label, first.category)
    assert second.sentiment_score == first.sentiment_score and second.body_hash == first.body_hash != ""


def test_a_failed_result_is_never_reused(sessions):
    from tests.pipeline.fakes import failing

    sources = FakeSources()
    bad = FakeLLM(SentimentReply=failing("model_error"))
    run(service(sessions, sources, FetchingProvider([chain_mail(1, "Refund me today.")]), bad).run_mailbox("m1"))
    good = FakeLLM()
    sources.mailbox.last_uid = None
    run(service(sessions, sources, FetchingProvider([chain_mail(2, "Refund me today.")]), good).run_mailbox("m1"))
    assert good.count() > 0


def test_analyze_again_asks_the_model_even_for_text_it_has_seen(sessions):
    sources = FakeSources()
    llm = FakeLLM()
    provider = FetchingProvider([chain_mail(1, "Refund me today.")])
    svc = service(sessions, sources, provider, llm)
    run(svc.run_mailbox("m1"))
    asked = llm.count()
    run(svc.analyze_one("m1", "", "<1@x>"))
    assert llm.count() == asked * 2


def test_each_run_updates_the_ledger_and_a_ledger_failure_never_fails_the_run(sessions):
    sources = FakeSources()
    run(service(sessions, sources, FetchingProvider([])).run_mailbox("m1"))
    assert sources.tracked == 1

    async def broken(row, provider):
        raise ProviderError("Could not read the folder.")

    sources.track = broken
    sources.mailbox.last_status = ""
    summary = run(service(sessions, sources, FetchingProvider([mail(1)])).run_mailbox("m1"))
    assert summary.done == 1 and "1 analyzed" in sources.mailbox.last_status


def test_a_deleted_email_is_not_brought_back_by_a_waiting_rerun(sessions):
    llm = FakeLLM()
    run(service(sessions, FakeSources(), FetchingProvider([mail(1)]), llm).analyze_one("m1", "", "<1@x>"))
    assert count(sessions) == 0 and llm.count() == 0


def test_batch_progress_is_dropped_once_a_run_ends(sessions):
    from contextlib import asynccontextmanager

    from langgraph.checkpoint.memory import InMemorySaver

    saver = InMemorySaver()

    @asynccontextmanager
    async def saved():
        yield saver

    svc = PipelineService(FakeSources(), ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(),
                          CATEGORIES, saver=saved)
    run(svc.run_mailbox("m1"))
    assert count(sessions) == 1 and not saver.storage


def test_what_follows_a_run_is_called_and_its_failure_never_fails_the_run(sessions):
    followed = []

    async def follow_up(row):
        followed.append(row.uuid)
        raise RuntimeError("down")

    svc = PipelineService(FakeSources(), ResultRepository(sessions), FetchingProvider([mail(1)]), FakeLLM(), CATEGORIES,
                          follow_up=follow_up)
    assert run(svc.run_mailbox("m1")).done == 1 and followed == ["m1"]


def test_a_result_keeps_the_emails_number_on_the_server(sessions):
    run(service(sessions, FakeSources(), FetchingProvider([mail(7)])).run_mailbox("m1"))
    [row] = stored(sessions)
    assert row.uid == 7
