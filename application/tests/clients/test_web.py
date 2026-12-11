"""The list on the Clients page."""

import pytest

from app.clients.models import Client
from tests.clients.helpers import all_of, db
from tests.conftest import STAFF_PASSWORD, get, post, sign_in
from tests.test_staff_auth import add_staff

FORM = {"name": "Acme", "emails": "ann@acme.com\nbill@acme.com", "amount": "20", "unit": "days"}


@pytest.fixture
def alice(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    return web


def added(web) -> str:
    assert post(web, "/client-list", FORM).headers["HX-Redirect"] == "/clients"
    return all_of(web, Client)[0].uuid


def test_a_client_is_added_and_listed(alice):
    added(alice)
    text = get(alice, "/clients").text
    assert "Acme" in text and "ann@acme.com, bill@acme.com" in text and "20 days" in text


def test_a_refused_form_comes_back_with_the_reason(alice):
    reply = post(alice, "/client-list", FORM | {"emails": "nonsense"})
    assert "Not an email address" in reply.text and all_of(alice, Client) == []


def test_removing_shows_the_timeline_and_restoring_brings_it_back(alice):
    client = added(alice)
    assert "permanently deleted after 20 days" in get(alice, "/clients").text
    post(alice, f"/client-list/{client}/remove", {})
    row, = all_of(alice, Client)
    text = get(alice, "/clients").text
    assert f"Removed {row.removed_at:%d/%m/%Y %H:%M} · Permanent delete {row.purge_at:%d/%m/%Y %H:%M}" in text
    post(alice, f"/client-list/{client}/restore", {})
    assert all_of(alice, Client)[0].status == "active"


def test_permanent_delete_is_behind_a_warning(alice):
    client = added(alice)
    assert "This cannot be undone." in get(alice, "/clients").text
    post(alice, f"/client-list/{client}/delete", {})
    assert all_of(alice, Client)[0].status == "purged"


def test_editing_opens_in_the_panel_and_saves(alice):
    client = added(alice)
    panel = alice.get(f"/client-list/{client}", headers={"HX-Request": "true"})
    assert "ann@acme.com" in panel.text
    post(alice, f"/client-list/{client}", FORM | {"name": "Acme Ltd", "amount": "5", "unit": "minutes"})
    row, = all_of(alice, Client)
    assert (row.name, row.retention_amount, row.retention_unit) == ("Acme Ltd", 5, "minutes")


def test_a_restore_too_late_is_refused(alice):
    client = added(alice)
    post(alice, f"/client-list/{client}/remove", {})
    with db(alice) as session:
        row = session.query(Client).one()
        row.purge_at = row.removed_at
        session.commit()
    assert "retention period has ended" in post(alice, f"/client-list/{client}/restore", {}).text


@pytest.mark.parametrize("what", ["remove", "delete", "deactivate", "nonsense"])
def test_another_persons_client_is_not_found(alice, what):
    client = added(alice)
    alice.cookies.clear()
    add_staff(alice, "bob")
    sign_in(alice, "bob", STAFF_PASSWORD)
    assert post(alice, f"/client-list/{client}/{what}", {}).status_code == 404
    assert all_of(alice, Client)[0].status == "active"


def test_nothing_new_is_written_about_a_client_who_is_off(alice):
    client = added(alice)
    post(alice, f"/client-list/{client}/deactivate", {})
    assert "nothing new is written" in post(alice, "/prepare/client_briefing", {"client": "Acme"}).text
