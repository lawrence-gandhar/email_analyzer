"""The Admin deletes accounts: everything stored for them goes, what was spent stays counted."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.accounts.models import Staff
from app.actions.models import Action
from app.dashboards.models import Briefing
from app.filters.models import FilterRule
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.narratives.models import Narrative, NarrativeUsage
from app.notifications.models import Notification
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from app.pipeline.models import ClearedUsage, KeptUsage, PipelineResult
from app.prompts.models import PromptVersion
from app.runs.models import PipelineRun
from app.runstate import RUNNING
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, count, db, loop, store, two_emails

MAIL_TABLES = (Mailbox, PipelineResult, ClearedUsage, OpenLoop, Observation, MailMessage, PipelineRun, FilterRule,
               PromptVersion, Notification, Briefing, Narrative, Action, OpportunityDecision)


def as_admin(web):
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)


def uuid_of(web, username: str) -> str:
    return next(row.uuid for row in all_of(web, Staff) if row.username == username)


def alice_with_everything(web):
    """alice owns a mailbox with analyzed mail and one row in every table that can hold something of hers."""
    mailbox, _, _ = two_emails(web)
    store(web, FilterRule(mailbox_id=mailbox, field="from", match="domain", value="example.com"),
          PromptVersion(task="summary", mailbox_id=mailbox, version=1, instructions="Short"),
          Notification(owner_username="alice", title="Run finished"),
          Briefing(owner_username="alice", frequency="daily", slot="2026-01-02"),
          Narrative(owner_username="alice", view="own", kind="client_briefing", client="example.com",
                    sections="[]", facts="[]", digest="d"),
          NarrativeUsage(owner_username="alice", kind="client_briefing", status="done", model="m",
                         input_tokens=7, output_tokens=3, cost=Decimal("0.1")),
          OpportunityDecision(mailbox_id=mailbox, client="example.com", stage="won"))
    return mailbox


def figures(web):
    return web.blocking_portal.call(web.app.state.analytics_service.report, None).totals


def test_deleting_an_account_removes_everything_stored_for_it(web):
    alice_with_everything(web)
    as_admin(web)
    reply = post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    assert reply.headers["hx-redirect"] == "/staff"
    assert [row.username for row in all_of(web, Staff)] == ["bob"]
    for model in MAIL_TABLES:
        assert count(web, model) == 0, model


def test_what_was_spent_stays_counted_under_a_deleted_name(web):
    alice_with_everything(web)
    before = figures(web)
    as_admin(web)
    post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    assert figures(web) == before and before.cost > 0
    assert {row.owner_username for row in all_of(web, KeptUsage)} == {"alice (deleted)"}
    assert [row.owner_username for row in all_of(web, NarrativeUsage)] == ["alice (deleted)"]
    assert "alice (deleted)" in get(web, "/?days=all").text


def test_a_new_account_with_the_same_name_starts_from_nothing(web):
    alice_with_everything(web)
    as_admin(web)
    post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    post(web, "/staff", {"username": "alice", "display_name": "Alice", "password": STAFF_PASSWORD})
    report = web.blocking_portal.call(web.app.state.analytics_service.report, None, "alice")
    assert report.totals.analyses == 0


def test_a_deleted_person_is_signed_out_and_cannot_sign_in(web):
    alice_with_everything(web)
    as_admin(web)
    post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    sign_out(web)
    assert sign_in(web, "alice", STAFF_PASSWORD).headers.get("location") != "/"


def test_what_was_assigned_to_them_elsewhere_becomes_unassigned(web):
    alice_with_everything(web)
    store(web, Mailbox(uuid="bobs", owner_username="bob", name="B", host="h", port=993, security="ssl",
                       username="b@example.com", secret_token="t", secret_key_id="k"))
    row = loop("bobs", "<9@x>", "r9")
    row.owner = "alice"
    store(web, row)
    as_admin(web)
    post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    [kept] = all_of(web, OpenLoop)
    assert kept.mailbox_id == "bobs" and kept.owner == ""


def test_delete_selected_takes_only_the_ticked_accounts(web):
    alice_with_everything(web)
    as_admin(web)
    post(web, "/staff", {"username": "cara", "display_name": "Cara", "password": STAFF_PASSWORD,
                         "role": "management"})
    post(web, "/staff/delete", {"ids": [uuid_of(web, "alice"), uuid_of(web, "cara")]})
    assert [row.username for row in all_of(web, Staff)] == ["bob"]


def test_delete_all_needs_the_word(web):
    alice_with_everything(web)
    as_admin(web)
    assert post(web, "/staff/delete-all", {"confirm": "yes"}).headers["hx-reswap"] == "none"
    assert count(web, Staff) == 2
    post(web, "/staff/delete-all", {"confirm": "DELETE"})
    assert count(web, Staff) == 0 and count(web, Mailbox) == 0


def test_nothing_is_deleted_while_one_of_their_mailboxes_is_running(web):
    mailbox = alice_with_everything(web)
    with db(web) as session:
        row = session.scalar(select(Mailbox).where(Mailbox.uuid == mailbox))
        row.last_status, row.last_run_at = RUNNING, datetime.now(UTC)
        session.commit()
    as_admin(web)
    assert post(web, "/staff/delete-all", {"confirm": "DELETE"}).headers["hx-reswap"] == "none"
    assert count(web, Staff) == 2 and count(web, PipelineResult) == 2


def test_each_deletion_is_audited(web):
    alice_with_everything(web)
    as_admin(web)
    post(web, f"/staff/{uuid_of(web, 'alice')}/delete", {})
    assert "Deleted a Staff account" in get(web, "/audit").text


@pytest.mark.parametrize("path", ["/staff/delete", "/staff/delete-all", "/staff/x/delete"])
def test_staff_cannot_delete_accounts(web, path):
    alice_with_everything(web)
    assert post(web, path, {"confirm": "DELETE"}).status_code == 403
    assert count(web, Staff) == 2


def test_the_staff_page_offers_the_three_ways(web):
    alice_with_everything(web)
    as_admin(web)
    page = get(web, "/staff").text
    assert "Delete selected" in page and "Delete all" in page and f"/staff/{uuid_of(web, 'bob')}/delete" in page
