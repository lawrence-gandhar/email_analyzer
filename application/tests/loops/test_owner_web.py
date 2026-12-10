"""Naming who looks after a waiting item, and confirming a promise that a reply only left unconfirmed."""

from datetime import UTC, datetime

from sqlalchemy import select, update

from app.loops.models import OpenLoop
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.loops.test_web import add_loop
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import db
from tests.pipeline.test_results_web import alice_with_result


def only_loop(web) -> OpenLoop:
    with db(web) as session:
        return session.scalar(select(OpenLoop))


def waiting(web):
    mailbox, result = alice_with_result(web)
    add_loop(web, mailbox, result, kind="promise", quote="the report by Friday")
    return only_loop(web).uuid


def test_the_mailbox_owner_names_any_staff_user_and_it_is_logged(web):
    loop = waiting(web)
    page = get(web, "/loops").text
    assert 'name="owner"' in page and f'hx-post="/loops/{loop}/assign"' in page and ">Bob" in page
    assert "Ownership gap" in page
    assert post(web, f"/loops/{loop}/assign", {"owner": "bob"}).status_code == 204
    assert only_loop(web).owner == "bob"
    assert "Ownership gap" not in get(web, "/loops").text
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    log = get(web, "/audit").text
    assert "Named the owner of a waiting item" in log


def test_a_name_that_is_not_an_active_staff_user_is_refused(web):
    loop = waiting(web)
    assert post(web, f"/loops/{loop}/assign", {"owner": "nobody"}).status_code == 404
    assert only_loop(web).owner == ""


def test_another_person_cannot_name_an_owner(web):
    loop = waiting(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert post(web, f"/loops/{loop}/assign", {"owner": "bob"}).status_code == 404
    assert only_loop(web).owner == ""


def test_a_promise_closed_by_our_reply_is_unconfirmed_until_marked_fulfilled(web):
    loop = waiting(web)
    with db(web) as session:
        session.execute(update(OpenLoop).values(status="done", closed_reason="replied", closed_at=datetime.now(UTC)))
        session.commit()
    page = get(web, "/loops?view=closed").text
    assert "Unconfirmed" in page and "Mark fulfilled" in page
    assert post(web, f"/loops/{loop}/done", {}).status_code == 204
    assert only_loop(web).closed_reason == "manual"
    page = get(web, "/loops?view=closed").text
    assert "Fulfilled" in page and "Mark fulfilled" not in page
