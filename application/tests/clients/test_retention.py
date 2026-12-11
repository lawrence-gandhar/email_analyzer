"""Off, on, removed, restored and deleted for good."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.accounts.service import Busy
from app.actions.models import Action
from app.clients.models import Client, ClientTrash
from app.companion.models import CompanionMessage
from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from app.pipeline.models import ClearedUsage, PipelineResult
from app.retention import Retention, TooLate
from app.runstate import RUNNING
from tests.clients.helpers import add_client, all_of, db, run, store
from tests.clients.test_rekey import history

NOW = datetime(2026, 1, 2, tzinfo=UTC)
MODELS = (PipelineResult, MailMessage, OpenLoop, Observation, Action, OpportunityDecision, Contact,
          CompanionMessage)


def result(box, message_id="<1>", sender="ann@acme.com", **extra) -> PipelineResult:
    return PipelineResult(mailbox_id=box, message_id=message_id, sender=sender, subject="Help", body="words",
                          status="done", received_at=NOW, cost=Decimal("0.5"), input_tokens=10, output_tokens=2,
                          confidence=0.9, **extra)


def removed_world(web):
    """Alice's client Acme with one email and everything found in it, beside another sender's."""
    box = history(web)
    store(web, result(box), result(box, "<9>", "zed@else.com"),
          CompanionMessage(mailbox_id=box, folder="inbox", message_id="<1>", sender="ann@acme.com", sent_at=NOW))
    with db(web) as session:
        mailbox = session.query(Mailbox).one()
        mailbox.last_uid, mailbox.last_sent_uid = 5, 3
        mailbox.ledger_state = json.dumps({"inbox": {"validity": "1", "low": 1, "high": 5, "people": "done"}})
        session.commit()
    return box, add_client(web)


def everything(web) -> list:
    return [sorted(str({c.name: str(getattr(row, c.name)).replace("+00:00", "") for c in model.__table__.columns
              if c.name != "id"}) for row in all_of(web, model)) for model in MODELS]


def retention(web, **kwargs) -> Retention:
    kept = web.app.state.retention
    return Retention(kept._sessions, kept._runs, kept._audit, **kwargs)


def test_removing_takes_everything_about_the_client_and_leaves_the_rest(web):
    _, client = removed_world(web)
    run(web, retention(web).remove, "alice", client.uuid)
    assert [row.message_id for row in all_of(web, PipelineResult)] == ["<9>"]
    for model in MODELS[1:]:
        assert all_of(web, model) == [], model
    assert [(row.cost, row.status) for row in all_of(web, ClearedUsage)] == [(Decimal("0.5"), "done")]


def test_restoring_gives_back_identical_rows_and_costs(web):
    _, client = removed_world(web)
    before = everything(web)
    uploaded = all_of(web, CompanionMessage)[0].id
    run(web, retention(web).remove, "alice", client.uuid)
    run(web, retention(web).restore, "alice", client.uuid)
    assert everything(web) == before
    assert all_of(web, CompanionMessage)[0].id == uploaded
    assert all_of(web, ClearedUsage) == [] and all_of(web, ClientTrash) == []


def test_coming_back_reads_what_arrived_meanwhile(web):
    _, client = removed_world(web)
    run(web, retention(web).deactivate, "alice", client.uuid)
    with db(web) as session:
        mailbox = session.query(Mailbox).one()
        mailbox.last_uid, mailbox.last_sent_uid = 20, 8
        session.commit()
    run(web, retention(web).reactivate, "alice", client.uuid)
    mailbox, = all_of(web, Mailbox)
    assert (mailbox.last_uid, mailbox.last_sent_uid) == (5, 3)
    assert json.loads(mailbox.ledger_state)["inbox"] == {"validity": "1", "people": "done"}


@pytest.mark.parametrize("amount, unit", [(30, "minutes"), (6, "hours"), (20, "days")])
def test_the_period_ends_when_it_says(web, amount, unit):
    _, client = removed_world(web)
    with db(web) as session:
        row = session.query(Client).one()
        row.retention_amount, row.retention_unit = amount, unit
        session.commit()
    until = run(web, retention(web, clock=lambda: NOW).remove, "alice", client.uuid)
    assert until == NOW + timedelta(**{unit: amount})
    assert run(web, retention(web, clock=lambda: until - timedelta(seconds=1)).purge_due) == 0
    with pytest.raises(TooLate):
        run(web, retention(web, clock=lambda: until).restore, "alice", client.uuid)
    assert run(web, retention(web, clock=lambda: until).purge_due) == 1
    assert all_of(web, ClientTrash) == []
    assert [row.status for row in all_of(web, Client)] == ["purged"]


def test_permanent_delete_keeps_only_the_blocked_list(web):
    _, client = removed_world(web)
    run(web, retention(web).purge, "alice", client.uuid)
    assert all_of(web, ClientTrash) == [] and all_of(web, MailMessage) == []
    book = run(web, web.app.state.client_service.book, "alice")
    assert book.blocked == {"ann@acme.com"} and book.names == {}
    with pytest.raises(LookupError):
        run(web, retention(web).restore, "alice", client.uuid)
    run(web, retention(web).add_again, "alice", client.uuid)
    assert run(web, web.app.state.client_service.book, "alice").active == {"ann@acme.com"}


def test_nothing_happens_while_a_mailbox_is_being_analyzed(web):
    _, client = removed_world(web)
    with db(web) as session:
        mailbox = session.query(Mailbox).one()
        mailbox.last_status, mailbox.last_run_at = RUNNING, datetime.now(UTC)
        session.commit()
    with pytest.raises(Busy):
        run(web, retention(web).remove, "alice", client.uuid)
    assert len(all_of(web, MailMessage)) == 1 and all_of(web, Client)[0].status == "active"


def test_another_persons_client_cannot_be_touched(web):
    _, client = removed_world(web)
    with pytest.raises(LookupError):
        run(web, retention(web).remove, "bob", client.uuid)


def test_sent_mail_is_found_by_who_it_went_to(web):
    box, client = removed_world(web)
    store(web, result(box, "<s>", "me@mine.com", direction="out", recipients="ann@acme.com"))
    run(web, retention(web).remove, "alice", client.uuid)
    assert [row.message_id for row in all_of(web, PipelineResult)] == ["<9>"]


def test_clearing_a_mailbox_empties_what_was_held_of_it(web):
    box, client = removed_world(web)
    run(web, retention(web).remove, "alice", client.uuid)
    run(web, web.app.state.clearing.clear, "alice", [box])
    assert [entry for entry in all_of(web, ClientTrash) if entry.mailbox_id] == []


def test_deleting_the_account_removes_the_list(web):
    _, client = removed_world(web)
    run(web, retention(web).remove, "alice", client.uuid)
    run(web, web.app.state.offboarding.delete, "admin", None)
    assert all_of(web, Client) == [] and all_of(web, ClientTrash) == []
