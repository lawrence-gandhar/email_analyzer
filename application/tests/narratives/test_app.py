"""The narrative table and costs as the rest of the application sees them."""

import json
from datetime import UTC, datetime
from decimal import Decimal

from app.narratives.models import Narrative, NarrativeUsage
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, store, two_emails

NOW = datetime.now(UTC)


def narrative(mailbox, message_id, client="example.com") -> Narrative:
    facts = [{"text": "a", "result_id": "r", "sources": [[mailbox, message_id]]}]
    return Narrative(owner_username="alice", view="own", kind="client_briefing", client=client,
                     facts=json.dumps(facts), sections="{}")


def used(**values) -> NarrativeUsage:
    return NarrativeUsage(**{"owner_username": "alice", "kind": "client_briefing", "status": "done", "model": "m1",
                             "input_tokens": 1000, "output_tokens": 100, "cost": Decimal("1.5"), "created_at": NOW,
                             **values})


def admin(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)


def test_deleting_a_cited_email_deletes_the_narrative_and_keeps_its_cost(web):
    mailbox, first, _ = two_emails(web)
    store(web, narrative(mailbox, "<1@x>"), narrative(mailbox, "<2@x>", "globex.com"), used())
    assert post(web, f"/results/{first}/delete", {}).status_code in (200, 204)
    assert [row.client for row in all_of(web, Narrative)] == ["globex.com"]
    assert len(all_of(web, NarrativeUsage)) == 1


def test_clearing_everything_deletes_every_narrative_that_drew_on_the_mailbox(web):
    mailbox, _, _ = two_emails(web)
    store(web, narrative(mailbox, "<gone-from-results@x>"))
    assert post(web, "/results/clear", {}).status_code == 204
    assert not all_of(web, Narrative)


def test_narrative_cost_is_in_the_usage_figures(web):
    admin(web)
    post(web, "/staff", {"username": "alice", "display_name": "Alice", "password": "a-long-staff-password"})
    store(web, used())
    page = get(web, "/").text
    assert "$1.50" in page


def test_the_admin_edits_narrative_prompts_and_staff_never_see_them(web):
    admin(web)
    assert "Client briefing" in get(web, "/system-prompts").text
    saved = post(web, "/system-prompts/client_briefing", {"instructions": "Be brief."})
    assert saved.status_code in (200, 204) and "Be brief." in get(web, "/system-prompts").text
    post(web, "/staff", {"username": "alice", "display_name": "Alice", "password": "a-long-staff-password"})
    sign_out(web)
    sign_in(web, "alice", "a-long-staff-password")
    assert "Client briefing" not in get(web, "/prompts").text


def test_the_monthly_limit_is_a_setting(web):
    admin(web)
    page = get(web, "/settings").text
    assert "Monthly spend limit for narratives" in page
