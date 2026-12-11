"""The Admin sees usage per Staff member and overall; nobody else does, and no email content is on those pages."""

from decimal import Decimal

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff
from tests.pipeline.test_results_web import add_result


def with_usage(web):
    """Alice has one email analyzed twice; leaves the Admin signed in."""
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    mailbox = mailbox_id(web)
    spent = {"model": "model-a", "input_tokens": 1000, "output_tokens": 200, "cost": Decimal("0.25")}
    add_result(web, mailbox, subject="SECRET SUBJECT", body="SECRET BODY", superseded=True, **spent)
    add_result(web, mailbox, subject="SECRET SUBJECT", body="SECRET BODY", **spent)
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)


def usage_links(web) -> list[str]:
    parts = get(web, "/staff").text.split('href="')[1:]
    return [part.split('"')[0] for part in parts if part.split('"')[0].endswith("/usage")]


def test_the_dashboard_shows_the_overall_figures(web):
    with_usage(web)
    page = get(web, "/").text
    assert "Total spend" in page and "$0.5000" in page and "Spend by Staff" in page and "ui-chart__line" in page
    assert "SECRET" not in page and "style=" not in page
    assert get(web, "/?days=all").status_code == 200


def test_the_staff_table_has_a_usage_button_that_opens_the_full_page(web):
    with_usage(web)
    pages = [get(web, link).text for link in usage_links(web)]
    assert len(pages) == 2
    page = next(text for text in pages if "$0.5000" in text)
    assert "By mailbox" in page and "model-a" in page and "2,000" in page and "SECRET" not in page
    assert "No spend recorded in this period." in next(text for text in pages if "$0.5000" not in text)


def test_only_the_admin_may_look(web):
    with_usage(web)
    address = usage_links(web)[0]
    assert get(web, "/staff/nobody/usage").status_code == 404
    sign_out(web)
    assert get(web, address).status_code in (302, 303)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert get(web, address).status_code == 403
    own = get(web, "/").text  # their own figures, never the table of everybody's
    assert "Total spend" in own and "Spend by Staff" not in own
