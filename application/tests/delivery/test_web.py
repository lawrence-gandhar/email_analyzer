"""The delivery pages: Staff see their own mail, Management every mailbox that is not private, and that is logged."""

from datetime import UTC, datetime, timedelta

import pytest

from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import store
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


def ago(days):
    return NOW - timedelta(days=days)


def mail(web, mailbox, ident, days, direction="in", thread="", client="acme.com"):
    store(web, MailMessage(mailbox_id=mailbox, message_id=ident, thread_key=thread or ident, direction=direction,
                           client=client, sent_at=ago(days)))


@pytest.fixture
def world(web):
    """alice has an unanswered mail, a slow reply, a chased conversation and promises; bob has one unanswered mail."""
    boxes = three_mailboxes(web)
    alice, bob = boxes["alice"], boxes["bob"]
    mail(web, alice, "<u1>", 5)
    mail(web, alice, "<s1>", 20, thread="slow")
    mail(web, alice, "<s2>", 15, "out", "slow")
    mail(web, alice, "<f1>", 12, thread="chased")
    mail(web, alice, "<f2>", 11, thread="chased")
    mail(web, alice, "<f3>", 10.9, "out", "chased")
    mail(web, bob, "<b0>", 40, "out", "old", "bolt.com")
    mail(web, bob, "<b1>", 4, client="bolt.com")
    result = add_result(web, alice, "<u1>", "Where is my report", body="send it")

    def loop(kind, quote, thread, **values):
        return OpenLoop(mailbox_id=alice, fingerprint=quote, loop_kind=kind, client="acme.com", thread_key=thread,
                        message_id=thread, result_id=result, quote=quote, opened_at=ago(12), **values)

    def expects(quote, thread):
        mail(web, alice, quote, 14, thread=thread)
        return Observation(mailbox_id=alice, fingerprint=quote, message_id=quote, result_id=result, client="acme.com",
                           kind="expectation", quote=quote, observed_at=ago(14))

    store(web, expects("weekly updates please", "no-promise"), expects("fix within two days", "late"),
          expects("send the documents", "overdue"),
          loop("promise", "we fix it by then", "late", due=ago(9).date().isoformat(), status="done",
               closed_reason="manual", closed_at=ago(6)),
          loop("promise", "documents coming", "overdue", due=ago(3).date().isoformat(), note="Send the handover pack"),
          loop("promise", "minutes to follow", "slow", status="done", closed_reason="replied", closed_at=ago(15)),
          loop("escalation", "this is unacceptable", "slow", subtype="formal_complaint", status="done",
               closed_reason="replied", closed_at=ago(15)))
    return boxes, result


def staff(web, name="alice"):
    sign_in(web, name, STAFF_PASSWORD)


def view(web, name, base="/delivery"):
    return get(web, f"{base}?view={name}").text


def test_staff_see_their_own_late_and_unanswered_mail(web, world):
    _, result = world
    staff(web)
    page = view(web, "unanswered")
    assert "acme.com" in page and "bolt.com" not in page
    assert f'href="/results/{result}"' in page and "Where is my report" in page
    assert "5 days" in view(web, "delayed")
    assert "2 messages" in view(web, "repeated")
    assert get(web, "/delivery").status_code == 200 and 'href="/delivery"' in get(web, "/").text


def test_staff_see_how_promises_and_asks_stand(web, world):
    staff(web)
    page = view(web, "promises")
    for part in ("Overdue", "documents coming", "Fulfilled", "Unconfirmed", "minutes to follow", "Mark fulfilled"):
        assert part in page, part
    assert "Send the handover pack" in page and "Send the handover pack" in view(web, "unowned")
    page = view(web, "asks")
    assert "this is unacceptable" in page and "Replied, not confirmed" in page
    page = view(web, "unowned")
    assert "documents coming" in page and "Ownership gap" not in view(web, "unanswered")


def test_expectations_stand_beside_what_was_promised(web, world):
    staff(web)
    page = view(web, "gaps")
    rows = {line.split("</tr>")[0] for line in page.split("<tr>")[1:]}
    level = {quote: next(row for row in rows if quote in row)
             for quote in ("weekly updates please", "fix within two days", "send the documents")}
    assert ">High<" in level["weekly updates please"] and "Nothing promised" in level["weekly updates please"]
    assert ">Medium<" in level["fix within two days"] and "we fix it by then" in level["fix within two days"]
    assert ">High<" in level["send the documents"] and "Overdue" in level["send the documents"]


def test_marking_fulfilled_returns_to_the_list(web, world):
    staff(web)
    page = view(web, "promises")
    path = page.split('hx-post="/loops/')[1].split('"')[0]
    reply = post(web, f"/loops/{path}", {})
    assert reply.headers["hx-redirect"] == "/delivery?view=promises"
    assert "Unconfirmed" not in view(web, "promises")


def test_a_mailbox_without_sent_mail_says_it_cannot_be_judged(web, world):
    boxes, _ = world
    mail(web, boxes["mia"], "<c1>", 3, client="cyan.com")
    staff(web, "mia")
    page = view(web, "unanswered")
    assert "Not enough to judge 1 mailbox" in page and "cyan.com" not in page


def test_management_reads_across_mailboxes_and_each_view_is_logged(web, world):
    _, result = world
    staff(web, "mia")
    page = view(web, "unanswered", "/insights/delivery")
    assert "acme.com" in page and "bolt.com" in page and f'href="/insights/email/{result}"' in page
    assert "recorded in the audit log" in page
    assert "Mark fulfilled" not in view(web, "promises", "/insights/delivery")
    assert 'href="/insights/delivery"' in get(web, "/").text
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "Viewed the delivery lists" in get(web, "/audit").text


@pytest.mark.parametrize("who", ["alice", "admin"])
def test_only_management_may_see_across_mailboxes(web, world, who):
    sign_in(web, who, ADMIN_PASSWORD if who == "admin" else STAFF_PASSWORD)
    assert get(web, "/insights/delivery").status_code == 403
