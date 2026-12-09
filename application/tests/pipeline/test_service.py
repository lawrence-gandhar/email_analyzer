"""One run of one mailbox: fetch, filter, skip what is stored, analyze, store, move the bookmark."""

import asyncio

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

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
