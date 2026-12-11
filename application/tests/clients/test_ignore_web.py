"""The Ignore list page: add with a warning first, delete a rule, and ignore a sender from the Clients list."""

import re

from app.clients.models import IgnoreRule
from app.ledger.models import MailMessage
from tests.clients.helpers import all_of
from tests.clients.test_ignoring import world
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.test_staff_auth import add_staff


def rules(web) -> list[tuple[str, str]]:
    return [(row.kind, row.value) for row in all_of(web, IgnoreRule)]


def test_a_rule_that_would_delete_asks_first(web):
    world(web)
    asked = post(web, "/ignored", {"entries": "shop.com", "patterns": ""}).text
    assert "2 stored emails" in asked and "mailer@shop.com" in asked and "Add and delete" in asked
    assert rules(web) == [] and len(all_of(web, MailMessage)) == 4
    token = re.search(r'name="confirmed" value="([0-9a-f]+)"', asked).group(1)
    reply = post(web, "/ignored", {"entries": "shop.com", "patterns": "", "confirmed": token})
    assert reply.headers["HX-Redirect"] == "/ignored" and rules(web) == [("domain", "shop.com")]
    assert len(all_of(web, MailMessage)) == 2
    assert "shop.com" in get(web, "/ignored").text


def test_a_changed_entry_is_asked_about_again(web):
    world(web)
    asked = post(web, "/ignored", {"entries": "shop.com", "patterns": ""}).text
    token = re.search(r'name="confirmed" value="([0-9a-f]+)"', asked).group(1)
    again = post(web, "/ignored", {"entries": "acme.com", "patterns": "", "confirmed": token}).text
    assert "Add and delete" in again and rules(web) == []


def test_with_nothing_to_delete_it_saves_at_once_and_a_rule_can_be_removed(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, "/ignored", {"entries": "", "patterns": "no-?reply"}).headers["HX-Redirect"] == "/ignored"
    [row] = all_of(web, IgnoreRule)
    assert post(web, f"/ignored/{row.uuid}/delete", {}).headers["HX-Redirect"] == "/ignored" and rules(web) == []
    assert post(web, f"/ignored/{row.uuid}/delete", {}).status_code == 404


def test_what_cannot_be_read_comes_back_with_the_reason(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    assert "Not a regular expression" in post(web, "/ignored", {"entries": "", "patterns": "("}).text
    assert rules(web) == []


def test_each_sender_on_the_clients_page_can_be_ignored(web):
    world(web)
    assert 'href="/ignored?entry=shop.com"' in get(web, "/clients").text
    assert ">shop.com</textarea>" in get(web, "/ignored?entry=shop.com").text
