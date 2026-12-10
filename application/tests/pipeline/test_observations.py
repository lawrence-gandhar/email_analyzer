"""What the signals call also notices about the client, for later counting."""

import json
from types import SimpleNamespace

from service_kit.db import Base
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.pipeline.findings import attention
from app.pipeline.nodes import make_detect_signals
from app.promptspec import compose
from tests.pipeline.fakes import FakeLLM
from tests.pipeline.test_nodes import run

BODY = "Great work on the audit. Acme quoted us less for hosting. We have 40k for security next year."
STATE = {"item_id": "<1@x>", "subject": "News", "body": BODY}


def observed(*items, services=()):
    llm = FakeLLM(SignalsReply={"observations": list(items)})
    return run(make_detect_signals(llm, services=services)(STATE))["signals"]["observations"]


def test_an_observation_keeps_what_the_email_says_and_missing_fields_are_fine():
    assert observed({"kind": "appreciation", "quote": "Great work on the audit"}) == [
        {"kind": "appreciation", "topic": "", "value": "", "note": "", "quote": "Great work on the audit",
         "confidence": None, "sale_type": "", "interest": "", "expected": ""}]


def test_a_quote_the_email_does_not_hold_drops_the_observation():
    assert observed({"kind": "budget", "value": "40k", "quote": "we have 50k"}) == []


def test_an_unknown_kind_or_an_impossible_confidence_does_not_fail_the_email():
    found = observed({"kind": "gossip", "quote": "Great work"},
                     {"kind": "budget", "quote": "40k for security", "confidence": 7, "topic": None, "value": " 40k "})
    assert [(i["kind"], i["value"], i["topic"], i["confidence"]) for i in found] == [("budget", "40k", "", None)]


def test_the_same_words_about_two_things_are_two_observations_and_a_repeat_is_one():
    quote = "Acme quoted us less for hosting"
    found = observed({"kind": "competitor", "value": "Acme", "quote": quote, "confidence": 0.8},
                     {"kind": "competitor", "value": "acme", "quote": quote},
                     {"kind": "competitor", "value": "Bolt", "quote": quote})
    assert [(i["value"], i["confidence"]) for i in found] == [("Acme", 0.8), ("Bolt", None)]


def test_services_on_the_admins_list_take_its_spelling_and_others_are_marked_unlisted():
    items = ({"kind": "service_interest", "value": "cyber security", "quote": "40k for security"},
             {"kind": "competitor", "value": "Acme", "topic": "Hosting", "quote": "Acme quoted us less"},
             {"kind": "service_interest", "value": "Audits", "quote": "Great work on the audit"},
             {"kind": "competitor", "value": "Acme", "quote": "quoted us less for hosting"})
    found = observed(*items, services=("Cyber Security", "Cloud hosting"))
    assert [(i["value"], i["topic"], i.get("unlisted", False)) for i in found] == [
        ("Cyber Security", "", False), ("Acme", "Hosting", True), ("Audits", "", True), ("Acme", "", False)]
    assert not any("unlisted" in i for i in observed(*items))  # no list, nothing is marked


def test_the_model_is_given_the_kinds_and_the_service_list():
    plain, listed = compose("signals", "x", []), compose("signals", "x", [], ("Cyber Security",))
    assert "trust_concern" in plain and "future_initiative" in plain and "Cyber Security" not in plain
    assert "Cyber Security" in listed
    llm = FakeLLM()
    run(make_detect_signals(llm, services=("Cyber Security",))(STATE))
    assert "Cyber Security" in llm.calls[0][1] and llm.count() == 1  # no extra call for observations


def test_a_result_stored_before_observations_still_shows_what_it_found():
    row = SimpleNamespace(signals=json.dumps({"frustration": "mild", "frustration_quote": "again", "items": []}))
    assert attention(row).frustration == "mild"


def test_the_runs_service_list_reaches_the_model_and_a_changed_list_is_a_new_analysis(tmp_path):
    from app.pipeline.service import PipelineService, _Analysis
    from app.pipeline.repository import ResultRepository
    from app.promptspec import built_in
    from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
    from tests.pipeline.test_service import CATEGORIES

    url = f"sqlite:///{tmp_path}/p.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)
    llm = FakeLLM()
    run(PipelineService(FakeSources(), ResultRepository(sessions), FetchingProvider([mail(1)]), llm, CATEGORIES,
                        services=("Cyber Security",)).run_mailbox("m1"))
    assert any(name == "SignalsReply" and "Cyber Security" in system for name, system, _ in llm.calls)

    def key(*services):
        return _Analysis("m", CATEGORIES, built_in(), (None, None), services=services).key

    assert key() != key("Cyber Security")
