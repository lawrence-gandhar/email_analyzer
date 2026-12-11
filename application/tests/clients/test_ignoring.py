"""Saving a rule shows what it matches in what is stored, then deletes exactly that."""

import json

import pytest

from app.companion.models import CompanionMessage
from app.ledger.models import MailMessage
from app.mailboxes.models import Mailbox
from app.pipeline.models import ClearedUsage, PipelineResult
from app.retention import Busy
from app.runstate import RUNNING
from tests.clients.helpers import add_client, all_of, db, run, store
from tests.clients.test_rekey import history
from tests.clients.test_retention import NOW, result

SHOP = [("domain", "shop.com")]


def line(box, message_id, client, direction="in", contact="", recipients="") -> MailMessage:
    return MailMessage(mailbox_id=box, message_id=message_id, thread_key=message_id, direction=direction,
                       client=client, sent_at=NOW, contact=contact, recipients=recipients)


def world(web) -> str:
    box = history(web)  # one email of ann@acme.com with everything found in it
    store(web, result(box),
          result(box, "<2>", "Shop <mailer@shop.com>"), line(box, "<2>", "shop.com", contact="mailer@shop.com"),
          line(box, "<3>", "news.shop.com"),  # recorded before addresses were kept
          CompanionMessage(mailbox_id=box, folder="inbox", message_id="<2>", sender="mailer@shop.com", sent_at=NOW),
          # we wrote to the shop and to a real person at once
          line(box, "<4>", "shop.com", "out", recipients="mailer@shop.com"),
          CompanionMessage(mailbox_id=box, folder="sent", message_id="<4>", sender="support@example.com",
                           recipients_to=json.dumps(["mailer@shop.com", "bob@real.com"]), sent_at=NOW))
    return box


def left(web, model) -> set[str]:
    return {row.message_id for row in all_of(web, model)}


def ignoring(web):
    return web.app.state.ignoring


def test_the_preview_says_what_will_go_and_changes_nothing(web):
    world(web)
    found = run(web, ignoring(web).find, "alice", SHOP)
    assert {message for _, message in found.emails} == {"<2>", "<3>"}
    assert found.addresses == ["mailer@shop.com"] and found.clients == ["news.shop.com"]
    assert found.still_read == [] and left(web, MailMessage) == {"<1>", "<2>", "<3>", "<4>"}


def test_adding_a_rule_deletes_what_it_matched_and_keeps_the_cost(web):
    world(web)
    assert run(web, ignoring(web).add, "alice", SHOP) == 2
    assert left(web, MailMessage) == {"<1>", "<4>"} and left(web, PipelineResult) == {"<1>"}
    assert left(web, CompanionMessage) == {"<4>"} and len(all_of(web, ClearedUsage)) == 1
    assert [(r.kind, r.value) for r in run(web, web.app.state.ignore_service.all, "alice")] == SHOP


def test_an_added_client_is_left_alone_and_named(web):
    world(web)
    add_client(web, emails="ann@acme.com")
    found = run(web, ignoring(web).find, "alice", [("domain", "acme.com")])
    assert not found.emails and found.still_read == ["Acme"]


def test_the_mailbox_bookmarks_stay_where_they_are(web):
    world(web)
    with db(web) as session:
        session.query(Mailbox).one().last_uid = 9
        session.commit()
    run(web, ignoring(web).add, "alice", SHOP)
    assert all_of(web, Mailbox)[0].last_uid == 9


def test_deleting_waits_for_a_run_and_saves_nothing(web):
    world(web)
    with db(web) as session:
        mailbox = session.query(Mailbox).one()
        mailbox.last_status, mailbox.last_run_at = RUNNING, __import__("datetime").datetime.now(
            __import__("datetime").UTC)
        session.commit()
    with pytest.raises(Busy):
        run(web, ignoring(web).add, "alice", SHOP)
    assert run(web, web.app.state.ignore_service.all, "alice") == []
    assert run(web, ignoring(web).add, "alice", [("domain", "nothing.com")]) == 0  # nothing to delete


def test_what_is_typed_is_checked(web):
    from ai_kit.errors import Rejected

    parse = web.app.state.ignore_service.parse
    assert parse("Mailer@Shop.com, @microsoft.com\nexample.org", "no-?reply\n") == [
        ("address", "mailer@shop.com"), ("domain", "microsoft.com"), ("domain", "example.org"), ("pattern", "no-?reply")]
    for entries, pattern, field in (("not an entry", "", "entries"), ("", "(", "pattern"), ("", ".*", "pattern"),
                                    ("", "x" * 201, "pattern"), ("", "", "entries")):
        with pytest.raises(Rejected) as refusal:
            parse(entries, pattern)
        assert field in refusal.value.errors, (entries, pattern)
