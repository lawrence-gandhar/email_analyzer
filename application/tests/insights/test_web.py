"""Management opens the email behind an insight: audited, read-only, and never from a private mailbox."""

import pytest

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

BODY = "Hi,\nI am furious about the <b>invoice</b>.\nRefund me."


@pytest.fixture
def mail(web):
    boxes = three_mailboxes(web)
    result = add_result(web, boxes["alice"], body=BODY, summary="Wants a refund.",
                        sentiment_evidence='["I am furious"]', quoted="> an older private remark")
    return boxes, result


def audit_page(web) -> str:
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    return web.get("/audit").text


def test_management_reads_the_email_with_its_quotes_marked_and_it_is_audited(web, mail):
    _, result = mail
    sign_in(web, "mia", STAFF_PASSWORD)
    reply = get(web, f"/insights/email/{result}")
    assert reply.status_code == 200
    assert '<mark class="ui-hl__mark ui-hl__mark--sentiment">I am furious</mark>' in reply.text
    assert "&lt;b&gt;invoice&lt;/b&gt;" in reply.text and "alice box" in reply.text and "Refund please" in reply.text
    assert "an older private remark" not in reply.text
    for action in ("/delete", "/reanalyze", "/run"):
        assert action not in reply.text
    log = audit_page(web)
    assert "Opened an email behind an insight" in log and result in log
    assert "Refund please" not in log  # nothing from the mail is copied into the log


@pytest.mark.parametrize("who", ["alice", "admin"])
def test_only_management_may_open_it(web, mail, who):
    _, result = mail
    sign_in(web, who, ADMIN_PASSWORD if who == "admin" else STAFF_PASSWORD)
    assert get(web, f"/insights/email/{result}").status_code == 403


def test_an_unknown_email_and_one_in_a_private_mailbox_are_the_same_404(web, mail):
    boxes, result = mail
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, f"/mailboxes/{boxes['alice']}/private", {})
    sign_out(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    assert get(web, f"/insights/email/{result}").status_code == 404
    assert get(web, "/insights/email/nothing-here").status_code == 404
    assert "Opened an email behind an insight" not in audit_page(web)


def test_an_email_stored_without_text_says_so(web, mail):
    boxes, _ = mail
    old = add_result(web, boxes["bob"], message_id="<old@x>")
    sign_in(web, "mia", STAFF_PASSWORD)
    assert "text was not stored" in get(web, f"/insights/email/{old}").text
