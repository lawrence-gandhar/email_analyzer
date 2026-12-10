"""The observations on a result's page, and calling one wrong."""

import json
from datetime import UTC, datetime

from app.observations.models import Observation
from app.pipeline.models import PipelineResult
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, db, store
from tests.pipeline.test_results_web import alice_with_result

QUOTE = "Acme quoted us less"
SIGNALS = json.dumps({"frustration": "none", "frustration_quote": "", "items": [],
                      "observations": [{"kind": "competitor", "quote": QUOTE}]})


def analyzed(web, signals=SIGNALS, rows=True):
    mailbox, result = alice_with_result(web)
    with db(web) as session:
        row = session.query(PipelineResult).filter_by(uuid=result).one()
        row.body, row.signals = f"Hello. {QUOTE} for hosting.", signals
        session.commit()
    if rows:
        store(web, Observation(mailbox_id=mailbox, message_id="<1@x>", result_id=result, fingerprint="f1",
                               client="example.com", kind="competitor", value="Acme", topic="Hosting",
                               note="They are cheaper.", quote=QUOTE, confidence=0.8, unlisted=True,
                               observed_at=datetime(2026, 1, 1, tzinfo=UTC)))
    return result


def page(web, result):
    return get(web, f"/results/{result}").text


def test_the_page_lists_observations_and_highlights_their_quotes(web):
    text = page(web, analyzed(web))
    for part in ("Competitor", "Acme", "Hosting", "They are cheaper.", "AI suggestion, 80% sure", "Unlisted service",
                 "Not real"):
        assert part in text, part
    assert f'ui-hl__mark--signal">{QUOTE}</mark>' in text


def test_not_real_and_undo(web):
    result = analyzed(web)
    [row] = all_of(web, Observation)
    reply = post(web, f"/observations/{row.uuid}/not-real", {})
    assert reply.status_code == 200 and "Marked not real" in reply.text and "Undo" in reply.text
    assert all_of(web, Observation)[0].verdict_by == "alice"
    assert "Marked not real" in page(web, result)
    reply = post(web, f"/observations/{row.uuid}/undo", {})
    assert "Marked not real" not in reply.text and all_of(web, Observation)[0].verdict == ""


def test_another_person_cannot_judge(web):
    analyzed(web)
    [row] = all_of(web, Observation)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert post(web, f"/observations/{row.uuid}/not-real", {}).status_code == 404
    assert post(web, "/observations/nothing/undo", {}).status_code == 404
    assert all_of(web, Observation)[0].verdict == ""


def test_an_older_result_says_it_was_not_analyzed_for_this(web):
    assert "Not analyzed for this" in page(web, analyzed(web, signals='{"items": []}', rows=False))


def test_nothing_noticed_is_not_the_same_as_noticed_and_not_kept(web):
    result = analyzed(web, signals='{"items": [], "observations": []}', rows=False)
    assert "Nothing noticed in this email." in page(web, result)


def test_what_was_noticed_but_not_kept_says_so(web):
    assert "Noticed, but not kept" in page(web, analyzed(web, rows=False))


def test_a_mailbox_that_does_not_track_says_so(web):
    from app.mailboxes.models import Mailbox

    result = analyzed(web, rows=False)
    with db(web) as session:
        session.query(Mailbox).update({"track_loops": False})
        session.commit()
    assert "Turn on Track open loops and clients" in page(web, result)
