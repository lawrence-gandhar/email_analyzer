"""What Management may see across mailboxes, and the owner's switch that keeps one out."""

import asyncio
from types import SimpleNamespace

from service_kit.db import create_engine_and_sessions
from service_kit.permissions import Actor

from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from app.scope import once_per_email, visible_mailboxes
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff

ALICE = Actor("alice", staff=True, role="staff")
MIA = Actor("mia", staff=True, role="management")


def add_mailbox(web, username, name):
    sign_in(web, username, STAFF_PASSWORD)
    post(web, "/mailboxes", {**FORM, "name": name})
    ident = mailbox_id(web)
    sign_out(web)
    return ident


def three_mailboxes(web):
    two_staff(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    post(web, "/staff", {"username": "mia", "display_name": "Mia", "password": STAFF_PASSWORD, "role": "management"})
    sign_out(web)
    return {name: add_mailbox(web, name, f"{name} box") for name in ("alice", "bob", "mia")}


def seen_by(web, actor) -> set[str]:
    async def read():
        engine, sessions = create_engine_and_sessions(web.db_url.replace("sqlite:", "sqlite+aiosqlite:"))
        service = MailboxService(MailboxRepository(sessions), None, None, resolve=None)

        async def actor_for(session):
            return actor

        state = SimpleNamespace(authenticator=SimpleNamespace(actor_for=actor_for), mailbox_service=service)
        request = SimpleNamespace(app=SimpleNamespace(state=state), session={"user": "stamp"})
        try:
            return {row.name for row in await visible_mailboxes(request)}
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_management_sees_other_peoples_mailboxes_and_staff_only_their_own(web):
    three_mailboxes(web)
    assert seen_by(web, MIA) == {"alice box", "bob box", "mia box"}
    assert seen_by(web, ALICE) == {"alice box"}


def test_a_private_mailbox_is_left_out_for_others_but_not_for_its_owner(web):
    boxes = three_mailboxes(web)
    for name in ("bob", "mia"):
        sign_in(web, name, STAFF_PASSWORD)
        assert post(web, f"/mailboxes/{boxes[name]}/private", {}).status_code == 204
        sign_out(web)
    assert seen_by(web, MIA) == {"alice box", "mia box"}
    sign_in(web, "bob", STAFF_PASSWORD)
    assert "Make visible" in web.get("/mailboxes").text
    assert post(web, f"/mailboxes/{boxes['bob']}/visible", {}).status_code == 204
    assert seen_by(web, MIA) == {"alice box", "bob box", "mia box"}


def test_only_the_owner_switches_private(web):
    boxes = three_mailboxes(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    assert post(web, f"/mailboxes/{boxes['alice']}/private", {}).status_code == 404
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert post(web, f"/mailboxes/{boxes['alice']}/private", {}).status_code == 403
    assert seen_by(web, MIA) == {"alice box", "bob box", "mia box"}


def test_the_page_says_who_can_read_and_the_switch_is_audited(web):
    boxes = three_mailboxes(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert "Management can read the analyzed emails" in web.get("/mailboxes").text
    post(web, f"/mailboxes/{boxes['alice']}/private", {})
    post(web, f"/mailboxes/{boxes['alice']}/visible", {})
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    audit = web.get("/audit").text
    assert "Made a mailbox private" in audit and "Made a mailbox visible to Management" in audit


def test_an_email_in_two_mailboxes_is_counted_once():
    rows = [SimpleNamespace(message_id=ident, box=box) for ident, box in
            (("<1@x>", "a"), ("<1@x>", "b"), ("<2@x>", "b"), ("", "a"), ("", "b"))]
    # An email without a Message-ID cannot be matched with another, so each stays.
    assert [(r.message_id, r.box) for r in once_per_email(rows)] == [
        ("<1@x>", "a"), ("<2@x>", "b"), ("", "a"), ("", "b")]
