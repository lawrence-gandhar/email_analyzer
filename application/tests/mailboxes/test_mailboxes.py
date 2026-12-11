"""Mailboxes belong to one Staff member; the secret is sealed and never shown, logged or returned."""

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from ai_kit.errors import Rejected
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.crypto import AesGcmCipher, DecryptionError, Sealed
from service_kit.db import Base, create_engine_and_sessions
from service_kit.permissions import Actor
from sqlalchemy import create_engine, text

from app.wiring import PipelineSources
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from tests.fakes import PUBLIC, FakeProviders, resolver

SECRET = "mailbox-s3cret-pw"
ALICE, BOB = Actor("alice", session_id="sa", staff=True), Actor("bob", session_id="sb", staff=True)
ADMIN = Actor("admin", is_admin=True)
FORM = dict(name="Support inbox", host="imap.example.com", port=993, security="ssl",
            username="support@example.com", secret=SECRET)


def run(coro):
    return asyncio.run(coro)


def build(tmp_path, providers=None, resolve=None, allowed=()):
    import app.accounts.models  # noqa: F401
    import app.mailboxes.models  # noqa: F401

    url = f"sqlite:///{tmp_path}/mb.db"
    Base.metadata.create_all(create_engine(url))
    engine, sessions = create_engine_and_sessions(url.replace("sqlite:", "sqlite+aiosqlite:"))
    cipher = AesGcmCipher({"k1": b"k" * 32}, "k1")
    providers = providers or FakeProviders()
    service = MailboxService(MailboxRepository(sessions), cipher, AuditService(SqlAuditRepository(sessions)),
                             provider_factory=providers, resolve=resolve or resolver(PUBLIC), allowed_hosts=allowed)
    return service, providers, url, cipher, engine


@pytest.fixture
def parts(tmp_path):
    service, providers, url, cipher, engine = build(tmp_path)
    yield service, providers, url, cipher
    run(engine.dispose())


def count(url):
    with create_engine(url).connect() as connection:
        return connection.execute(text("select count(*) from mailbox")).scalar_one()


def test_the_secret_is_sealed_in_the_database_and_round_trips(parts):
    service, _, url, _ = parts
    row = run(service.add(ALICE, **FORM))
    with create_engine(url).connect() as connection:
        token = connection.execute(text("select secret_token from mailbox")).scalar_one()
    assert token and SECRET not in token
    assert run(service.open_secret(row)) == SECRET
    assert SECRET.encode() not in Path(url.removeprefix("sqlite:///")).read_bytes()


def test_a_sealed_secret_only_opens_for_its_own_mailbox(parts):
    service, _, _, cipher = parts
    first, second = run(service.add(ALICE, **FORM)), run(service.add(ALICE, **{**FORM, "name": "Other"}))
    with pytest.raises(DecryptionError):
        cipher.decrypt(Sealed(first.secret_token, first.secret_key_id), context=second.uuid)


def test_the_connection_is_tested_with_what_was_typed_before_saving(parts):
    service, providers, _, _ = parts
    run(service.add(ALICE, **FORM))
    [tested] = providers.tested
    assert (tested.host, tested.port, tested.security, tested.username, tested.secret) == (
        "imap.example.com", 993, "ssl", "support@example.com", SECRET)
    assert providers.kinds == ["imap"]


def test_a_failed_connection_saves_nothing_and_says_why(parts):
    service, providers, url, _ = parts
    providers.fail = "Login failed. Check the username and password."
    with pytest.raises(Rejected) as refused:
        run(service.add(ALICE, **FORM))
    assert refused.value.errors["connection"] == providers.fail and count(url) == 0


@pytest.mark.parametrize(("addresses", "allowed", "ok"), [
    ([PUBLIC], (), True),
    (["10.0.0.5"], (), False), (["127.0.0.1"], (), False), (["169.254.169.254"], (), False),
    (["192.168.1.9"], (), False), (["::1"], (), False), ([PUBLIC, "10.0.0.5"], (), False),
    (["10.0.0.5"], ("imap.example.com",), True),   # listed on purpose
    ([PUBLIC], ("mail.other.com",), False),         # a list means only those
    ([], (), False),                                 # the name does not resolve
])
def test_host_policy(tmp_path, addresses, allowed, ok):
    service, _, url, _, engine = build(tmp_path, resolve=resolver(*addresses), allowed=allowed)
    try:
        if ok:
            run(service.add(ALICE, **FORM))
        else:
            with pytest.raises(Rejected) as refused:
                run(service.add(ALICE, **FORM))
            assert "host" in refused.value.errors and count(url) == 0
    finally:
        run(engine.dispose())


@pytest.mark.parametrize(("change", "field"), [
    ({"port": 0}, "port"), ({"port": 70000}, "port"), ({"security": "tls13"}, "security"),
    ({"name": " "}, "name"), ({"host": ""}, "host"), ({"username": ""}, "username"), ({"secret": ""}, "secret"),
    ({"interval_minutes": 0}, "interval_minutes"), ({"interval_minutes": 2000}, "interval_minutes"),
    ({"host": "bad host!"}, "host")])
def test_invalid_input_is_rejected_per_field(parts, change, field):
    service, providers, url, _ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ALICE, **{**FORM, **change}))
    assert field in refused.value.errors and count(url) == 0 and providers.tested == []


def test_only_staff_add_mailboxes(parts):
    service, *_ = parts
    with pytest.raises(PermissionError):
        run(service.add(ADMIN, **FORM))


def test_staff_never_reach_each_others_mailboxes(parts):
    service, *_ = parts
    row = run(service.add(ALICE, **FORM))
    assert run(service.get_for_staff(ALICE, row.uuid)).uuid == row.uuid
    with pytest.raises(LookupError):
        run(service.get_for_staff(BOB, row.uuid))
    with pytest.raises(LookupError):
        run(service.set_active(BOB, row.uuid, False))
    assert run(service.list_for_staff(BOB)) == [] and [m.uuid for m in run(service.list_for_staff(ALICE))] == [row.uuid]


def test_an_empty_secret_on_edit_keeps_the_stored_one_and_retests_with_it(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **FORM))
    run(service.update(ALICE, row.uuid, **{**FORM, "name": "Renamed", "secret": ""}))
    assert providers.tested[-1].secret == SECRET
    assert run(service.open_secret(run(service.get_for_staff(ALICE, row.uuid)))) == SECRET
    assert run(service.get_for_staff(ALICE, row.uuid)).name == "Renamed"


def test_a_new_secret_on_edit_replaces_the_old(parts):
    service, _, _, _ = parts
    row = run(service.add(ALICE, **FORM))
    run(service.update(ALICE, row.uuid, **{**FORM, "secret": "brand-new-secret"}))
    assert run(service.open_secret(run(service.get_for_staff(ALICE, row.uuid)))) == "brand-new-secret"


def test_a_failed_test_on_edit_changes_nothing(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **FORM))
    providers.fail = "Could not reach the mail server or open the inbox."
    with pytest.raises(Rejected):
        run(service.update(ALICE, row.uuid, **{**FORM, "name": "Renamed"}))
    assert run(service.get_for_staff(ALICE, row.uuid)).name == "Support inbox"


def test_audit_records_changes_without_the_secret(tmp_path):
    service, _, url, _, engine = build(tmp_path)
    audit = AuditService(SqlAuditRepository(create_engine_and_sessions(url.replace("sqlite:", "sqlite+aiosqlite:"))[1]))
    row = run(service.add(ALICE, **FORM))
    run(service.set_active(ALICE, row.uuid, False))
    events = run(audit.recent(10))
    assert {(e.actor, e.action) for e in events} == {("alice", "mailbox.added"), ("alice", "mailbox.disabled")}
    assert SECRET not in str([e.detail for e in events]) and SECRET not in str([e.target for e in events])
    run(engine.dispose())


def test_the_secret_never_reaches_the_logs(parts, caplog):
    service, providers, _, _ = parts
    caplog.set_level(logging.DEBUG)
    run(service.add(ALICE, **FORM))
    providers.fail = "Could not reach the mail server or open the inbox."
    with pytest.raises(Rejected):
        run(service.add(ALICE, **{**FORM, "name": "Second"}))
    assert SECRET not in caplog.text


def test_test_updates_last_status(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **FORM))
    run(service.test(ALICE, row.uuid))
    assert run(service.get_for_staff(ALICE, row.uuid)).last_status == "Connection works."
    providers.fail = "Login failed. Check the username and password."
    with pytest.raises(Rejected):
        run(service.test(ALICE, row.uuid))
    assert run(service.get_for_staff(ALICE, row.uuid)).last_status == "Login failed. Check the username and password."


def test_a_pop3_mailbox_is_tested_and_saved_as_pop3(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **FORM | {"provider_kind": "pop3", "port": 995}))
    assert row.provider_kind == "pop3" and providers.kinds == ["pop3"]


def test_an_unknown_protocol_is_refused(parts):
    service, providers, _, _ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ALICE, **FORM | {"provider_kind": "smtp"}))
    assert "provider_kind" in refused.value.errors and providers.tested == []


LOCAL = dict(name="My computer", host="", port=0, security="", username="me@company.com", secret="",
             provider_kind="local")


def test_a_local_mailbox_needs_only_a_name_and_an_address_and_connects_to_nothing(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **LOCAL))
    assert (row.provider_kind, row.host, row.port, row.security, row.username) == \
        ("local", "", 0, "none", "me@company.com")
    connection = run(service.connection_for(row))
    assert connection.secret == "" and providers.tested == []


@pytest.mark.parametrize("address", ["me", "", "me@", "a b@company.com"])
def test_a_local_mailbox_needs_an_email_address(parts, address):
    service, _, url, _ = parts
    with pytest.raises(Rejected) as refused:
        run(service.add(ALICE, **{**LOCAL, "username": address}))
    assert list(refused.value.errors) == ["username"] and count(url) == 0


def test_a_local_mailbox_is_edited_and_tested_without_connecting(parts):
    service, providers, _, _ = parts
    row = run(service.add(ALICE, **LOCAL))
    run(service.update(ALICE, row.uuid, **{**LOCAL, "name": "Laptop"}))
    run(service.test(ALICE, row.uuid))
    assert run(service.get_for_staff(ALICE, row.uuid)).name == "Laptop" and providers.tested == []


def test_changing_a_local_mailbox_to_imap_needs_a_password(parts):
    service, *_ = parts
    row = run(service.add(ALICE, **LOCAL))
    with pytest.raises(Rejected) as refused:
        run(service.update(ALICE, row.uuid, **{**FORM, "secret": ""}))
    assert "secret" in refused.value.errors


def test_the_scheduler_never_picks_up_a_local_mailbox(parts):
    service, *_ = parts
    imap = run(service.add(ALICE, **FORM))
    run(service.add(ALICE, **LOCAL))
    sources = PipelineSources.__new__(PipelineSources)  # due() reads only the mailboxes
    sources._mailboxes = service._repository
    assert [m.uuid for m in run(sources.due(datetime.now(UTC)))] == [imap.uuid]
