"""Seeing the linked computers and their log, and cutting one off."""

import re

import pytest

from tests.companion.test_api_auth import API, bearer, login
from tests.companion.test_intake import App, mail
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out


@pytest.fixture
def app(web, queue):
    return App(web, queue)


def as_user(app, username, password=STAFF_PASSWORD):
    app.web.cookies.clear()
    sign_in(app.web, username, password)


def panel(app):
    return app.web.get(f"/mailboxes/{app.mailbox}/companion", headers={"HX-Request": "true"})


def device_id(app):
    return re.search(r"/companion/([0-9a-f]{32})/revoke", panel(app).text).group(1)


def test_the_mailbox_list_offers_the_companion_panel_for_local_mailboxes(app):
    as_user(app, "alice")
    assert f"/mailboxes/{app.mailbox}/companion" in app.web.get("/mailboxes").text


def test_the_panel_lists_the_computer_and_its_log(app):
    app.send(mail())
    as_user(app, "alice")
    page = panel(app).text
    assert "Laptop" in page and "linux" in page and "Revoke" in page and "batch" in page


def test_revoking_cuts_the_computer_off_at_once_and_is_audited(app):
    as_user(app, "alice")
    ident = device_id(app)
    reply = post(app.web, f"/mailboxes/{app.mailbox}/companion/{ident}/revoke", {})
    assert reply.status_code == 200 and "No computer is signed in" in reply.text
    app.web.cookies.clear()
    assert app.get("/mailboxes").status_code == 401
    as_user(app, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "Revoked a companion computer" in app.web.get("/audit").text


def test_nobody_else_sees_or_revokes_it(app):
    as_user(app, "alice")
    ident = device_id(app)
    as_user(app, "bob")
    assert panel(app).status_code == 404
    assert post(app.web, f"/mailboxes/{app.mailbox}/companion/{ident}/revoke", {}).status_code == 404
    app.web.cookies.clear()
    assert app.get("/mailboxes").status_code == 200


def test_the_admin_sees_every_log_and_staff_do_not_have_the_page(app):
    app.send(mail())
    login(app.web, "bob")
    as_user(app, ADMIN_USERNAME, ADMIN_PASSWORD)
    page = app.web.get("/companion-log").text
    assert "alice" in page and "bob" in page and "batch" in page
    as_user(app, "alice")
    assert get(app.web, "/companion-log").status_code == 403


def test_staff_see_only_their_own_entries(app):
    app.send(mail())
    bob = login(app.web, "bob").json()
    app.web.post(f"{API}/logs", headers=bearer(bob), json={"entries": [
        {"level": "info", "event": "bobs_event", "at": "2026-12-11T04:00:00+00:00", "detail": {}}]})
    as_user(app, "alice")
    assert "bobs_event" not in panel(app).text
