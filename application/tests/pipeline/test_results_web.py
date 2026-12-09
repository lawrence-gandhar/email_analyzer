"""The Staff pages: Run now and the results list, scoped to the owner."""

import asyncio
import re

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.pipeline.models import PipelineResult
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff


def add_result(web, mailbox, message_id="<1@x>", subject="Refund please") -> str:
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        row = PipelineResult(mailbox_id=mailbox, message_id=message_id, subject=subject, sender="bob@example.com",
                             sentiment_label="negative", sentiment_score=-0.5, category="billing", confidence=0.8,
                             status="done", failure_code="")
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
