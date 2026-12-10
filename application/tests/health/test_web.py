"""The client pages: Staff see their own mail, Management every mailbox that is not private, and that is logged."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from app.pipeline.models import PipelineResult
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import db, store
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


def ago(days):
    return NOW - timedelta(days=days)


def mail(web, mailbox, ident, days, client="acme.com", direction="in", thread=""):
    store(web, MailMessage(mailbox_id=mailbox, message_id=ident, thread_key=thread or ident, direction=direction,
                           client=client, sent_at=ago(days)))


def analyzed(web, mailbox, ident, days, score, quote, client="acme.com"):
    mail(web, mailbox, ident, days, client)
    result = add_result(web, mailbox, ident, f"subject {ident}", sentiment_evidence=f'["{quote}"]', body=quote)
    with db(web) as session:
        session.execute(update(PipelineResult).where(PipelineResult.uuid == result).values(sentiment_score=score))
        session.commit()
    return result


@pytest.fixture
def world(web):
    """acme.com writes to alice, with enough history for a score; bolt.com writes to bob."""
    boxes = three_mailboxes(web)
    alice, bob = boxes["alice"], boxes["bob"]
    mail(web, alice, "<old>", 150)
    for number in range(20):
        mail(web, alice, f"<p{number}>", 35 + number * 4)
    for number in range(6):
        mail(web, alice, f"<q{number}>", 3 + number * 4, thread=f"<t{number}>")
        mail(web, alice, f"<a{number}>", 2.8 + number * 4, direction="out", thread=f"<t{number}>")
    results = [analyzed(web, alice, "<e1>", 24, 0.8, "great deployment"),
               analyzed(web, alice, "<e2>", 17, -0.2, "still waiting"),
               analyzed(web, alice, "<e3>", 10, -0.6, "third follow up"),
               analyzed(web, alice, "<e4>", 3, -0.5, "discuss the engagement")]
    seen = lambda kind, quote, result: Observation(  # noqa: E731
        mailbox_id=alice, fingerprint=kind, message_id="<e1>", result_id=result, client="acme.com", kind=kind,
        quote=quote, observed_at=ago(5))
    loop = lambda kind, subtype, quote: OpenLoop(  # noqa: E731
        mailbox_id=alice, fingerprint=quote, loop_kind=kind, subtype=subtype, client="acme.com", thread_key="<e4>",
        message_id="<e4>", result_id=results[3], quote=quote, opened_at=ago(3))
    store(web, seen("appreciation", "great deployment", results[0]),
          seen("trust_concern", "we doubt this", results[2]),
          seen("leadership_feedback", "your director was clear", results[1]),
          loop("escalation", "formal_complaint", "this is a complaint"), loop("opportunity", "", "price for more"))
    bolt = analyzed(web, bob, "<b1>", 2, 0.4, "bolt is happy", "bolt.com")
    return boxes, results, bolt


def test_staff_see_why_a_client_scores_as_they_do(web, world):
    _, results, _ = world
    sign_in(web, "alice", STAFF_PASSWORD)
    page = get(web, "/clients/acme.com").text
    for part in ("acme.com", "of 100", "Sentiment", "Responsiveness", "Engagement", "Commitments kept", "Issues resolved",
                 "Deteriorating", "What we do well", "great deployment", "Where we fall short", "we doubt this",
                 "this is a complaint", "Leadership feedback", "your director was clear", "Open opportunities: 1",
                 "AI suggestion", "ui-chart", "ui-timeline", "subject &lt;e4&gt;"):
        assert part in page, part
    assert f'href="/results/{results[3]}"' in page and "/insights/email/" not in page


def test_another_persons_client_and_an_unknown_one_are_404(web, world):
    sign_in(web, "alice", STAFF_PASSWORD)
    assert get(web, "/clients/bolt.com").status_code == 404
    assert get(web, "/clients/nobody.com").status_code == 404
    page = get(web, "/clients/acme.com").text
    assert "bolt is happy" not in page


def test_too_little_mail_gives_no_score_and_says_why(web, world):
    sign_in(web, "bob", STAFF_PASSWORD)
    page = get(web, "/clients/bolt.com").text
    assert "Not enough mail" in page and "of 100:" not in page


def test_the_clients_list_adds_a_score_that_opens_the_page(web, world):
    sign_in(web, "alice", STAFF_PASSWORD)
    page = get(web, "/clients").text
    assert "Health" in page and 'href="/clients/acme.com"' in page
    assert page.index("Their reply time") < page.index(">Health<")


def test_management_reads_across_mailboxes_and_each_view_is_logged(web, world):
    _, results, _ = world
    sign_in(web, "mia", STAFF_PASSWORD)
    listed = get(web, "/insights/clients").text
    assert 'href="/insights/clients/acme.com"' in listed and "bolt.com" in listed and "Deteriorating" in listed
    page = get(web, "/insights/clients/acme.com").text
    assert f'href="/insights/email/{results[3]}"' in page and 'href="/results/' not in page
    assert "recorded in the audit log" in page
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    log = web.get("/audit").text
    assert "Viewed a client&#39;s page" in log and "acme.com" in log


def test_private_mailboxes_are_left_out_and_counted(web, world):
    boxes, _, _ = world
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/mailboxes/{boxes['alice']}/private", {})
    sign_out(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    listed = get(web, "/insights/clients").text
    assert "acme.com" not in listed and "bolt.com" in listed and "1 private mailbox is left out" in listed
    assert get(web, "/insights/clients/acme.com").status_code == 404


@pytest.mark.parametrize("who", ["alice", "admin"])
def test_only_management_may_see_across_mailboxes(web, world, who):
    sign_in(web, who, ADMIN_PASSWORD if who == "admin" else STAFF_PASSWORD)
    assert get(web, "/insights/clients").status_code == 403
    assert get(web, "/insights/clients/acme.com").status_code == 403
    assert 'href="/insights/clients"' not in get(web, "/").text


def test_management_has_the_menu_entry(web, world):
    sign_in(web, "mia", STAFF_PASSWORD)
    assert 'href="/insights/clients"' in get(web, "/").text
