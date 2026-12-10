"""The opportunity pages: Staff work their own pipeline, Management reads it merged, and that is logged."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import db, store
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


def ago(days):
    return NOW - timedelta(days=days)


def interest(box, ident, result, client, service, days, **values):
    return Observation(mailbox_id=box, fingerprint=box + ident + service, message_id=ident, result_id=result,
                       client=client, kind="service_interest", value=service, quote=f"we need {service}",
                       observed_at=ago(days), **values)


@pytest.fixture
def world(web):
    """alice: a fresh Azure interest and an old, forgotten training one; bob: the same Azure interest from acme."""
    boxes = three_mailboxes(web)
    alice, bob = boxes["alice"], boxes["bob"]
    result = add_result(web, alice, "<a1>", "Azure plans", body="we need Cloud migration")
    other = add_result(web, bob, "<b1>", "Azure too", body="we need Cloud migration")
    store(web, interest(alice, "<a1>", result, "acme.com", "Cloud migration", 3, sale_type="new_project",
                        interest="high", expected="2027-02-01"),
          interest(alice, "<a2>", result, "bolt.com", "Training", 40, sale_type="renewal"),
          interest(bob, "<b1>", other, "acme.com", "Cloud migration", 2),
          Observation(mailbox_id=alice, fingerprint="rival", message_id="<a1>", result_id=result, client="acme.com",
                      kind="competitor", value="Rival Ltd", topic="Cloud migration", note="They are cheaper",
                      quote="Rival quoted less", observed_at=ago(3)),
          MailMessage(mailbox_id=alice, message_id="<a1>", thread_key="<a1>", direction="in", client="acme.com",
                      sent_at=ago(3)))
    return boxes, result


def staff(web, name="alice"):
    sign_in(web, name, STAFF_PASSWORD)


def view(web, name, base="/opportunities"):
    return get(web, f"{base}?view={name}").text


def stored(web) -> list[OpportunityDecision]:
    with db(web) as session:
        return list(session.scalars(select(OpportunityDecision)))


def where(web, boxes, client="acme.com", service="Cloud%20migration"):
    return f"/opportunities/{client}?box={boxes['alice']}&service={service}"


def test_staff_see_their_own_pipeline_and_what_is_forgotten(web, world):
    staff(web)
    page = view(web, "pipeline")
    for part in ("acme.com", "Cloud migration", "bolt.com", "Training", "New project", "Identified", "2027-02-01",
                 "alice box"):
        assert part in page, part
    assert "bob box" not in page and 'href="/opportunities"' in get(web, "/").text
    leaked = view(web, "leakage")
    assert "Training" in leaked and "No follow-up" in leaked and "Cloud migration" not in leaked
    assert "Training" in view(web, "noowner")
    renewals = view(web, "renewals")
    assert "Training" in renewals and "Cloud migration" not in renewals
    competitors = view(web, "competitors")
    assert "Rival Ltd" in competitors and "They are cheaper" in competitors
    assert "2027 Q1" in view(web, "forecast") and "No date" in view(web, "forecast")
    assert "Cloud migration" not in view(web, "pipeline&stage=followed_up")


def test_the_owner_of_the_mailbox_decides_and_each_decision_is_logged(web, world):
    boxes, result = world
    staff(web)
    page = get(web, where(web, boxes)).text
    assert "we need Cloud migration" in page and f'href="/results/{result}"' in page and 'name="owner"' in page
    saved = post(web, where(web, boxes), {"action": "save", "owner": "bob", "sale_type": "upsell",
                                          "expected": "2027-05-01"})
    assert saved.status_code == 204
    [row] = stored(web)
    assert (row.owner, row.sale_type, row.expected) == ("bob", "upsell", "2027-05-01")
    assert "Upsell" in view(web, "pipeline")
    assert post(web, where(web, boxes), {"action": "won", "reason": "They signed"}).status_code == 204
    closed = view(web, "closed")
    assert "Won" in closed and "They signed" in closed and "Cloud migration" not in view(web, "pipeline")
    [row] = stored(web)
    assert post(web, where(web, boxes) + f"&row={row.uuid}", {"action": "reopen"}).status_code == 204
    assert "Cloud migration" in view(web, "pipeline")
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    log = get(web, "/audit").text
    assert "Changed an opportunity" in log and "Marked an opportunity won or lost" in log


@pytest.mark.parametrize("bad", [{"action": "save", "owner": "nobody"}, {"action": "save", "expected": "soon"},
                                 {"action": "save", "sale_type": "gift"}, {"action": "delete"}])
def test_a_value_that_makes_no_sense_changes_nothing(web, world, bad):
    boxes, _ = world
    staff(web)
    assert post(web, where(web, boxes), bad).status_code in (200, 404)
    assert stored(web) == []


def test_another_persons_opportunity_cannot_be_seen_or_changed(web, world):
    boxes, _ = world
    staff(web, "bob")
    assert get(web, where(web, boxes)).status_code == 404
    assert post(web, where(web, boxes), {"action": "won"}).status_code == 404
    assert stored(web) == []


def test_management_reads_them_merged_and_each_view_is_logged(web, world):
    _, result = world
    staff(web, "mia")
    page = view(web, "pipeline", "/insights/opportunities")
    assert page.count(">Cloud migration<") == 1 and "recorded in the audit log" in page
    one = get(web, "/insights/opportunities/acme.com?service=Cloud%20migration").text
    assert f"/insights/email/{result}" in one and 'name="owner"' not in one
    assert post(web, "/insights/opportunities/acme.com?service=Cloud%20migration", {"action": "won"}).status_code == 405
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "Viewed the opportunities" in get(web, "/audit").text


@pytest.mark.parametrize("who", ["alice", "admin"])
def test_only_management_may_see_across_mailboxes(web, world, who):
    sign_in(web, who, ADMIN_PASSWORD if who == "admin" else STAFF_PASSWORD)
    assert get(web, "/insights/opportunities").status_code == 403


def test_the_client_page_rates_growth(web, world):
    staff(web)
    page = get(web, "/clients/acme.com").text
    assert "Growth potential" in page and ">High<" in page and "Open opportunities: 1" in page


def test_the_leak_days_are_a_setting(web, world):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "Days before an opportunity counts as leaked" in get(web, "/settings").text
    sign_out(web)
    staff(web)
    assert "Training" in view(web, "leakage")
    live = asyncio.run(web.app.state.settings_service.live())
    assert live.leak_days == 14


def test_a_quiet_client_who_showed_interest_is_dormant(web, world):
    boxes, _ = world
    for number in range(16):  # wrote every few days, then nothing for two months
        store(web, MailMessage(mailbox_id=boxes["alice"], message_id=f"<h{number}>", thread_key=f"<h{number}>",
                               direction="out" if number % 2 else "in", client="bolt.com",
                               sent_at=ago(60 + number * 3)))
    staff(web)
    dormant = view(web, "dormant")
    assert "bolt.com" in dormant and "Training" in dormant and "acme.com" not in dormant


def test_an_owner_whose_account_was_disabled_is_kept(web, world):
    boxes, _ = world
    store(web, OpportunityDecision(mailbox_id=boxes["alice"], client="acme.com", service="Cloud migration",
                                   owner="gone"))
    staff(web)
    assert '<option value="gone" selected>' in get(web, where(web, boxes)).text
    assert post(web, where(web, boxes), {"action": "save", "owner": "gone", "sale_type": "upsell"}).status_code == 204
    assert [(r.owner, r.sale_type) for r in stored(web)] == [("gone", "upsell")]
