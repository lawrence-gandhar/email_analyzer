"""Rules belong to a mailbox, and a mailbox to one Staff member."""

import asyncio
import re

import pytest
from ai_kit.errors import Rejected
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions
from service_kit.permissions import Actor
from sqlalchemy import create_engine

from app.filters.repository import FilterRepository
from app.filters.service import FilterService
from tests.conftest import STAFF_PASSWORD, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, sign_out
from tests.test_staff_auth import add_staff

ALICE = Actor("alice", session_id="sa", staff=True)


class Owns:
    """The ownership check the application injects: mailbox ids that belong to each Staff member."""

    def __init__(self, owned: dict[str, set[str]]) -> None:
        self._owned = owned

    async def __call__(self, actor: Actor, mailbox_id: str):
        if mailbox_id not in self._owned.get(actor.name, set()):
            raise LookupError(mailbox_id)
        return type("Box", (), {"uuid": mailbox_id, "name": "Box"})()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def parts(tmp_path):
    import app.filters.models  # noqa: F401
    import app.mailboxes.models  # noqa: F401

    url = f"sqlite:///{tmp_path}/f.db"
    Base.metadata.create_all(create_engine(url))
    engine, sessions = create_engine_and_sessions(url.replace("sqlite:", "sqlite+aiosqlite:"))
    repository = FilterRepository(sessions)
    service = FilterService(repository, AuditService(SqlAuditRepository(sessions)), Owns({"alice": {"m1"}}))
    yield service, repository
    run(engine.dispose())


def test_adding_a_rule_stores_it_trimmed_and_it_is_enabled(parts):
    service, repository = parts
    rule = run(service.add(ALICE, "m1", "subject", "contains", "  Invoice  "))
    assert (rule.field, rule.match, rule.value, rule.is_enabled) == ("subject", "contains", "Invoice", True)
    assert [r.uuid for r in run(repository.enabled_rules("m1"))] == [rule.uuid]


def test_a_domain_rule_is_normalised(parts):
    service, _ = parts
    assert run(service.add(ALICE, "m1", "from", "domain", " @Acme.COM ")).value == "acme.com"


@pytest.mark.parametrize(("field", "match", "value", "bad"), [
    ("subject", "domain", "acme.com", "match"), ("body", "contains", "x", "field"),
    ("subject", "regex", "x", "match"), ("subject", "contains", "  ", "value"),
    ("subject", "contains", "x" * 201, "value"), ("from", "domain", "not a domain", "value")])
def test_invalid_rules_are_rejected_per_field(parts, field, match, value, bad):
    service, repository = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ALICE, "m1", field, match, value))
    assert bad in refused.value.errors and run(repository.rules_for("m1")) == []


def test_only_the_owner_changes_rules(parts):
    service, _ = parts
    rule = run(service.add(ALICE, "m1", "subject", "contains", "x"))
    mallory = Actor("mallory", session_id="sm", staff=True)
    for call in (lambda: service.add(mallory, "m1", "subject", "contains", "y"),
                 lambda: service.remove(mallory, "m1", rule.uuid), lambda: service.toggle(mallory, "m1", rule.uuid),
                 lambda: service.rules(mallory, "m1")):
        with pytest.raises(LookupError):
            run(call())


def test_a_rule_cannot_be_removed_through_another_mailbox(parts):
    service, _ = parts
    service._owns = Owns({"alice": {"m1", "m2"}})
    rule = run(service.add(ALICE, "m1", "subject", "contains", "x"))
    with pytest.raises(LookupError):
        run(service.remove(ALICE, "m2", rule.uuid))
    assert len(run(service.rules(ALICE, "m1"))) == 1


def test_toggle_and_remove(parts):
    service, repository = parts
    rule = run(service.add(ALICE, "m1", "subject", "contains", "x"))
    run(service.toggle(ALICE, "m1", rule.uuid))
    assert run(repository.enabled_rules("m1")) == []
    run(service.toggle(ALICE, "m1", rule.uuid))
    assert len(run(repository.enabled_rules("m1"))) == 1
    run(service.remove(ALICE, "m1", rule.uuid))
    assert run(repository.rules_for("m1")) == []


def mailbox_id(web):
    return re.search(r"/mailboxes/([0-9a-f]{32})", web.get("/mailboxes").text).group(1)


def test_staff_manages_rules_on_the_page(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    assert f"/mailboxes/{ident}/filters" in web.get("/mailboxes").text  # linked from the mailbox list
    assert "No rules yet" in web.get(f"/mailboxes/{ident}/filters").text
    assert post(web, f"/mailboxes/{ident}/filters",
                {"field": "from", "match": "domain", "value": "acme.com"}).status_code == 204
    page = web.get(f"/mailboxes/{ident}/filters").text
    assert "acme.com" in page
    rule = re.search(rf"/mailboxes/{ident}/filters/([0-9a-f]{{32}})/delete", page).group(1)
    assert post(web, f"/mailboxes/{ident}/filters/{rule}/delete", {}).status_code == 204
    assert "No rules yet" in web.get(f"/mailboxes/{ident}/filters").text


def test_a_refused_rule_shows_the_reason(web):
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    reply = post(web, f"/mailboxes/{ident}/filters", {"field": "subject", "match": "domain", "value": "x"})
    assert reply.status_code == 200 and "only" in reply.text.lower()


def test_another_staffs_filters_are_a_404(web):
    add_staff(web, "alice")
    add_staff(web, "bob")
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    ident = mailbox_id(web)
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert web.get(f"/mailboxes/{ident}/filters", follow_redirects=False).status_code == 404
    data = {"field": "subject", "match": "contains", "value": "x"}
    assert post(web, f"/mailboxes/{ident}/filters", data).status_code == 404
    assert post(web, f"/mailboxes/{ident}/filters/{'0' * 32}/delete", {}).status_code == 404
