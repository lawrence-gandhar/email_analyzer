"""The Staff pages: Run now and the results list, scoped to the owner."""

import asyncio
import re
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.pipeline.models import PipelineResult
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff


def add_result(web, mailbox, message_id="<1@x>", subject="Refund please", **extra) -> str:
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        row = PipelineResult(mailbox_id=mailbox, message_id=message_id, subject=subject, sender="bob@example.com",
                             sentiment_label="negative", sentiment_score=-0.5, category="billing", confidence=0.8,
                             status="done", failure_code="", **extra)
        session.add(row)
        session.commit()
        return row.uuid


def alice_with_result(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    return ident, add_result(web, ident)


def test_results_scoped_to_owner(web):
    mailbox, result = alice_with_result(web)
    assert "Refund please" in get(web, "/results").text and get(web, f"/results/{result}").status_code == 200
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert "Refund please" not in get(web, "/results").text
    assert get(web, f"/results/{result}").status_code == 404
    assert post(web, f"/mailboxes/{mailbox}/run", {}).status_code == 404
    assert get(web, f"/mailboxes/{mailbox}/run-status").status_code == 404


def test_run_now_enqueues_job(web, queue):
    mailbox, _ = alice_with_result(web)
    reply = post(web, f"/mailboxes/{mailbox}/run", {})
    assert reply.status_code == 200 and "ui-run" in reply.text
    [(kind, run_id)] = queue.sent
    assert kind == "pipeline.track" and run_id in reply.text


def test_results_show_badges_and_the_admin_is_refused(web):
    alice_with_result(web)
    page = get(web, "/results").text
    assert "negative" in page and "billing" in page
    sign_out(web)
    from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/results").status_code == 403


def test_the_result_page_shows_the_summary_and_highlights_what_supports_the_answers(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    result = add_result(web, ident, summary="Bob wants his money back.", sentiment_reason="He is angry.",
                        category_reason="It is about an invoice.",
                        body="Hi <b>team</b>,\nI am furious about the invoice.\nRefund me.",
                        sentiment_evidence='["I am furious"]', category_evidence='["the invoice", "made up"]')
    text = get(web, f"/results/{result}").text
    assert "Bob wants his money back." in text and "He is angry." in text and "It is about an invoice." in text
    assert '<mark class="ui-hl__mark ui-hl__mark--sentiment">I am furious</mark>' in text
    assert '<mark class="ui-hl__mark ui-hl__mark--category">the invoice</mark>' in text
    assert "&lt;b&gt;team&lt;/b&gt;" in text and "<b>team</b>" not in text  # the email's own HTML is shown as text
    assert "Not found in the email" in text and "made up" in text


def test_the_earlier_messages_of_a_thread_are_kept_out_of_view_but_not_hidden(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    result = add_result(web, mailbox_id(web), body="I will pay.", summary="s", quoted="Please pay <i>now</i>.")
    text = get(web, f"/results/{result}").text
    assert "Earlier messages in this thread" in text and "Please pay &lt;i&gt;now&lt;/i&gt;." in text
    assert "<i>now</i>" not in text
    plain = add_result(web, mailbox_id(web), message_id="<2@x>", body="No history.", summary="s")
    assert "Earlier messages in this thread" not in get(web, f"/results/{plain}").text


def test_an_older_result_without_a_stored_text_says_to_analyze_again(web):
    _, result = alice_with_result(web)
    text = get(web, f"/results/{result}").text
    assert "analyzed before summaries" in text and "ui-hl__text" not in text
    assert f"/results/{result}/reanalyze" in text


def test_a_damaged_stored_quote_list_does_not_break_the_page(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    result = add_result(web, mailbox_id(web), body="some text", summary="s", sentiment_evidence="not json",
                        category_evidence='{"a": 1}')
    assert get(web, f"/results/{result}").status_code == 200


def test_the_results_list_refreshes_itself_when_a_run_ends(web):
    alice_with_result(web)
    text = get(web, "/results").text
    assert 'id="result-list"' in text and 'hx-trigger="refresh-list from:body"' in text and 'hx-get="/results"' in text
    assert 'hx-disinherit="*"' in text  # the buttons inside must not inherit hx-select/hx-swap, or the side panel loads empty


def two_analyses(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    mailbox = mailbox_id(web)
    old = add_result(web, mailbox, superseded=True, model="model-a", input_tokens=300, output_tokens=60,
                     cost=Decimal("0.0012"), prompts='{"tasks": {"summary": {"label": "System v1"}}}')
    new = add_result(web, mailbox, model="model-b", input_tokens=500, output_tokens=60,
                     prompts='{"tasks": {"summary": {"label": "Mailbox v1"}}}')
    return mailbox, old, new


def test_the_list_shows_the_current_analysis_and_the_page_shows_the_history(web):
    _, old, new = two_analyses(web)
    listing = get(web, "/results").text
    assert f"/results/{new}" in listing and f"/results/{old}" not in listing
    page = get(web, f"/results/{new}").text
    assert "History" in page and f"/results/{old}/compare?with={new}" in page and "Mailbox v1" in page
    earlier = get(web, f"/results/{old}").text
    assert "earlier analysis" in earlier and "$0.0012" in earlier


def test_two_analyses_are_compared_and_what_differs_is_marked(web):
    _, old, new = two_analyses(web)
    page = get(web, f"/results/{new}/compare?with={old}").text
    assert "model-a" in page and "model-b" in page and "System v1" in page and "Mailbox v1" in page
    assert "Differs" in page


def test_only_ones_own_analyses_of_the_same_email_can_be_compared(web):
    mailbox, old, new = two_analyses(web)
    other = add_result(web, mailbox, message_id="<2@x>")
    assert get(web, f"/results/{new}/compare?with={other}").status_code == 404
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert get(web, f"/results/{new}/compare?with={old}").status_code == 404


def test_the_admin_sets_a_price_per_million_tokens(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    form = {"llm_url": "", "llm_key": "", "llm_model": "m", "max_concurrency": "2", "categories": "support"}
    assert post(web, "/settings", form | {"price_input": "0.15", "price_output": "0.60"}).status_code == 204
    page = get(web, "/settings").text
    assert "Price per 1 million input tokens" in page and "0.15" in page
    assert "Enter a price of 0 or more" in post(web, "/settings", form | {"price_input": "-1"}).text


def alice_with_both(web):
    mailbox, _ = alice_with_result(web)  # received: "Refund please"
    add_result(web, mailbox, "<2@x>", "Our refund offer", direction="out")
    return mailbox


def test_results_list_sent_mail_marked_as_sent(web):
    alice_with_both(web)
    page = get(web, "/results").text
    assert "Refund please" in page and "Our refund offer" in page
    assert page.count("Sent · bob@example.com") == 1 and ">Date<" in page


def test_results_can_show_received_or_sent_only(web):
    alice_with_both(web)
    sent, received = get(web, "/results?show=out").text, get(web, "/results?show=in").text
    assert "Our refund offer" in sent and "Refund please" not in sent
    assert "Refund please" in received and "Our refund offer" not in received
    assert 'href="/results?show=out"' in sent
    assert "Our refund offer" in get(web, "/results?show=anything").text


def test_paging_keeps_what_is_shown(web):
    mailbox, _ = alice_with_result(web)
    for number in range(30):
        add_result(web, mailbox, f"<s{number}@x>", f"Offer {number}", direction="out")
    assert "show=out&amp;page=2" in get(web, "/results?show=out").text


def test_another_persons_sent_results_are_not_listed(web):
    alice_with_both(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert "Our refund offer" not in get(web, "/results?show=out").text
