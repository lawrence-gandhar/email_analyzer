"""The button on the Mailboxes page that looks back."""

from datetime import UTC, datetime

from app.mailboxes.models import Mailbox
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import db
from tests.pipeline.test_results_web import add_result, alice_with_result


def mailbox_with_old_mail(web, **extra):
    mailbox, _ = alice_with_result(web)
    add_result(web, mailbox, "<2@x>", "Second", received_at=datetime.now(UTC), **extra)
    return mailbox


def test_the_panel_says_how_many_emails_and_starting_queues_the_run(web, queue):
    mailbox = mailbox_with_old_mail(web)
    assert f'hx-get="/mailboxes/{mailbox}/backfill"' in get(web, "/mailboxes").text
    panel = get(web, f"/mailboxes/{mailbox}/backfill").text
    assert "2 emails" in panel and f'hx-post="/mailboxes/{mailbox}/backfill"' in panel
    reply = post(web, f"/mailboxes/{mailbox}/backfill", {})
    assert reply.status_code == 200 and "ui-run" in reply.text and "observations" in reply.text
    [(kind, run_id)] = queue.sent
    assert kind == "pipeline.track"
    stored = web.blocking_portal.call(web.app.state.run_store.meta, run_id)
    assert stored["kind"] == "backfill"
    with db(web) as session:
        assert session.query(Mailbox).one().last_run_id == run_id


def test_with_nothing_to_look_at_there_is_no_start_button(web, queue):
    mailbox, _ = alice_with_result(web)
    with db(web) as session:
        from app.pipeline.models import PipelineResult

        session.query(PipelineResult).update({"signals": '{"observations": []}'})
        session.commit()
    panel = get(web, f"/mailboxes/{mailbox}/backfill").text
    assert "Nothing to look back at" in panel and "hx-post" not in panel
    post(web, f"/mailboxes/{mailbox}/backfill", {})
    assert queue.sent == []


def test_it_needs_tracking_and_your_own_mailbox(web, queue):
    mailbox = mailbox_with_old_mail(web)
    with db(web) as session:
        session.query(Mailbox).update({"track_loops": False})
        session.commit()
    assert "/backfill" not in get(web, "/mailboxes").text
    post(web, f"/mailboxes/{mailbox}/backfill", {})
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert get(web, f"/mailboxes/{mailbox}/backfill").status_code == 404
    assert post(web, f"/mailboxes/{mailbox}/backfill", {}).status_code == 404
    assert queue.sent == []
