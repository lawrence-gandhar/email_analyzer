"""A mailbox port and a fetching provider for the service tests."""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.clientbook import Book
from app.mail_providers.base import Connection, ProviderError, RawEmail
from app.filters.rules import matches
from app.pipeline.service import RuleSet
from app.promptspec import built_in


def mail(uid: int, subject: str = "Refund", sender: str = "bob@example.com") -> RawEmail:
    return RawEmail(uid=uid, message_id=f"<{uid}@x>", subject=subject, sender=sender, date=datetime(2026, 1, 1, tzinfo=UTC),
                    text=f"body {uid}", html=None)


class FakeSources:
    """The few things the run service needs from mailboxes and filters, kept in memory."""

    def __init__(self, rules=None, **mailbox) -> None:
        self.mailbox = SimpleNamespace(uuid="m1", owner_username="alice", name="Support", host="imap.example.com", port=993, username="support@example.com", provider_kind="imap", last_uid=None, last_sent_uid=None,
                                       last_status="", last_run_at=None, is_active=True, interval_minutes=15,
                                       **mailbox)
        self.rule_rows = [SimpleNamespace(field="subject", match="contains", value="refund", is_enabled=True)] \
            if rules is None else rules
        self.prompt_set = built_in()
        self.sent, self.tracked, self.records, self.seen = [], 0, [], []
        self.client_book = Book()

    async def book(self, row) -> Book:
        return self.client_book

    async def found(self, row, records) -> None:
        self.records += records

    async def noticed(self, row, records) -> None:
        self.seen += records

    async def track(self, row, provider) -> list:
        self.tracked += 1
        return self.sent

    async def get(self, mailbox_id):
        return self.mailbox if mailbox_id == self.mailbox.uuid else None

    async def connection(self, row):
        return Connection("imap.example.com", 993, "ssl", "u", "p")

    async def rules(self, mailbox_id) -> RuleSet:
        return self.rule_rows

    async def record(self, mailbox_id, **values):
        for name, value in values.items():
            setattr(self.mailbox, name, value)

    async def due(self, now):
        return [self.mailbox] if self.mailbox.is_active else []

    async def prompts(self, mailbox_id):
        return self.prompt_set

    def matches(self, email, rules, sent: bool = False) -> bool:
        return matches(email, rules, sent)


class FetchingProvider:
    """A provider factory over a fixed inbox; remembers what it was asked."""

    def __init__(self, inbox: list[RawEmail], sent: list[RawEmail] = ()) -> None:
        self.inbox, self.asked, self.error = inbox, [], None
        self.sent, self.sent_error = list(sent), None

    def __call__(self, kind, connection):
        outer = self

        class Provider:
            def fetch(self, since_uid, limit):
                outer.asked.append(since_uid)
                if outer.error:
                    raise ProviderError(outer.error)
                return [m for m in outer.inbox if since_uid is None or m.uid > since_uid][:limit]

            def fetch_sent(self, since_uid, limit):
                if outer.sent_error:
                    raise ProviderError(outer.sent_error)
                return [m for m in outer.sent if since_uid is None or m.uid > since_uid][:limit]

            def find(self, message_id):
                return next((m for m in outer.inbox if m.message_id == message_id), None)

        return Provider()
