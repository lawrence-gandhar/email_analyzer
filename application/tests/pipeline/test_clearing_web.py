"""Deleting results takes everything stored about those emails with it, and never goes near the mail server."""

import json
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.actions.models import Action
from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.observations.models import Observation
from app.pipeline.models import ClearedUsage, PipelineResult
from app.runs.models import PipelineRun
from app.runstate import RUNNING
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff
from tests.pipeline.test_results_web import add_result, alice_with_result

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def db(web) -> Session:
    return Session(create_engine(web.db_url.replace("+aiosqlite", "")), expire_on_commit=False)


def store(web, *rows) -> None:
    with db(web) as session:
        session.add_all(rows)
        session.commit()


def all_of(web, model) -> list:
    with db(web) as session:
        return list(session.scalars(select(model)))


def count(web, model) -> int:
    with db(web) as session:
        return session.scalar(select(func.count()).select_from(model))


def ledger(mailbox, message_id, thread, direction="in") -> MailMessage:
    return MailMessage(mailbox_id=mailbox, message_id=message_id, thread_key=thread, direction=direction,
                       client="example.com", sent_at=NOW)


def loop(mailbox, message_id, result_id) -> OpenLoop:
    return OpenLoop(mailbox_id=mailbox, fingerprint=message_id + result_id, loop_kind="question", client="example.com",
                    thread_key=message_id, message_id=message_id, result_id=result_id, quote="where is it?",
                    opened_at=NOW)


def observation(mailbox, message_id, result_id) -> Observation:
    return Observation(mailbox_id=mailbox, fingerprint=message_id + result_id, kind="budget", client="example.com",
                       message_id=message_id, result_id=result_id, quote="40k", observed_at=NOW)


def saved_run(mailbox, run_id, subjects=(), kind="mailbox", target="") -> PipelineRun:
    log = [{"seq": n, "node": "read", "item": subject, "text": ""} for n, subject in enumerate(subjects, 1)]
    return PipelineRun(uuid=run_id, owner_username="alice", mailbox_id=mailbox, status="done", kind=kind,
                       target=target, started_at=NOW, finished_at=NOW, log=json.dumps(log))


def two_emails(web):
    """Two analyzed emails from one run, each with a loop, an observation and a ledger line."""
    mailbox, first = alice_with_result(web)
    with db(web) as session:
        row = session.scalar(select(PipelineResult).where(PipelineResult.uuid == first))
        row.run_id, row.cost, row.input_tokens, row.output_tokens = "run1", Decimal("0.5"), 100, 20
        session.commit()
    second = add_result(web, mailbox, "<2@x>", "Keep me", run_id="run1", cost=Decimal("0.25"))
    store(web, ledger(mailbox, "<1@x>", "<1@x>"), ledger(mailbox, "<2@x>", "<2@x>"),
          loop(mailbox, "<1@x>", first), loop(mailbox, "<2@x>", second),
          observation(mailbox, "<1@x>", first), observation(mailbox, "<2@x>", second),
          saved_run(mailbox, "run1", ["Refund please", "Keep me"]))
    return mailbox, first, second


def test_delete_one_removes_everything_about_that_email_only(web):
    mailbox, first, second = two_emails(web)
    older = add_result(web, mailbox, superseded=True)
    store(web, saved_run(mailbox, "again", ["Refund please"], kind="email", target="<1@x>"))
    reply = post(web, f"/results/{first}/delete", {})
    assert reply.headers["hx-redirect"] == "/results"
    assert [r.uuid for r in all_of(web, PipelineResult)] == [second] and older != second
    assert [x.message_id for x in all_of(web, OpenLoop)] == ["<2@x>"]
    assert [x.message_id for x in all_of(web, Observation)] == ["<2@x>"]
    assert [x.message_id for x in all_of(web, MailMessage)] == ["<2@x>"]
    [run] = all_of(web, PipelineRun)
    assert run.uuid == "run1" and "Refund please" not in run.log and "Keep me" in run.log
    assert "Refund please" not in get(web, "/results").text


def test_usage_totals_do_not_change(web):
    _, first, _ = two_emails(web)
    report = web.app.state.analytics_service.report
    before = web.blocking_portal.call(report, None).totals
    post(web, f"/results/{first}/delete", {})
    assert web.blocking_portal.call(report, None).totals == before
    assert count(web, ClearedUsage) == 1


def test_delete_selected_and_the_run_goes_with_its_last_result(web):
    _, first, second = two_emails(web)
    web.post("/results/delete", data={"ids": [first, second], "_csrf_token": web.cookies.get("app_csrftoken")},
             follow_redirects=False)
    for model in (PipelineResult, OpenLoop, Observation, MailMessage, PipelineRun):
        assert count(web, model) == 0, model


def test_clear_all(web, redis):
    mailbox, _, _ = two_emails(web)
    store(web, saved_run(mailbox, "empty-run"))
    web.blocking_portal.call(lambda: web.app.state.run_store.create(
        owner="alice", mailbox_id=mailbox, mailbox_name="Support", kind="mailbox", run_id="crashed"))
    assert post(web, "/results/clear", {}).status_code == 204
    for model in (PipelineResult, OpenLoop, Observation, MailMessage, PipelineRun):
        assert count(web, model) == 0, model
    assert not redis.hashes and not redis.streams


def test_our_reply_goes_with_the_last_email_of_its_thread(web):
    mailbox, first = alice_with_result(web)
    reply = add_result(web, mailbox, "<out@x>", "Re: Refund please", direction="out")
    store(web, ledger(mailbox, "<1@x>", "<1@x>"), ledger(mailbox, "<out@x>", "<1@x>", "out"),
          loop(mailbox, "<out@x>", reply))
    post(web, f"/results/{first}/delete", {})
    for model in (PipelineResult, OpenLoop, Observation, MailMessage):
        assert count(web, model) == 0, model


def test_our_reply_stays_while_the_thread_has_another_email(web):
    mailbox, first = alice_with_result(web)
    add_result(web, mailbox, "<2@x>", "Second")
    add_result(web, mailbox, "<out@x>", "Re: Refund please", direction="out")
    store(web, ledger(mailbox, "<1@x>", "<1@x>"), ledger(mailbox, "<2@x>", "<1@x>"),
          ledger(mailbox, "<out@x>", "<1@x>", "out"))
    post(web, f"/results/{first}/delete", {})
    assert {r.message_id for r in all_of(web, PipelineResult)} == {"<2@x>", "<out@x>"}


def test_another_persons_result_deletes_nothing(web):
    _, theirs = alice_with_result(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert post(web, f"/results/{theirs}/delete", {}).status_code == 404
    assert post(web, "/results/delete", {"ids": theirs}).status_code == 404
    assert post(web, "/results/clear", {}).status_code == 204  # bob's own, which is nothing
    assert count(web, PipelineResult) == 1


def test_the_admin_cannot_delete(web):
    _, result = alice_with_result(web)
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    for path in (f"/results/{result}/delete", "/results/delete", "/results/clear"):
        assert post(web, path, {}).status_code == 403
    assert count(web, PipelineResult) == 1


def test_nothing_is_deleted_while_a_run_is_going(web):
    mailbox, result = alice_with_result(web)
    with db(web) as session:
        row = session.scalar(select(Mailbox).where(Mailbox.uuid == mailbox))
        row.last_status, row.last_run_at = RUNNING, datetime.now(UTC)
        session.commit()
    for path in (f"/results/{result}/delete", "/results/clear"):
        assert post(web, path, {}).headers["hx-reswap"] == "none"
    assert count(web, PipelineResult) == 1
    assert "disabled" in get(web, "/results").text


def test_deleting_never_opens_the_mailbox(web, providers):
    _, result = alice_with_result(web)
    web.app.state.mailbox_service._provider = None  # any use of a provider would now fail
    assert post(web, f"/results/{result}/delete", {}).status_code == 204


def test_results_page_offers_the_ways_to_delete(web):
    _, result = alice_with_result(web)
    text = get(web, "/results").text
    assert f"/results/{result}/delete" in text and "/results/clear" in text and 'name="ids"' in text
    assert f"/results/{result}/delete" in get(web, f"/results/{result}").text


def test_deleting_emails_takes_their_words_out_of_the_actions(web):
    mailbox, first, second = two_emails(web)
    results = {"<1@x>": first, "<2@x>": second}

    def action(rule, *messages):
        quotes = [{"result_id": results[m], "message_id": m, "quote": f"said {m}", "date": NOW.isoformat()}
                  for m in messages]
        return Action(mailbox_id=mailbox, client="example.com", rule=rule, status="open", reason="Counted.",
                      evidence=json.dumps(quotes), evidence_at=NOW)

    store(web, action("engagement", "<1@x>"), action("root_cause", "<1@x>", "<2@x>"))
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, f"/results/{first}/delete", {}).status_code == 204
    [kept] = all_of(web, Action)
    assert kept.rule == "root_cause" and "<1@x>" not in kept.evidence and "<2@x>" in kept.evidence
    assert kept.reason == "Some of the emails behind this were deleted."  # it may have repeated their words


def test_deleting_the_last_email_of_a_contact_removes_what_was_recorded_about_them(web):
    mailbox, first, _ = two_emails(web)
    with db(web) as session:
        by_id = {row.message_id: row for row in session.scalars(select(MailMessage))}
        by_id["<1@x>"].contact = "gone@example.com"
        by_id["<2@x>"].contact, by_id["<2@x>"].recipients = "stays@example.com", "copied@example.com"
        session.commit()
    store(web, *(Contact(client="example.com", address=address, role="technical")
                 for address in ("gone@example.com", "stays@example.com", "copied@example.com")))
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, f"/results/{first}/delete", {}).status_code == 204
    assert sorted(row.address for row in all_of(web, Contact)) == ["copied@example.com", "stays@example.com"]


def read_up_to(web, mailbox, last_uid=40, **uids):
    """The mailbox as after a run: its bookmark and ledger cursors, with the number of each email in `uids`."""
    cursor = {"validity": "7", "people": "done", "low": 1, "high": last_uid}
    with db(web) as session:
        box = session.scalar(select(Mailbox).where(Mailbox.uuid == mailbox))
        box.last_uid, box.ledger_state = last_uid, json.dumps({"inbox": cursor, "sent": cursor})
        for result, uid in uids.items():
            session.scalar(select(PipelineResult).where(PipelineResult.uuid == result)).uid = uid
        session.commit()


def bookmarks(web, mailbox):
    box = next(row for row in all_of(web, Mailbox) if row.uuid == mailbox)
    return box.last_uid, json.loads(box.ledger_state)


def test_deleted_emails_are_behind_the_bookmark_no_longer(web):
    mailbox, first, second = two_emails(web)
    read_up_to(web, mailbox, **{first: 12, second: 30})
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/results/{second}/delete", {})
    last_uid, ledger_state = bookmarks(web, mailbox)
    assert last_uid == 29
    assert ledger_state["inbox"] == {"validity": "7", "people": "done"}  # its lines are read again
    assert ledger_state["sent"]["high"] == 40


def test_clearing_all_reads_from_the_earliest_email_that_was_read(web):
    mailbox, first, second = two_emails(web)
    read_up_to(web, mailbox, **{first: 12, second: 30})
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/results/clear", {})
    last_uid, ledger_state = bookmarks(web, mailbox)
    assert last_uid == 11
    assert ledger_state["sent"] == {"validity": "7", "people": "done"}


def test_a_deleted_reply_is_checked_for_promises_again(web):
    mailbox, first, second = two_emails(web)
    with db(web) as session:
        session.scalar(select(PipelineResult).where(PipelineResult.uuid == second)).direction = "out"
        session.commit()
    read_up_to(web, mailbox, **{second: 8})
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/results/{second}/delete", {})
    last_uid, ledger_state = bookmarks(web, mailbox)
    assert last_uid == 40 and (ledger_state["sent"]["low"], ledger_state["sent"]["high"]) == (7, 7)


def test_emails_read_before_their_numbers_were_kept_start_the_mailbox_over(web):
    mailbox, first, _ = two_emails(web)
    read_up_to(web, mailbox)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/results/{first}/delete", {})
    assert bookmarks(web, mailbox)[0] is None


def test_clearing_with_nothing_stored_still_starts_the_mailbox_over(web):
    mailbox, first, second = two_emails(web)
    with db(web) as session:
        for row in session.scalars(select(PipelineResult)):
            session.delete(row)
        session.commit()
    read_up_to(web, mailbox)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/results/clear", {})
    assert bookmarks(web, mailbox)[0] is None


def test_a_deleted_sent_result_is_read_again(web):
    mailbox, first, second = two_emails(web)
    with db(web) as session:
        session.scalar(select(PipelineResult).where(PipelineResult.uuid == second)).direction = "out"
        session.scalar(select(Mailbox).where(Mailbox.uuid == mailbox)).last_sent_uid = 40
        session.commit()
    read_up_to(web, mailbox, **{first: 12, second: 8})
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/results/{second}/delete", {})
    box = next(row for row in all_of(web, Mailbox) if row.uuid == mailbox)
    assert (box.last_uid, box.last_sent_uid) == (40, 7)
    post(web, "/results/clear", {})
    box = next(row for row in all_of(web, Mailbox) if row.uuid == mailbox)
    assert box.last_sent_uid is None
