"""Admin adds Staff; passwords are only ever stored as hashes."""

import asyncio
import re
from pathlib import Path

import pytest
from ai_kit.errors import Rejected
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions
from service_kit.permissions import Actor
from sqlalchemy import create_engine, text

from app.accounts.authenticator import StaffAuthenticator
from app.accounts.repository import StaffRepository
from app.accounts.service import StaffService
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, post, sign_in

ADMIN = Actor("admin", is_admin=True)
STAFF = Actor("sam", staff=True)


@pytest.fixture
def parts(tmp_path):
    url = f"sqlite:///{tmp_path}/accounts.db"
    Base.metadata.create_all(create_engine(url))
    engine, sessions = create_engine_and_sessions(url.replace("sqlite:", "sqlite+aiosqlite:"))
    audit = AuditService(SqlAuditRepository(sessions))
    repository = StaffRepository(sessions)
    yield StaffService(repository, audit), repository, audit, url
    asyncio.run(engine.dispose())


def run(coro):
    return asyncio.run(coro)


def set_active_directly(web, username, active):
    """Changes a Staff account the way the Admin's page would, without a browser."""
    engine, sessions = create_engine_and_sessions(web.db_url.replace("sqlite:", "sqlite+aiosqlite:"))
    service = StaffService(StaffRepository(sessions), AuditService(SqlAuditRepository(sessions)))

    async def change():
        row = (await service.list(ADMIN))[0] if username == "sam" else None
        await service.set_active(ADMIN, row.uuid, active)
        await engine.dispose()

    run(change())


def test_admin_adds_staff_with_a_hashed_password(parts):
    service, repository, _, url = parts
    row = run(service.add(ADMIN, "Sam", "Sam Jones", STAFF_PASSWORD))
    assert row.username == "sam" and row.display_name == "Sam Jones" and row.is_active
    assert row.password_hash.startswith("scrypt$") and STAFF_PASSWORD not in row.password_hash
    with create_engine(url).connect() as connection:
        raw = connection.execute(text("select password_hash from staff")).scalar_one()
    assert STAFF_PASSWORD not in raw


def test_adding_staff_is_audited(parts):
    service, _, audit, _ = parts
    run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    events = run(audit.recent(10))
    assert [(e.actor, e.action, e.target, e.outcome) for e in events] == [("admin", "staff.added", "sam", "success")]
    assert STAFF_PASSWORD not in str(events[0].detail)


def test_staff_cannot_add_staff(parts):
    service, *_ = parts
    with pytest.raises(PermissionError):
        run(service.add(STAFF, "eve", "Eve", STAFF_PASSWORD))


def test_duplicate_usernames_are_rejected_whatever_the_case(parts):
    service, *_ = parts
    run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    with pytest.raises(Rejected) as refused:
        run(service.add(ADMIN, "SAM", "Other Sam", STAFF_PASSWORD))
    assert "username" in refused.value.errors


@pytest.mark.parametrize(("username", "password", "field"), [
    ("sam", "abc", "password"), ("", STAFF_PASSWORD, "username"), ("has space", STAFF_PASSWORD, "username")])
def test_weak_or_malformed_input_is_rejected(parts, username, password, field):
    service, *_ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ADMIN, username, "Sam", password))
    assert field in refused.value.errors


def test_a_four_character_password_is_enough(parts):
    service, *_ = parts
    assert run(service.add(ADMIN, "sam", "Sam", "abcd")).username == "sam"


def test_the_admin_name_from_the_environment_cannot_be_taken_by_staff(parts):
    service, *_ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ADMIN, "admin", "Fake Admin", STAFF_PASSWORD, reserved={"admin"}))
    assert "username" in refused.value.errors


def test_disabling_staff_changes_their_session_stamp(parts):
    service, repository, _, _ = parts
    row = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    before = row.session_stamp
    run(service.set_active(ADMIN, row.uuid, False))
    after = run(repository.get_staff(row.uuid))
    assert not after.is_active and after.session_stamp != before


def test_only_the_admin_changes_active(parts):
    service, *_ = parts
    row = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    with pytest.raises(PermissionError):
        run(service.set_active(STAFF, row.uuid, False))


def test_the_admin_password_from_the_environment_is_never_stored(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    post(web, "/staff", {"username": "sam", "display_name": "Sam", "password": STAFF_PASSWORD})
    assert ADMIN_PASSWORD.encode() not in Path(web.db_url.removeprefix("sqlite:///")).read_bytes()


def test_new_staff_have_the_staff_role_unless_the_admin_chooses_management(parts):
    service, *_ = parts
    assert run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD)).role == "staff"
    assert run(service.add(ADMIN, "mia", "Mia", STAFF_PASSWORD, role="management")).role == "management"


def test_an_unknown_role_is_rejected(parts):
    service, *_ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD, role="admin"))
    assert "role" in refused.value.errors
    row = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    with pytest.raises(Rejected):
        run(service.set_role(ADMIN, row.uuid, "admin"))


def test_changing_the_role_is_audited_and_ends_the_old_session(parts):
    service, repository, audit, _ = parts
    row = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    before = row.session_stamp
    run(service.set_role(ADMIN, row.uuid, "management"))
    after = run(repository.get_staff(row.uuid))
    assert after.role == "management" and after.session_stamp != before
    latest = run(audit.recent(1))[0]
    assert (latest.action, latest.target, latest.detail) == ("staff.role_changed", "sam", {"role": "management"})


def test_only_the_admin_changes_roles(parts):
    service, *_ = parts
    row = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    with pytest.raises(PermissionError):
        run(service.set_role(STAFF, row.uuid, "management"))


def test_the_signed_in_actor_carries_the_role(parts):
    service, repository, _, _ = parts
    run(service.add(ADMIN, "mia", "Mia", STAFF_PASSWORD, role="management"))
    actor = run(StaffAuthenticator(repository).verify("mia", STAFF_PASSWORD))
    assert actor.role == "management" and actor.staff and not actor.is_admin


def test_the_admin_sets_the_role_on_the_staff_page(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert 'name="role"' in web.get("/staff").text
    post(web, "/staff", {"username": "sam", "display_name": "Sam", "password": STAFF_PASSWORD, "role": "staff"})
    page = web.get("/staff").text
    ident = re.search(r"/staff/([0-9a-f-]+)/role", page).group(1)
    assert post(web, f"/staff/{ident}/role/management", {}).status_code == 204
    assert "Management" in web.get("/staff").text and f"/staff/{ident}/role/staff" in web.get("/staff").text
    assert "Changed a Staff role" in web.get("/audit").text


def test_the_admin_puts_staff_in_a_team_and_everyone_can_be_looked_up(parts):
    service = parts[0]
    sam = run(service.add(ADMIN, "sam", "Sam", STAFF_PASSWORD))
    run(service.add(ADMIN, "mia", "Mia", STAFF_PASSWORD, role="management"))
    run(service.set_team(ADMIN, sam.uuid, "  Delivery "))
    assert run(service.people()) == {"sam": ("Sam", "Delivery"), "mia": ("Mia", "")}
    with pytest.raises(Rejected):
        run(service.set_team(ADMIN, sam.uuid, "x" * 61))
    with pytest.raises(PermissionError):
        run(service.set_team(STAFF, sam.uuid, "Sales"))


def test_the_staff_page_sets_a_team(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    post(web, "/staff", {"username": "sam", "display_name": "Sam", "password": STAFF_PASSWORD})
    uuid = re.search(r'<option value="([0-9a-f]{32})"', web.get("/staff").text).group(1)
    assert post(web, "/staff/team", {"staff": uuid, "team": "Delivery"}).status_code in (200, 204)
    assert "Delivery" in web.get("/staff").text
    assert post(web, "/staff/team", {"staff": "nobody", "team": "x"}).status_code == 404
