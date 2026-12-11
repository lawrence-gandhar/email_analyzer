"""Sent mail that matches the rules gets sentiment, category and summary, and is asked for nothing about clients."""

from sqlalchemy import select

from app.ledger.service import Sent
from app.pipeline.models import PipelineResult
from tests.pipeline.fakes import FakeLLM, failing
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_service import run, service, sessions  # noqa: F401 - the fixture

ME = "support@example.com"


def ours(uid: int, subject: str = "Refund sent"):
    return mail(uid, subject, ME)


def reply(sent_mail):
    return Sent(sent_mail, sent_mail.message_id, "example.com")


def stored(sessions) -> dict:  # noqa: F811
    async def go():
        async with sessions() as s:
            return {row.message_id: row for row in await s.scalars(select(PipelineResult))}
    return run(go())


def one_run(sessions, *, inbox=(), sent=(), tracked=(), llm=None, sources=None, provider=None):  # noqa: F811
    sources = sources or FakeSources()
    sources.sent = [reply(m) for m in tracked]
    provider = provider or FetchingProvider(list(inbox), list(sent))
    llm = llm or FakeLLM()
    summary = run(service(sessions, sources, provider, llm).run_mailbox("m1"))
    return sources, llm, summary


def test_matched_sent_mail_gets_sentiment_category_and_summary(sessions):  # noqa: F811
    sources, llm, _ = one_run(sessions, sent=[ours(5)])
    row = stored(sessions)["<5@x>"]
    assert (row.direction, row.status, row.sentiment_label, row.category) == ("out", "done", "negative", "support")
    assert row.summary == "A short summary." and sources.mailbox.last_sent_uid == 5
    assert llm.count("SignalsReply") == 0 and llm.count("PromisesReply") == 0 and llm.count() == 3
    assert "1 sent email analyzed." in sources.mailbox.last_status


def test_unmatched_sent_mail_is_not_given_to_the_model(sessions):  # noqa: F811
    sources, llm, _ = one_run(sessions, sent=[ours(5, "Lunch")])
    assert llm.count() == 0 and stored(sessions) == {} and sources.mailbox.last_sent_uid == 5


def test_a_tracked_reply_that_matches_is_analyzed_once_with_promises(sessions):  # noqa: F811
    _, llm, _ = one_run(sessions, sent=[ours(5)], tracked=[ours(5)])
    assert (llm.count("SentimentReply"), llm.count("PromisesReply"), llm.count()) == (1, 1, 4)
    assert len(stored(sessions)) == 1


def test_a_tracked_reply_past_the_fifty_read_still_gets_the_full_analysis(sessions):  # noqa: F811
    _, llm, _ = one_run(sessions, sent=[], tracked=[ours(90)])
    assert (llm.count("SentimentReply"), llm.count("PromisesReply")) == (1, 1)


def test_a_tracked_reply_that_does_not_match_is_read_for_promises_only(sessions):  # noqa: F811
    _, llm, _ = one_run(sessions, sent=[ours(5, "Lunch")], tracked=[ours(5, "Lunch")])
    assert (llm.count("PromisesReply"), llm.count()) == (1, 1)


def test_mail_to_ourselves_gives_one_result(sessions):  # noqa: F811
    one_run(sessions, inbox=[mail(1)], sent=[mail(1)])
    assert [row.direction for row in stored(sessions).values()] == ["in"]


def test_a_sent_folder_failure_keeps_the_inbox_results_and_the_sent_bookmark(sessions):  # noqa: F811
    provider = FetchingProvider([mail(1)])
    provider.sent_error = "Could not read the folder."
    sources, _, summary = one_run(sessions, provider=provider)
    assert list(stored(sessions)) == ["<1@x>"] and summary.done == 1
    assert (sources.mailbox.last_uid, sources.mailbox.last_sent_uid) == (1, None)


def test_a_model_failure_on_sent_mail_is_stored_and_moves_the_bookmark(sessions):  # noqa: F811
    sources, _, summary = one_run(sessions, sent=[ours(5)], llm=FakeLLM(SentimentReply=failing()))
    assert stored(sessions)["<5@x>"].status == "failed" and sources.mailbox.last_sent_uid == 5
    assert summary.failed == 1


def test_the_next_run_asks_for_sent_mail_after_the_bookmark(sessions):  # noqa: F811
    sources, llm, _ = one_run(sessions, sent=[ours(5)])
    one_run(sessions, sent=[ours(5), ours(6)], sources=sources, llm=llm)
    assert llm.count("SentimentReply") == 2 and sources.mailbox.last_sent_uid == 6
