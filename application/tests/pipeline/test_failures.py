"""A failed step says what happened: in the log, and in what the page shows when its box is clicked."""

import json

from ai_kit.llm.base import ModelError

from tests.pipeline.fakes import FakeLLM
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.runs.test_runs import run, sessions, stored_runs, tracked  # noqa: F401 - the fixture


def failures(sessions, llm, inbox=None):  # noqa: F811
    service, _ = tracked(sessions, FakeSources(), FetchingProvider(inbox or [mail(1)]), llm)
    run(service.run_mailbox("m1"))
    [stored] = stored_runs(sessions)
    return json.loads(stored.log)


def test_a_category_outside_the_list_is_named_with_the_list(sessions):  # noqa: F811
    llm = FakeLLM(CategoryReply={"category": "Refunds " + "x" * 100, "confidence": 0.9})
    [event] = [e for e in failures(sessions, llm) if e["state"] == "failed" and e["node"] == "classify"]
    assert 'the model answered "refunds ' in event["text"]
    assert "not one of: support, sales, billing, spam, other" in event["text"]
    assert event["text"].endswith("after 1 try (model_bad_reply).") and "x" * 41 not in event["text"]
    found = event["failure"]
    assert (found["code"], found["subject"], found["sender"], found["tries"]) == (
        "model_bad_reply", "Refund", "bob@example.com", 1)
    assert found["href"].startswith("/results/") and found["reason"] in event["text"]


def test_a_server_error_is_logged_with_its_cause_and_each_retry(sessions, monkeypatch):  # noqa: F811
    async def no_wait(seconds):
        return None
    monkeypatch.setattr("asyncio.sleep", no_wait)
    llm = FakeLLM(SentimentReply=ModelError("model_unavailable", "the model server answered HTTP 503"))
    lines = [e for e in failures(sessions, llm) if e["node"] == "sentiment"]
    assert [e["text"] for e in lines if e["text"].startswith("Try")] == [
        "Try 2 of 3: the model server answered HTTP 503.", "Try 3 of 3: the model server answered HTTP 503."]
    [failed] = [e for e in lines if e["state"] == "failed"]
    assert failed["text"] == "Failed: the model server answered HTTP 503, after 3 tries (model_unavailable)."


def test_no_email_text_reaches_the_log(sessions):  # noqa: F811
    llm = FakeLLM(SummaryReply=RuntimeError("body 1 is secret"))
    log = failures(sessions, llm)
    assert "secret" not in json.dumps(log) and any("RuntimeError" in e["text"] for e in log)


def test_a_long_email_says_which_part_failed(sessions):  # noqa: F811
    from dataclasses import replace

    long = replace(mail(1), text="\n\n".join("word " * 500 for _ in range(3)))
    llm = FakeLLM(SentimentReply=ModelError("model_error", "the model server answered HTTP 500"))
    [failed] = [e for e in failures(sessions, llm, [long]) if e["state"] == "failed" and e["node"] == "sentiment"]
    assert "part 1 of 3" in failed["text"]


def test_the_owner_is_told_which_step_failed_and_where_to_look(sessions):  # noqa: F811
    told = []

    async def notify(*message):
        told.append(message)

    service, _ = tracked(sessions, FakeSources(), FetchingProvider([mail(1)]),
                         FakeLLM(CategoryReply={"category": "refunds", "confidence": 1}))
    service._notify = notify
    run(service.run_mailbox("m1"))
    [(owner, title, body, tone, link)] = told
    [stored] = stored_runs(sessions)
    assert (owner, title, tone, link) == ("alice", "Run finished with problems: Support", "danger",
                                          f"/results?run={stored.uuid}")
    assert body.endswith("Category failed for 1 email.")
