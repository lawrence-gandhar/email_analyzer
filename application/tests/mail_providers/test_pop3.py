"""The POP3 adapter only retrieves mail, and never leaks the secret."""

import poplib

import pytest

from app.mail_providers.base import Connection, ProviderError, build_provider
from app.mail_providers.pop3 import Pop3Provider

CONN = Connection("pop.example.com", 995, "ssl", "me@example.com", "s3cret-password")


def mail(subject: str, message_id: str | None = "<m@example.com>") -> list[bytes]:
    lines = [b"From: Bob <bob@example.com>", b"Subject: " + subject.encode(), b"Date: Fri, 02 Jan 2026 03:04:05 +0000"]
    if message_id:
        lines.append(b"Message-ID: " + message_id.encode())
    return lines + [b"Content-Type: text/plain; charset=utf-8", b"", b"plain body"]


class FakeDrop:
    def __init__(self, messages=(), login_error=None):
        self.messages, self.login_error, self.calls = list(messages), login_error, []

    def user(self, name):
        self.calls.append(("user", name))

    def pass_(self, secret):
        if self.login_error:
            raise self.login_error
        self.calls.append(("pass",))

    def list(self):
        return b"+OK", [f"{n} 100".encode() for n in range(1, len(self.messages) + 1)], 0

    def retr(self, number):
        self.calls.append(("retr", number))
        return b"+OK", self.messages[number - 1], 0

    def top(self, number, lines):
        return b"+OK", [line for line in self.messages[number - 1] if line != b"" ][:5], 0

    def quit(self):
        self.calls.append(("quit",))


def provider(drop) -> Pop3Provider:
    return Pop3Provider(CONN, connect=lambda conn: drop)


def test_it_is_built_for_the_pop3_kind():
    assert isinstance(build_provider("pop3", CONN), Pop3Provider)


def test_test_connection_signs_in_and_out():
    drop = FakeDrop()
    provider(drop).test_connection()
    assert ("user", "me@example.com") in drop.calls and drop.calls[-1] == ("quit",)


def test_bad_login_does_not_leak_the_secret():
    drop = FakeDrop(login_error=poplib.error_proto("-ERR bad s3cret-password"))
    with pytest.raises(ProviderError) as error:
        provider(drop).test_connection()
    assert "s3cret-password" not in str(error.value) and "username and password" in str(error.value)
    assert drop.calls[-1] == ("quit",)


def test_an_unreachable_server_raises_provider_error():
    def refuse(conn):
        raise OSError("refused s3cret-password")

    with pytest.raises(ProviderError) as error:
        Pop3Provider(CONN, connect=refuse).test_connection()
    assert "s3cret-password" not in str(error.value)


def test_first_run_reads_the_newest_messages_oldest_first():
    drop = FakeDrop([mail(f"S{n}", f"<{n}@x>") for n in range(1, 6)])
    got = provider(drop).fetch(None, 3)
    assert [m.uid for m in got] == [3, 4, 5] and got[0].subject == "S3" and got[0].message_id == "<3@x>"
    assert got[0].sender == "Bob <bob@example.com>" and got[0].text.strip() == "plain body" and got[0].date.year == 2026


def test_later_runs_read_only_what_is_after_the_last_position():
    drop = FakeDrop([mail(f"S{n}", f"<{n}@x>") for n in range(1, 6)])
    assert [m.uid for m in provider(drop).fetch(3, 10)] == [4, 5]
    assert provider(FakeDrop([mail("S1")])).fetch(1, 10) == []


def test_a_shrunk_maildrop_is_read_again_from_the_newest():
    drop = FakeDrop([mail("S1", "<1@x>"), mail("S2", "<2@x>")])
    assert [m.uid for m in provider(drop).fetch(50, 10)] == [1, 2]


def test_a_missing_message_id_gets_a_stable_one():
    first = provider(FakeDrop([mail("Hi", None)])).fetch(None, 5)[0].message_id
    again = provider(FakeDrop([mail("Hi", None)])).fetch(None, 5)[0].message_id
    assert first.startswith("hash:") and first == again


def test_nothing_is_deleted():
    drop = FakeDrop([mail("S1")])
    provider(drop).fetch(None, 5)
    assert not any(call[0] in ("dele", "rset") for call in drop.calls)


def test_find_matches_the_message_id_and_fetches_that_message_whole():
    drop = FakeDrop([mail("one", "<1@x>"), mail("two", "<2@x>"), mail("three", "<3@x>")])
    found = provider(drop).find("<2@x>")
    assert found.subject == "two" and found.uid == 2 and ("retr", 2) in drop.calls and ("retr", 3) not in drop.calls
    assert provider(FakeDrop([mail("one", "<1@x>")])).find("<nope@x>") is None
