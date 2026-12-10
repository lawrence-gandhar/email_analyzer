"""Escalations, questions, opportunities and promises: only what the email itself says."""

import json

from app.mail_providers.base import RawEmail
from tests.pipeline.fakes import FakeLLM
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_service import run, service, sessions, stored  # noqa: F401
from datetime import UTC, datetime
from types import SimpleNamespace

THREAT = {"frustration": "strong", "frustration_quote": "body 1", "items": [
    {"kind": "cancellation_threat", "note": "Will cancel.", "quote": "BODY  1"},
    {"kind": "question", "note": "Invented.", "quote": "words that are not there"},
    {"kind": "cancellation_threat", "note": "Said twice.", "quote": "body 1"}]}


def reply(uid=9, text="I will send the report by Friday.\n\n> What about the report?"):
    return RawEmail(uid=uid, message_id=f"<{uid}@us>", subject="Re: report", sender="me@agency.com",
                    date=datetime(2026, 1, 5, 9, tzinfo=UTC), text=text, html=None, to=("bob@acme.com",))


def sent(raw):
    return SimpleNamespace(mail=raw, thread_key="<1@x>", client="acme.com")


def test_a_claim_without_a_quote_in_the_email_is_dropped(sessions):
    llm = FakeLLM(SignalsReply=THREAT)
    run(service(sessions, FakeSources(), FetchingProvider([mail(1)]), llm).run_mailbox("m1"))
    [row] = stored(sessions)
    signals = json.loads(row.signals)
    assert signals["frustration"] == "strong" and row.direction == "in"
    assert [(i["kind"], i["quote"]) for i in signals["items"]] == [("cancellation_threat", "BODY  1")]
    assert "signals" in json.loads(row.prompts)["tasks"]


def test_a_new_reply_of_ours_is_read_for_promises_only(sessions):
    llm = FakeLLM(PromisesReply={"promises": [
        {"note": "Report.", "quote": "I will send the report by Friday.", "due": "2026-01-09"},
        {"note": "Old.", "quote": "What about the report?", "due": ""}]})
    sources = FakeSources()
    sources.sent = [sent(reply())]
    run(service(sessions, sources, FetchingProvider([]), llm).run_mailbox("m1"))
    [row] = stored(sessions)
    assert row.direction == "out" and list(json.loads(row.prompts)["tasks"]) == ["promises"]
    [promise] = json.loads(row.signals)["items"]  # the quoted question is not ours
    assert (promise["kind"], promise["due"]) == ("promise", "2026-01-09")
    assert [name for name, _, _ in llm.calls] == ["PromisesReply"]
    assert "Sent on: Monday 2026-01-05" in llm.calls[0][2]
    assert "1 of your replies checked" in sources.mailbox.last_status
    assert [r["direction"] for r in sources.records] == ["out"]


def test_a_due_date_before_the_email_or_not_a_date_is_ignored(sessions):
    llm = FakeLLM(PromisesReply={"promises": [{"quote": "I will send the report", "due": "2025-01-01"},
                                              {"quote": "report by Friday", "due": "Friday"}]})
    sources = FakeSources()
    sources.sent = [sent(reply())]
    run(service(sessions, sources, FetchingProvider([]), llm).run_mailbox("m1"))
    assert [i["due"] for i in json.loads(stored(sessions)[0].signals)["items"]] == ["", ""]
