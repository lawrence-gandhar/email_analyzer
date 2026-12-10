"""The ledger: who wrote to whom and when, and never what."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ledger.models import MailMessage
from app.ledger.repository import LedgerRepository
from app.ledger.service import LedgerService
from app.mail_providers.base import RawEmail

NOW = datetime(2026, 6, 1, tzinfo=UTC)
OURS = frozenset({"agency.com"})


def mail(uid, sender="bob@acme.com", to=("me@agency.com",), days=10, **extra):
    return RawEmail(uid=uid, message_id=extra.pop("message_id", f"<{uid}@x>"), subject=extra.pop("subject", "Hello"),
                    sender=sender, date=NOW - timedelta(days=days), text="the secret text", html=None, to=to, **extra)


class Provider:
    def __init__(self, inbox=(), sent=(), validity="1"):
        self.folders = {"inbox": list(inbox), "sent": None if sent is None else list(sent)}
        self.validity, self.fetched = validity, []

    def list_uids(self, folder, since):
        found = self.folders[folder]
        return None if found is None else (self.validity, sorted(m.uid for m in found))

    def fetch_uids(self, folder, uids, full):
        self.fetched.append((folder, list(uids), full))
        return [m for m in self.folders[folder] if m.uid in uids]


@pytest.fixture
def sessions(tmp_path):
    url = f"sqlite:///{tmp_path}/l.db"
    Base.metadata.create_all(create_engine(url))
    return async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)


def box(state="{}"):
    return SimpleNamespace(uuid="m1", username="me@agency.com", ledger_state=state)


def sync(sessions, provider, mailbox=None, **limits):
    mailbox = mailbox or box()
    found = asyncio.run(LedgerService(LedgerRepository(sessions), **limits).sync(mailbox, provider, OURS, NOW))
    mailbox.ledger_state = found.state
    return found


def rows(sessions):
    async def go():
        async with sessions() as session:
            return list((await session.scalars(select(MailMessage).order_by(MailMessage.sent_at))).all())
    return asyncio.run(go())


def test_both_folders_are_recorded_with_direction_client_and_thread(sessions):
    sent = mail(1, "me@agency.com", ("bob@acme.com",), 9, message_id="<out@x>", in_reply_to="<1@x>",
                attachments=("Proposal.pdf",), subject="Re: Hello")
    sync(sessions, Provider([mail(1)], [sent]))
    first, reply = rows(sessions)
    assert (first.direction, first.client, first.thread_key) == ("in", "acme.com", "<1@x>")
    assert (reply.direction, reply.client, reply.thread_key) == ("out", "acme.com", "<1@x>")
    assert reply.carries_quote and reply.has_attachment and not first.carries_quote
    assert not {c.name for c in MailMessage.__table__.columns} & {"subject", "body", "sender", "attachments"}


def test_internal_automated_and_undated_mail_is_left_out(sessions):
    internal = mail(1, "colleague@agency.com")
    automated = mail(2, "noreply@acme.com")
    listed = mail(3, automated=True)
    undated = RawEmail(uid=4, message_id="<4@x>", subject="s", sender="bob@acme.com", date=None, text=None, html=None)
    sync(sessions, Provider([internal, automated, listed, undated]))
    assert rows(sessions) == []


def test_history_is_read_in_batches_newest_first_and_new_mail_is_always_picked_up(sessions):
    inbox = [mail(n, days=100 - n) for n in range(1, 8)]
    provider, mailbox = Provider(inbox, []), box()
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert provider.fetched[-1] == ("inbox", [5, 6, 7], False)
    provider.folders["inbox"].append(mail(8, days=1))
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert provider.fetched[-1] == ("inbox", [8, 4, 3], False)
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert provider.fetched[-1] == ("inbox", [2, 1], False)
    assert len(rows(sessions)) == 8


def test_only_sent_mail_new_since_tracking_began_is_handed_back(sessions):
    old = mail(1, "me@agency.com", ("bob@acme.com",), 30, message_id="<old@x>")
    provider, mailbox = Provider([], [old]), box()
    assert sync(sessions, provider, mailbox).new_sent == []
    provider.folders["sent"].append(mail(2, "me@agency.com", ("bob@acme.com",), 1, message_id="<new@x>",
                                         in_reply_to="<old@x>"))
    [fresh] = sync(sessions, provider, mailbox).new_sent
    assert fresh.mail.message_id == "<new@x>" and fresh.thread_key == "<old@x>" and fresh.client == "acme.com"


def test_a_reset_folder_is_read_again_without_duplicates(sessions):
    provider, mailbox = Provider([mail(1)], []), box()
    sync(sessions, provider, mailbox)
    provider.validity = "2"
    sync(sessions, provider, mailbox)
    assert len(provider.fetched) == 2 and len(rows(sessions)) == 1


def test_a_missing_sent_folder_is_remembered(sessions):
    found = sync(sessions, Provider([mail(1)], None))
    assert found.sent_missing
    assert not sync(sessions, Provider([mail(1)], [])).sent_missing


def test_the_first_mail_into_an_empty_sent_folder_is_new_not_history(sessions):
    mailbox = box()
    sync(sessions, Provider([], []), mailbox)
    reply = mail(1, "me@agency.com", ("bob@acme.com",), 0)
    found = sync(sessions, Provider([], [reply]), mailbox)
    assert [item.mail.uid for item in found.new_sent] == [1]


def people(sessions):
    return [(row.message_id, row.contact, row.recipients, row.sent_here) for row in rows(sessions)]


def test_the_clients_addresses_are_recorded_and_ours_are_not(sessions):
    asked = mail(1, "Bob@Acme.com", ("me@agency.com", "carol@acme.com"), cc=("dan@acme.com", "eve@other.com",
                                                                              "boss@agency.com"))
    reply = mail(2, "me@agency.com", ("bob@acme.com",), 9, cc=("carol@acme.com",))
    sync(sessions, Provider([asked], [reply]))
    assert people(sessions) == [("<1@x>", "bob@acme.com", "carol@acme.com dan@acme.com", False),
                                ("<2@x>", "", "bob@acme.com carol@acme.com", True)]


def test_a_reply_also_found_in_the_inbox_is_still_one_we_sent(sessions):
    reply = mail(2, "me@agency.com", ("bob@acme.com",), 9)
    sync(sessions, Provider([reply], [reply]))
    assert [row.sent_here for row in rows(sessions)] == [True]


def forget_people(sessions, mailbox):
    """As the ledger was before addresses were recorded: rows without them and cursors that know nothing of it."""
    async def go():
        async with sessions.begin() as session:
            for row in await session.scalars(select(MailMessage)):
                row.contact, row.recipients, row.sent_here = "", None, False

    asyncio.run(go())
    state = json.loads(mailbox.ledger_state)
    for cursor in state.values():
        cursor.pop("people", None)
    mailbox.ledger_state = json.dumps(state)


def test_old_rows_get_their_addresses_from_the_headers_a_batch_at_a_time(sessions):
    inbox = [mail(n, days=20 - n) for n in range(1, 6)]
    provider, mailbox = Provider(inbox, [mail(9, "me@agency.com", ("bob@acme.com",), 2)]), box()
    sync(sessions, provider, mailbox)
    forget_people(sessions, mailbox)
    provider.fetched.clear()
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert ("inbox", [3, 4, 5], False) in provider.fetched and ("sent", [9], False) in provider.fetched
    assert sum(row.recipients is None for row in rows(sessions)) == 2
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert all(row.recipients is not None for row in rows(sessions)) and rows(sessions)[-1].sent_here
    provider.fetched.clear()
    sync(sessions, provider, mailbox, inbox_batch=3)
    assert provider.fetched == []


def test_a_mailbox_read_for_the_first_time_is_not_read_twice(sessions):
    provider = Provider([mail(1)], [])
    mailbox = box()
    sync(sessions, provider, mailbox)
    sync(sessions, provider, mailbox)
    assert provider.fetched == [("inbox", [1], False)]
