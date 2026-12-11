"""Every place mail is read keeps to the client list."""

import asyncio

from app.clientbook import Book
from app.clients.models import Client
from app.ledger.repository import LedgerRepository
from app.ledger.service import LedgerService
from tests.companion.test_intake import App, mail as uploaded, other
from tests.ledger.test_service import NOW, OURS, Provider, box, mail as ledger_mail, rows, sessions  # noqa: F401
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_service import count, run, service
from tests.clients.helpers import add_client, all_of, db


def listed(address="bob@example.com", status="active") -> Book:
    names = {address: "Acme"}
    return Book(names, frozenset({address}) if status == "active" else frozenset(),
                frozenset() if status == "active" else frozenset({address}))


def test_an_active_client_is_read_with_no_rules(sessions):
    sources = FakeSources(rules=[])
    sources.client_book = listed()
    summary = run(service(sessions, sources, FetchingProvider([mail(1, "Hello"), mail(2, "Hi", "z@z.com")]))
                  .run_mailbox("m1"))
    assert (summary.matched, summary.done) == (1, 1)


def test_a_blocked_client_is_not_analyzed_though_a_rule_matches(sessions):
    sources = FakeSources()
    sources.client_book = listed(status="inactive")
    summary = run(service(sessions, sources, FetchingProvider([mail(1)])).run_mailbox("m1"))
    assert (summary.fetched, summary.matched, count(sessions)) == (1, 0, 0)
    assert sources.mailbox.last_uid == 1


def test_a_blocked_client_is_not_analyzed_again(sessions):
    sources = FakeSources()
    provider = FetchingProvider([mail(1)])
    svc = service(sessions, sources, provider)
    run(svc.run_mailbox("m1"))
    sources.client_book = listed(status="inactive")
    llm_calls = svc._llm.count()
    run(svc.analyze_one("m1", "", "<1@x>"))
    assert svc._llm.count() == llm_calls


def test_a_blocked_clients_sent_mail_is_not_analyzed(sessions):
    sources = FakeSources(rules=None)
    sources.client_book = listed("ann@client.com", "inactive")
    sent = mail(3, "Refund", "support@example.com")
    sent = type(sent)(**{**sent.__dict__, "to": ("ann@client.com",)})
    run(service(sessions, sources, FetchingProvider([], [sent])).run_mailbox("m1"))
    assert count(sessions) == 0


def ledger_sync(sessions, provider, book):
    return asyncio.run(LedgerService(LedgerRepository(sessions)).sync(box(), provider, OURS, NOW, book=book))


def test_the_ledger_records_nothing_of_a_blocked_client(sessions):
    ledger_sync(sessions, Provider([ledger_mail(1)]), listed("bob@acme.com", "inactive"))
    assert rows(sessions) == []


def test_the_ledger_files_a_listed_address_under_the_name(sessions):
    ledger_sync(sessions, Provider([ledger_mail(1)], [ledger_mail(2, "me@agency.com", ("x@acme.com", "bob@acme.com"))]),
                listed("bob@acme.com"))
    assert sorted((row.direction, row.client, row.contact, row.recipients) for row in rows(sessions)) == [
        ("in", "Acme", "bob@acme.com", ""), ("out", "Acme", "", "bob@acme.com")]


def test_a_companion_batch_keeps_nothing_of_a_blocked_client(web, queue):
    app = App(web, queue)
    before = app.config()["rules_version"]
    add_client(web, emails="ann@client.com")
    row, = all_of(web, Client)
    assert app.config()["rules_version"] != before
    with db(web) as session:
        session.get(Client, row.id).status = "inactive"
        session.commit()
    assert app.send(uploaded()).json() == {"accepted": 0, "matched": 0, "duplicates": 0}
    assert app.rows() == []


def test_a_companion_batch_reads_an_active_client_with_no_rules(web, queue):
    app = App(web, queue, rule=False)
    assert app.config()["accepting"] is False
    add_client(web, emails="zed@elsewhere.com")
    assert app.config()["accepting"] is True
    assert app.send(other()).json()["matched"] == 1
    assert app.rows()[0]["body_text"] == "secret words"


def test_what_the_rules_raise_is_left_alone_for_a_client_who_is_off(web):
    from datetime import UTC, datetime

    from app.actions.models import Action
    from tests.clients.helpers import store
    from tests.clients.test_rekey import history

    box = history(web)
    held = {"acme.com"}
    run_ = web.blocking_portal.call
    run_(lambda: web.app.state.action_service.refresh(box, "alice", {}, held=held))
    assert [row.status for row in all_of(web, Action)] == ["open"]
