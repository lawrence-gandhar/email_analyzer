"""History follows the list: under the client's name when an address is added, back when it is taken off."""

from datetime import UTC, datetime

from app.actions.models import Action
from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from tests.clients.helpers import add_client, all_of, run, store
from tests.conftest import STAFF_PASSWORD, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id
from tests.test_staff_auth import add_staff

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def history(web) -> str:
    """Alice has a mailbox that recorded one email from ann@acme.com, with everything found in it."""
    add_staff(web, "alice")
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    box = mailbox_id(web)
    store(web, MailMessage(mailbox_id=box, message_id="<1>", thread_key="<1>", direction="in", client="acme.com",
                           sent_at=NOW, contact="ann@acme.com", recipients=""),
          OpenLoop(mailbox_id=box, fingerprint="f1", loop_kind="question", client="acme.com", thread_key="<1>",
                   message_id="<1>", result_id="r1", quote="where?", opened_at=NOW),
          Observation(mailbox_id=box, fingerprint="o1", kind="budget", client="acme.com", message_id="<1>",
                      result_id="r1", quote="40k", observed_at=NOW),
          Action(mailbox_id=box, client="acme.com", rule="reply", reason="waiting", evidence_at=NOW),
          OpportunityDecision(mailbox_id=box, client="acme.com", owner="alice"),
          Contact(client="acme.com", address="ann@acme.com", role="user"))
    return box


def clients(web) -> set[str]:
    return {row.client for model in (MailMessage, OpenLoop, Observation, Action, OpportunityDecision, Contact)
            for row in all_of(web, model)}


def test_adding_a_client_moves_its_history_under_the_name(web):
    history(web)
    add_client(web)
    assert clients(web) == {"Acme"}


def test_a_new_name_follows_and_taking_the_address_off_goes_back(web):
    history(web)
    row = add_client(web)
    edit = web.app.state.client_service.edit
    run(web, edit, "alice", row.uuid, "Acme Ltd", "ann@acme.com", "20", "days")
    assert clients(web) == {"Acme Ltd"}
    run(web, edit, "alice", row.uuid, "Acme Ltd", "other@acme.com", "20", "days")
    assert clients(web) == {"acme.com"}


def test_what_was_decided_stays_while_other_mail_keeps_the_old_name(web):
    box = history(web)
    store(web, MailMessage(mailbox_id=box, message_id="<2>", thread_key="<2>", direction="in", client="acme.com",
                           sent_at=NOW, contact="bill@acme.com", recipients=""))
    add_client(web)
    assert [row.client for row in all_of(web, MailMessage)] == ["Acme", "acme.com"]
    assert all_of(web, OpenLoop)[0].client == "Acme"
    assert all_of(web, Action)[0].client == "acme.com"


def test_another_persons_history_is_left_alone(web):
    history(web)
    add_client(web, owner="bob")
    assert clients(web) == {"acme.com"}
