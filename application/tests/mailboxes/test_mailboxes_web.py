"""The Staff pages for mailboxes."""

import re

from sqlalchemy import create_engine, text

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.test_staff_auth import add_staff

SECRET = "mailbox-s3cret-pw"
FORM = {"name": "Support inbox", "host": "imap.example.com", "port": "993", "security": "ssl",
        "username": "support@example.com", "secret": SECRET, "interval_minutes": "15"}


def sign_out(web):
    web.post("/logout", data={"_csrf_token": web.cookies.get("app_csrftoken")}, follow_redirects=False)


def two_staff(web):
    add_staff(web, "alice")
    add_staff(web, "bob")


def mailbox_id(web):
    return re.search(r"/mailboxes/([0-9a-f]{32})", web.get("/mailboxes").text).group(1)


def test_staff_adds_a_mailbox_and_sees_it_listed(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, "/mailboxes", FORM).status_code == 204
    page = web.get("/mailboxes").text
    assert "Support inbox" in page and "imap.example.com" in page


def test_the_secret_is_never_rendered_anywhere(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    assert SECRET not in web.get("/mailboxes").text and SECRET not in web.get(f"/mailboxes/{ident}").text


def test_a_refused_form_does_not_echo_the_secret(web, providers):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    providers.fail = "Login failed. Check the username and password."
    reply = post(web, "/mailboxes", FORM)
    assert reply.status_code == 200 and "Login failed" in reply.text and SECRET not in reply.text


def test_another_staffs_mailbox_is_a_404_on_every_route(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert get(web, f"/mailboxes/{ident}").status_code == 404
    for action in ("", "/test", "/disable", "/enable"):
        assert post(web, f"/mailboxes/{ident}{action}", FORM).status_code == 404
    assert "Support inbox" not in web.get("/mailboxes").text


def test_admin_gets_403_on_mailbox_pages(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/mailboxes").status_code == 403
    assert post(web, "/mailboxes", FORM).status_code == 403


def test_the_staff_menu_links_to_mailboxes_and_the_admin_menu_does_not(web):
    add_staff(web, "alice")
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert 'href="/mailboxes"' not in web.get("/").text
    sign_out(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert 'href="/mailboxes"' in web.get("/").text


def test_disable_then_the_mailbox_shows_as_disabled(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    assert post(web, f"/mailboxes/{ident}/disable", {}).status_code == 204
    assert "Disabled" in web.get("/mailboxes").text


def test_the_edit_form_is_a_panel_fragment_and_never_shows_the_secret(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    panel = web.get(f"/mailboxes/{ident}", headers={"HX-Request": "true"})
    assert panel.status_code == 200 and "Support inbox" in panel.text and SECRET not in panel.text
    assert 'hx-swap-oob="true"' in panel.text and "<html" not in panel.text and 'data-bs-dismiss="offcanvas"' in panel.text
    opened_as_a_page = get(web, f"/mailboxes/{ident}")
    assert opened_as_a_page.status_code == 303 and opened_as_a_page.headers["location"] == "/mailboxes"


def test_tracking_is_on_by_default_can_be_switched_off_and_says_when_there_is_no_sent_folder(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    key = mailbox_id(web)
    assert 'name="track_loops"' in get(web, "/mailboxes").text
    engine = create_engine(web.db_url)
    with engine.begin() as connection:
        assert connection.execute(text("SELECT track_loops FROM mailbox")).scalar_one() == 1
        connection.execute(text("""UPDATE mailbox SET ledger_state = '{"sent": {"missing": true}}'"""))
    assert "No Sent folder found" in get(web, "/mailboxes").text
    post(web, f"/mailboxes/{key}", {**FORM, "secret": "", "track_loops": "no"})
    with engine.connect() as connection:
        assert connection.execute(text("SELECT track_loops FROM mailbox")).scalar_one() == 0
    assert "No Sent folder found" not in get(web, "/mailboxes").text


LOCAL_FORM = {"provider_kind": "local", "name": "My computer", "username": "me@company.com"}


def add_local(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, "/mailboxes", LOCAL_FORM).status_code == 204
    return mailbox_id(web)


def test_a_local_mailbox_is_listed_as_local_with_no_connection_test(web):
    ident = add_local(web)
    page = web.get("/mailboxes").text
    assert "Local · mail sent by the companion app" in page and "Waiting for the companion app" in page
    assert f"/mailboxes/{ident}/test" not in page


def test_the_form_for_a_local_mailbox_has_no_server_fields(web):
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    form = web.get("/mailboxes/form?provider_kind=local&name=Kept").text
    assert 'value="Kept"' in form and "Your email address" in form
    for field in ("host", "port", "security", "secret", "interval_minutes"):
        assert f'name="{field}"' not in form
    assert 'name="host"' in web.get("/mailboxes/form?provider_kind=imap").text


def test_the_edit_form_keeps_posting_to_its_mailbox_when_the_protocol_changes(web):
    ident = add_local(web)
    assert f'hx-post="/mailboxes/{ident}"' in web.get(f"/mailboxes/form?provider_kind=local&mailbox={ident}").text
