"""The Staff dashboard shows the whole picture of the person's own mail, and nobody else's."""

from tests.conftest import STAFF_PASSWORD, get, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import ledger, store
from tests.pipeline.test_results_web import alice_with_result

SECTIONS = ("Emails processed", "Total spend", "Sentiment of processed emails", "Categories of processed emails",
            "By mailbox", "By model", "Tokens by task", "Client feeling by month", "Messages by month",
            "Clients to watch", "Open escalations")
LEFT_OUT = "no entry in your client history"


def test_staff_see_analysis_usage_and_client_sections(web):
    alice_with_result(web)
    page = get(web, "/").text
    for section in SECTIONS:
        assert section in page, section
    assert "Support inbox" in page and "Negative" in page and "Billing" in page
    assert "Open loops" in page and "Pending replies" in page  # the tiles stay


def test_the_period_can_be_chosen(web):
    alice_with_result(web)
    page = get(web, "/?days=7").text
    assert 'class="nav-link active" href="/?days=7"' in page


def test_mail_left_out_of_the_client_figures_is_said_to_be(web):
    mailbox, _ = alice_with_result(web)
    assert "1 analyzed email has " + LEFT_OUT in get(web, "/").text
    store(web, ledger(mailbox, "<1@x>", "<1@x>"))
    assert LEFT_OUT not in get(web, "/").text


def test_nobody_sees_another_persons_figures(web):
    alice_with_result(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    page = get(web, "/").text
    assert "Support inbox" not in page and "Billing" not in page and LEFT_OUT not in page


def test_the_charts_and_client_lists_sit_two_to_a_row(web):
    alice_with_result(web)
    page = get(web, "/").text
    rows = page.split('<div class="ui-pair">')[1:]
    assert len(rows) == 4
    for row, titles in zip(rows, (("Client feeling by month", "Messages by month"),
                                  ("Clients to watch", "Open escalations"),
                                  ("Spend per day", "Emails processed per day"),
                                  ("Sentiment of processed emails", "Categories of processed emails"))):
        first, second = (row.index(title) for title in titles)
        assert first < second


def test_the_usage_totals_sit_above_the_clients(web):
    alice_with_result(web)
    page = get(web, "/").text
    clients = page.index("Your clients")
    for total in ("30 days", "Emails processed", "Total spend", "Spend per email"):
        assert page.index(total) < clients
    assert clients < page.index("Spend per day")
