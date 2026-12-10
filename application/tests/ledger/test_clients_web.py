"""The Clients page and the Staff dashboard tiles."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.ledger.models import MailMessage
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_results_web import alice_with_result


def add_history(web, mailbox, newest=30, count=8):
    now = datetime.now(UTC)
    with Session(create_engine(web.db_url.replace("+aiosqlite", ""))) as session:
        for n in range(count):
            for direction in ("in", "out"):
                session.add(MailMessage(mailbox_id=mailbox, message_id=f"<{direction}{n}>", thread_key=f"<{n}>",
                                        direction=direction, client="acme.com",
                                        sent_at=now - timedelta(days=newest + 7 * n)))
        session.commit()


def test_a_quiet_client_is_shown_to_its_owner_only(web):
    mailbox, _ = alice_with_result(web)
    add_history(web, mailbox)
    page = get(web, "/clients").text
    assert "acme.com" in page and "Gone quiet" in page and "30 days ago" in page
    home = get(web, "/").text
    assert "Clients gone quiet" in home and 'href="/clients"' in home
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert "acme.com" not in get(web, "/clients").text
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/clients").status_code == 403
    assert "Clients gone quiet" not in get(web, "/").text
