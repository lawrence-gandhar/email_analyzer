"""The IMAP adapter reads mail without changing it, and never leaks the secret."""

from datetime import datetime

import pytest

from app.mail_providers.base import Connection, ProviderError, RawEmail, build_provider
from app.mail_providers.imap import ImapProvider
from tests.mail_providers.fake_imap import FakeEmail, FakeMailbox, login_failure

CONN = Connection("imap.example.com", 993, "ssl", "me@example.com", "s3cret-password")


def provider(box: FakeMailbox) -> ImapProvider:
    return ImapProvider(CONN, connect=lambda conn: box)


def test_test_connection_ok_logs_in_and_out():
    box = FakeMailbox()
    provider(box).test_connection()
    assert ("login", "me@example.com", None) in box.calls and ("logout",) in box.calls


def test_bad_login_raises_provider_error_without_the_secret():
    box = FakeMailbox(login_error=login_failure("rejected s3cret-password"))
    with pytest.raises(ProviderError) as error:
        provider(box).test_connection()
    assert "s3cret-password" not in str(error.value) and "me@example.com" not in str(error.value)
    assert "username and password" in str(error.value)


def test_a_network_failure_raises_provider_error():
    def refuse(conn):
        raise OSError("connection refused for s3cret-password")

    with pytest.raises(ProviderError) as error:
        ImapProvider(CONN, connect=refuse).test_connection()
    assert "s3cret-password" not in str(error.value)


def test_fetch_returns_only_uids_above_since_oldest_first():
    box = FakeMailbox([FakeEmail(uid=u, message_id=f"<{u}@x>") for u in (5, 3, 9, 7)])
    found = provider(box).fetch(since_uid=5, limit=10)
    assert [e.uid for e in found] == [7, 9]


def test_first_fetch_takes_the_newest_up_to_the_limit_in_order():
    box = FakeMailbox([FakeEmail(uid=u, message_id=f"<{u}@x>") for u in range(1, 8)])
    assert [e.uid for e in provider(box).fetch(since_uid=None, limit=3)] == [5, 6, 7]


def test_later_fetches_take_the_oldest_first_so_none_are_skipped():
    box = FakeMailbox([FakeEmail(uid=u, message_id=f"<{u}@x>") for u in range(1, 8)])
    assert [e.uid for e in provider(box).fetch(since_uid=2, limit=3)] == [3, 4, 5]


def test_fetch_is_read_only():
    box = FakeMailbox([FakeEmail(uid=1)])
    provider(box).fetch(since_uid=None, limit=10)
    assert ("select", "INBOX", True) in box.calls
    assert all(c[1] is False for c in box.calls if c[0] == "fetch")  # mark_seen=False
    assert box.mutating_calls() == []


def test_fields_are_mapped():
    box = FakeMailbox([FakeEmail(uid=4, subject="Invoice", from_="Ann <ann@acme.com>", message_id="<abc@acme>",
                                 text="body", html="<p>body</p>", date=datetime(2026, 3, 4, 5, 6))])
    [email] = provider(box).fetch(None, 10)
    assert email == RawEmail(uid=4, message_id="<abc@acme>", subject="Invoice", sender="Ann <ann@acme.com>",
                             date=datetime(2026, 3, 4, 5, 6), text="body", html="<p>body</p>")


def test_missing_message_id_uses_a_stable_hash():
    box = FakeMailbox([FakeEmail(uid=2, message_id=None)])
    first = provider(box).fetch(None, 10)[0].message_id
    second = provider(box).fetch(None, 10)[0].message_id
    assert first == second and first.startswith("hash:") and len(first) > 10


def test_different_messages_without_ids_get_different_hashes():
    box = FakeMailbox([FakeEmail(uid=1, message_id=None), FakeEmail(uid=2, message_id=None)])
    ids = {e.message_id for e in provider(box).fetch(None, 10)}
    assert len(ids) == 2


def test_html_only_message_has_html_and_no_text():
    box = FakeMailbox([FakeEmail(uid=1, text="", html="<b>hi</b>")])
    [email] = provider(box).fetch(None, 10)
    assert email.text is None and email.html == "<b>hi</b>"


def test_an_unparseable_date_becomes_none():
    box = FakeMailbox([FakeEmail(uid=1, date=datetime(1900, 1, 1))])
    assert provider(box).fetch(None, 10)[0].date is None


def test_unknown_kind_raises():
    with pytest.raises(ProviderError):
        build_provider("gmail", CONN)


def test_build_provider_returns_the_imap_adapter():
    assert isinstance(build_provider("imap", CONN), ImapProvider)


def test_find_returns_the_email_with_that_message_id_only():
    box = FakeMailbox([FakeEmail(1, message_id="<a@x>"), FakeEmail(2, "Second", message_id="<b@x>")])
    assert provider(box).find("<b@x>").subject == "Second"
    assert provider(box).find("<none@x>") is None
    assert provider(box).find("hash:abc") is None  # an email without a Message-ID cannot be searched for
