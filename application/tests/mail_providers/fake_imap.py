"""An in-process stand-in for imap_tools.MailBox that records everything done to it."""

from dataclasses import dataclass, field
from datetime import datetime

from imap_tools import MailboxLoginError


@dataclass
class FakeEmail:
    uid: int
    subject: str = "Hello"
    from_: str = "Bob <bob@example.com>"
    message_id: str | None = "<m1@example.com>"
    text: str = "plain body"
    html: str = ""
    date: datetime = field(default_factory=lambda: datetime(2026, 1, 2, 3, 4, 5))

    @property
    def headers(self) -> dict:
        return {"message-id": (self.message_id,)} if self.message_id else {}

    @property
    def from_values(self):
        return type("Address", (), {"full": self.from_})()

    @property
    def date_str(self) -> str:
        return self.date.isoformat()


class FakeFolder:
    def __init__(self, box):
        self._box = box

    def set(self, name, readonly=False):
        self._box.calls.append(("select", name, readonly))


class FakeMailbox:
    def __init__(self, emails=(), login_error: Exception | None = None):
        self.emails, self.login_error, self.calls = list(emails), login_error, []
        self.folder = FakeFolder(self)

    def login(self, username, password, initial_folder="INBOX"):
        self.calls.append(("login", username, initial_folder))
        if self.login_error:
            raise self.login_error
        return self

    def fetch(self, criteria="ALL", *, limit=None, mark_seen=True, reverse=False, bulk=False, uid_list=None, **_):
        self.calls.append(("fetch", mark_seen, reverse, limit))
        found = sorted(self.emails, key=lambda e: e.uid, reverse=reverse)
        if uid_list is not None:
            found = [e for e in found if str(e.uid) in uid_list]
        return iter(found[:limit] if limit else found)

    def logout(self):
        self.calls.append(("logout",))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.logout()

    def mutating_calls(self):
        return [c for c in self.calls if c[0] not in {"login", "select", "fetch", "logout"}]


def login_failure(text="secret-in-server-reply") -> MailboxLoginError:
    return MailboxLoginError((text, text), None)
