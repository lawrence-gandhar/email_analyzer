"""Reading a folder's headers and the Sent folder, still without changing anything."""

from datetime import date, datetime
from types import SimpleNamespace

from app.mail_providers.base import Connection
from app.mail_providers.imap import ImapProvider
from app.mail_providers.pop3 import Pop3Provider
from tests.mail_providers.fake_imap import FakeEmail, FakeMailbox

CONN = Connection("imap.example.com", 993, "ssl", "me@example.com", "pw")


class Headers(FakeEmail):
    extra: dict = {}

    @property
    def headers(self):
        return {**super().headers, **self.extra}


def box_with(emails, folders=(("INBOX", ()), ("Sent", ()))):
    box = FakeMailbox(emails)
    box.folder.list = lambda: [SimpleNamespace(name=n, flags=f) for n, f in folders]
    box.folder.status = lambda name, options: {"UIDVALIDITY": 7}
    box.uids = lambda criteria: [str(e.uid) for e in box.emails]
    return box


def provider(box):
    return ImapProvider(CONN, connect=lambda conn: box)


def test_the_sent_folder_is_found_by_its_flag_first_then_by_name():
    box = box_with([FakeEmail(1)], folders=(("INBOX", ()), ("Sent", ()), ("Outgoing", ("\\Sent",))))
    assert provider(box).list_uids("sent", date(2026, 1, 1)) == ("7", [1])
    assert ("select", "Outgoing", True) in box.calls
    for name in ("Sent Items", "INBOX.Sent", "Sent Mail"):
        box = box_with([FakeEmail(1)], folders=(("INBOX", ()), (name, ())))
        provider(box).list_uids("sent", date(2026, 1, 1))
        assert ("select", name, True) in box.calls


def test_no_sent_folder_gives_nothing():
    box = box_with([FakeEmail(1)], folders=(("INBOX", ()),))
    assert provider(box).list_uids("sent", date(2026, 1, 1)) is None


def test_headers_carry_recipients_thread_and_automation_and_nothing_is_marked_read():
    email = Headers(3, message_id="<r@x>")
    email.extra = {"to": ("Ann <ann@acme.com>, b@acme.com",), "cc": ("c@acme.com",), "in-reply-to": ("<p@x>",),
                   "references": ("<root@x> <p@x>",), "list-id": ("<news.acme.com>",)}
    box = box_with([email])
    [found] = provider(box).fetch_uids("inbox", [3], full=False)
    assert found.to == ("ann@acme.com", "b@acme.com") and found.cc == ("c@acme.com",)
    assert found.in_reply_to == "<p@x>" and found.references == ("<root@x>", "<p@x>")
    assert found.automated is True
    assert all(call[1] is False for call in box.calls if call[0] == "fetch") and box.mutating_calls() == []


class FakePop:
    def __init__(self, messages):
        self.messages, self.calls = messages, []

    def user(self, name): ...
    def pass_(self, secret): ...
    def quit(self): ...

    def list(self):
        return (b"+OK", [b""] * len(self.messages), 0)

    def top(self, number, lines):
        self.calls.append(("top", number))
        return (b"+OK", self.messages[number - 1].split(b"\r\n"), 0)

    def retr(self, number):
        self.calls.append(("retr", number))
        return (b"+OK", self.messages[number - 1].split(b"\r\n"), 0)


def test_pop3_reads_inbox_headers_only_and_has_no_sent_folder():
    box = FakePop([b"Message-ID: <1@x>\r\nFrom: a@acme.com\r\nTo: me@example.com\r\nDate: Mon, 5 Jan 2026 10:00:00 +0000\r\n"])
    pop = Pop3Provider(CONN, connect=lambda conn: box)
    assert pop.list_uids("sent", date(2026, 1, 1)) is None
    assert pop.list_uids("inbox", date(2026, 1, 1)) == ("", [1])
    [found] = pop.fetch_uids("inbox", [1], full=False)
    assert found.to == ("me@example.com",) and found.date == datetime.fromisoformat("2026-01-05T10:00:00+00:00")
    assert ("retr", 1) not in box.calls


def sent_box(*uids):
    return box_with([FakeEmail(uid, message_id=f"<{uid}@x>") for uid in uids])


def test_the_first_sent_fetch_takes_the_newest_in_order():
    assert [m.uid for m in provider(sent_box(1, 2, 3, 4, 5)).fetch_sent(None, 3)] == [3, 4, 5]


def test_later_sent_fetches_resume_after_the_bookmark_oldest_first():
    found = provider(sent_box(1, 2, 3, 4, 5)).fetch_sent(2, 2)
    assert [(m.uid, m.text) for m in found] == [(3, "plain body"), (4, "plain body")]
    assert provider(sent_box(1, 2)).fetch_sent(2, 10) == []


def test_a_renumbered_sent_folder_is_read_as_new():
    assert [m.uid for m in provider(sent_box(1, 2, 3)).fetch_sent(90, 2)] == [2, 3]


def test_no_sent_folder_or_pop3_gives_no_sent_mail():
    box = box_with([FakeEmail(1)], folders=(("INBOX", ()),))
    assert provider(box).fetch_sent(None, 10) == []
    assert Pop3Provider(CONN, connect=lambda conn: FakePop([])).fetch_sent(None, 10) == []
