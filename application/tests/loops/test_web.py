"""The Open loops page and what a result shows about them."""

import asyncio
from datetime import UTC, datetime

from service_kit.db import Base  # noqa: F401  (the web fixture creates the tables)
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.loops.models import OpenLoop
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_results_web import add_result, alice_with_result

SIGNALS = ('{"frustration": "strong", "frustration_quote": "fed up", "items": [{"kind": "cancellation_threat", '
           '"note": "", "quote": "we will cancel", "due": ""}]}')


def add_loop(web, mailbox, result, number=1, kind="escalation", quote="we will cancel"):
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        session.add(OpenLoop(mailbox_id=mailbox, fingerprint=f"f{number}", loop_kind=kind,
                             subtype="cancellation_threat" if kind == "escalation" else "", client="acme.com",
                             thread_key="<1@x>", message_id="<1@x>", result_id=result, quote=quote,
                             opened_at=datetime(2026, 1, number % 28 + 1, tzinfo=UTC), status="open"))
        session.commit()


def test_the_queue_shows_what_is_waiting_to_its_owner_only(web):
    mailbox, result = alice_with_result(web)
    add_loop(web, mailbox, result)
    text = get(web, "/loops").text
    assert "Threatens to cancel" in text and "we will cancel" in text and "acme.com" in text
    assert f"/results/{result}" in text and 'href="/loops"' in text
    assert "we will cancel" not in get(web, "/loops?kind=promise").text
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert "we will cancel" not in get(web, "/loops").text
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/loops").status_code == 403


def test_the_second_page_has_the_rest(web):
    mailbox, result = alice_with_result(web)
    for number in range(1, 31):
        add_loop(web, mailbox, result, number, "question", f"question number {number:02d}")
    first, second = get(web, "/loops").text, get(web, "/loops?kind=&page=2").text
    assert first.count("question number") == 25 and second.count("question number") == 5


def test_the_result_page_shows_what_needs_attention(web):
    mailbox, _ = alice_with_result(web)
    result = add_result(web, mailbox, message_id="<2@x>", signals=SIGNALS, summary="s",
                        body="I am fed up and we will cancel.")
    text = get(web, f"/results/{result}").text
    assert "Needs attention" in text and "Frustration: strong" in text and "Threatens to cancel" in text
    assert '<mark class="ui-hl__mark ui-hl__mark--signal">we will cancel</mark>' in text


def test_a_reply_we_sent_has_a_page_but_is_not_listed_or_analyzed_again(web):
    mailbox, _ = alice_with_result(web)
    reply = add_result(web, mailbox, message_id="<mine@x>", subject="Re: dates", direction="out", body="Friday.")
    text = get(web, f"/results/{reply}").text
    assert "A reply you sent" in text and "Analyze again" not in text
    assert "Re: dates" not in get(web, "/results").text
    assert "read once" in post(web, f"/results/{reply}/reanalyze", {}).text


def loop_id(web):
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        return session.query(OpenLoop).one().uuid


def test_a_loop_is_dismissed_shown_as_closed_and_can_be_undone(web):
    mailbox, result = alice_with_result(web)
    add_loop(web, mailbox, result)
    ident = loop_id(web)
    assert f"/loops/{ident}/not-real" in get(web, "/loops").text
    assert post(web, f"/loops/{ident}/not-real", {}).headers["HX-Redirect"] == "/loops"
    assert "we will cancel" not in get(web, "/loops").text
    closed = get(web, "/loops?view=closed").text
    assert "Marked not real by alice" in closed and f"/loops/{ident}/reopen" in closed
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert post(web, f"/loops/{ident}/reopen", {}).status_code == 404
    sign_out(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/loops/{ident}/reopen", {})
    assert "we will cancel" in get(web, "/loops").text
