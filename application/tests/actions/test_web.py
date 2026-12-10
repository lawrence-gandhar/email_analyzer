"""The action pages: Staff work their own, Management reads one row per client and rule, and that is logged."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.actions.models import Action
from app.ledger.models import MailMessage
from app.observations.models import Observation
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, store
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


def action(box, result, client="acme.com", rule="engagement", **values):
    quotes = [{"result_id": result, "message_id": "<a1>", "quote": f"we need reports {client}",
               "date": NOW.isoformat()}]
    return Action(**{"mailbox_id": box, "client": client, "rule": rule, "owner": "alice", "due": "2000-01-01",
                     "reason": f"Counted for {client}.", "evidence": json.dumps(quotes), "evidence_at": NOW, **values})


@pytest.fixture
def world(web):
    """alice and bob each hold the same unmet need of acme.com; bob alone has one of bolt.com."""
    boxes = three_mailboxes(web)
    alice, bob = boxes["alice"], boxes["bob"]
    mine = add_result(web, alice, "<a1>", "Reports", body="we need reports acme.com")
    theirs = add_result(web, bob, "<b1>", "Reports", body="we need reports acme.com")
    store(web, action(alice, mine), action(bob, theirs, owner="bob"), action(bob, theirs, "bolt.com", owner="bob"),
          MailMessage(mailbox_id=alice, message_id="<a1>", thread_key="<a1>", direction="in", client="acme.com",
                      sent_at=NOW - timedelta(days=3)),
          Observation(mailbox_id=alice, fingerprint="need", message_id="<a1>", result_id=mine, client="acme.com",
                      kind="unmet_requirement", quote="we need reports", observed_at=NOW - timedelta(days=3)),
          Observation(mailbox_id=alice, fingerprint="trust", message_id="<a1>", result_id=mine, client="acme.com",
                      kind="trust_concern", quote="can we rely on you", observed_at=NOW - timedelta(days=3)))
    return boxes, mine


def staff(web, name="alice"):
    sign_in(web, name, STAFF_PASSWORD)


def mine(web, boxes):
    return next(row for row in all_of(web, Action) if row.mailbox_id == boxes["alice"])


def test_staff_see_their_own_actions_with_what_why_and_the_words(web, world):
    staff(web)
    page = get(web, "/actions").text
    for part in ("acme.com", "alice box", "Explore a potential new engagement.", "Counted for acme.com.",
                 "A need we do not meet", "we need reports acme.com", "Overdue", "2000-01-01"):
        assert part in page, part
    assert "bolt.com" not in page and 'href="/actions"' in get(web, "/").text


@pytest.mark.parametrize("word, status", [("done", "done"), ("dismiss", "dismissed")])
def test_an_action_is_finished_once_by_its_own_mailbox(web, world, word, status):
    boxes, _ = world
    row = mine(web, boxes)
    other = next(r for r in all_of(web, Action) if r.mailbox_id == boxes["bob"])
    staff(web)
    assert post(web, f"/actions/{other.uuid}/{word}", {}).status_code == 404
    assert post(web, f"/actions/{row.uuid}/{word}", {}).status_code in (200, 204)
    assert mine(web, boxes).status == status and mine(web, boxes).closed_by == "alice"
    assert "acme.com" not in get(web, "/actions").text and status.title() in get(web, "/actions?view=closed").text


def test_an_action_can_be_given_to_an_active_staff_user(web, world):
    boxes, _ = world
    row = mine(web, boxes)
    staff(web)
    assert post(web, f"/actions/{row.uuid}/assign", {"owner": "nobody-here"}).status_code == 404
    post(web, f"/actions/{row.uuid}/assign", {"owner": "bob"})
    assert mine(web, boxes).owner == "bob"


def test_management_reads_one_row_per_client_and_rule_and_cannot_change_them(web, world):
    staff(web, "mia")
    page = get(web, "/insights/actions").text
    assert page.count("Counted for acme.com.") == 1 and "bolt.com" in page and "recorded in the audit log" in page
    assert "/done" not in page
    sign_out(web)
    staff(web)
    assert get(web, "/insights/actions").status_code == 403


def test_the_client_page_says_what_we_are_missing(web, world):
    staff(web)
    page = get(web, "/clients/acme.com?tab=missing").text
    for part in ("What we do well", "Where we fall short", "Opportunities missed", "What to do next",
                 "Early warnings", "Trust concern", "can we rely on you", "Explore a potential new engagement"):
        assert part in page, part
    assert "Sentiment over time" not in page and "Sentiment over time" in get(web, "/clients/acme.com").text
