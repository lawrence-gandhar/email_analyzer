"""The People tab and the communication pages: Staff from their own mail, Management across mailboxes, audited."""

from datetime import UTC, datetime, timedelta

import pytest

from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.observations.models import Observation
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, store
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


def message(box, ident, days=3, direction="in", client="acme.com", thread="", **values):
    return MailMessage(mailbox_id=box, message_id=ident, thread_key=thread or ident, direction=direction,
                       client=client, sent_at=NOW - timedelta(days=days), **values)


def wants(box, ident, client, service):
    return Observation(mailbox_id=box, fingerprint=ident + client, message_id=ident, result_id="r", client=client,
                       kind="service_interest", value=service, quote=f"we need {service}",
                       observed_at=NOW - timedelta(days=3))


@pytest.fixture
def world(web):
    """alice hears from bob and copies carol; carl's own contact at acme.com is dana. bolt.com wants the same service."""
    boxes = three_mailboxes(web)
    alice, other = boxes["alice"], boxes["bob"]
    store(web, message(alice, "<a1>", contact="bob@acme.com", recipients=""),
          message(alice, "<a2>", 2, "out", thread="<a1>", recipients="bob@acme.com carol@acme.com", sent_here=True),
          message(other, "<b1>", contact="dana@acme.com", recipients=""),
          wants(alice, "<a1>", "acme.com", "Cloud migration"), wants(alice, "<z1>", "bolt.com", "Cloud migration"))
    return boxes


def staff(web, name="alice"):
    sign_in(web, name, STAFF_PASSWORD)


def people(web, base="/clients"):
    return get(web, f"{base}/acme.com?tab=people").text


def choose(web, address, **values):
    return post(web, f"/contacts/set?client=acme.com&address={address}", values)


def test_staff_see_the_contacts_of_their_own_mail_and_what_connects_to_the_client(web, world):
    staff(web)
    page = people(web)
    for part in ("bob@acme.com", "carol@acme.com", "Decision maker", "Cloud migration", "bolt.com", "Alice"):
        assert part in page, part
    assert "dana@acme.com" not in page


def test_a_role_is_set_by_someone_whose_mail_has_the_contact(web, world):
    staff(web)
    assert choose(web, "bob@acme.com", role="decision_maker").status_code in (200, 204)
    assert choose(web, "bob@acme.com", influence="high").status_code in (200, 204)
    [row] = all_of(web, Contact)
    assert (row.role, row.influence, row.set_by) == ("decision_maker", "high", "alice")
    assert choose(web, "dana@acme.com", role="technical").status_code == 404
    assert choose(web, "bob@acme.com", role="king").status_code in (400, 404)
    assert 'value="decision_maker" selected' in people(web)


def test_management_reads_every_contact_and_cannot_set_them_there(web, world):
    staff(web, "mia")
    page = people(web, "/insights/clients")
    assert "dana@acme.com" in page and "bob@acme.com" in page and "/contacts/set" not in page


def test_staff_see_their_own_figures_and_management_everyones_by_name(web, world):
    staff(web)
    mine = get(web, "/team").text
    assert "Alice" in mine and "not ranked" in mine and ">Bob<" not in mine
    sign_out(web)
    staff(web, "mia")
    page = get(web, "/insights/team").text
    assert "Alice" in page and "Bob" in page and "recorded in the audit log" in page and "Proactive" in page
