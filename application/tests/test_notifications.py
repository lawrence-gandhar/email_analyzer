"""The notification bell and the paused Run button."""

import re
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.mailboxes.models import Mailbox
from app.notifications.models import Notification
from app.runstate import QUEUED, RUNNING, in_progress
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff


def store(web, username, title="Run finished: Support inbox", read=False):
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        session.add(Notification(owner_username=username, title=title, body="Read 2 new emails.", is_read=read))
        session.commit()


def set_status(web, status):
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        row = session.query(Mailbox).one()
        row.last_status, row.last_run_at = status, datetime.now(UTC)
        session.commit()


def test_in_progress_ignores_a_status_left_by_a_lost_job():
    assert in_progress(RUNNING, datetime.now(UTC)) and in_progress(QUEUED, datetime.now(UTC))
    assert not in_progress("Read 1 new email", datetime.now(UTC))
    assert not in_progress(RUNNING, datetime(2020, 1, 1, tzinfo=UTC)) and not in_progress(RUNNING, None)


def test_the_bell_counts_lists_and_marks_read(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert 'hx-get="/notifications/count"' in web.get("/").text
    store(web, "alice")
    store(web, "alice", "Older", read=True)
    store(web, "bob", "Bob only")
    assert ">1</span>" in get(web, "/notifications/count").text
    menu = get(web, "/notifications").text
    assert "Run finished: Support inbox" in menu and "Bob only" not in menu and "Mark all read" in menu
    after = post(web, "/notifications/read", {}).text
    assert "Mark all read" not in after and "d-none" in after and "ui-bell__item--unread" not in after


def test_the_bell_is_for_staff_only(web):
    assert "/notifications/count" not in sign_in(web, "admin", "correct-horse-battery").text
    assert get(web, "/notifications").status_code in (401, 403)


def test_run_now_turns_the_button_to_pause_until_the_run_ends(web, queue):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    assert "la-pause" not in web.get("/mailboxes").text
    reply = post(web, f"/mailboxes/{ident}/run", {})
    assert reply.status_code == 200 and reply.headers["HX-Trigger"] == "refresh-list"
    page = web.get("/mailboxes").text
    assert "la-pause" in page and "every 4s" in page and f"/mailboxes/{ident}/run" not in page
    again = post(web, f"/mailboxes/{ident}/run", {})  # already going: the same run is shown, not a second one
    assert again.status_code == 200 and "ui-run" in again.text and len(queue.sent) == 1
    set_status(web, "Read 1 new email: 1 analyzed, 0 failed, 0 already known.")
    page = web.get("/mailboxes").text
    assert "la-pause" not in page and "every 4s" not in page


def store_failure(web, username, title="Run finished with problems: Support inbox", link="/results?run=" + "a" * 32):
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        session.add(Notification(owner_username=username, title=title, body="Category failed for 3 emails.",
                                 tone="danger", link=link))
        session.commit()


def test_a_new_failure_pops_up_once_and_leads_to_its_run(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    store_failure(web, "alice", "Before this visit")
    assert "ui-toast" not in get(web, "/notifications/count").text  # the first look only notes where we are
    store_failure(web, "alice")
    store_failure(web, "bob", "Bob only")
    store(web, "alice", "All fine")
    shown = get(web, "/notifications/count").text
    assert shown.count("ui-toast--danger") == 1 and "Run finished with problems: Support inbox" in shown
    assert f'href="/results?run={"a" * 32}"' in shown and "Bob only" not in shown
    assert "ui-toast" not in get(web, "/notifications/count").text
    assert f'href="/results?run={"a" * 32}"' in get(web, "/notifications").text


def test_results_opens_the_run_it_is_asked_for(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert f'hx-get="/runs/{"a" * 32}" hx-trigger="load"' in web.get(f"/results?run={'a' * 32}").text
    assert "/runs/" not in web.get("/results?run=../mailboxes").text
