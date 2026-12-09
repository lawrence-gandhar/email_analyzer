"""What every mail provider offers. IMAP and POP3 today; Gmail and Microsoft 365 add an adapter each."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

Security = Literal["ssl", "starttls", "none"]


class ProviderError(Exception):
    """A mailbox problem in words that are safe to show: never the secret, never the server's own text."""


@dataclass(frozen=True)
class Connection:
    host: str
    port: int
    security: Security
    username: str
    secret: str = field(repr=False)


@dataclass(frozen=True)
class RawEmail:
    uid: int
    message_id: str
    subject: str
    sender: str
    date: datetime | None
    text: str | None
    html: str | None


class MailProvider(Protocol):
    def test_connection(self) -> None:
        """Raise ProviderError unless the mailbox can be signed in to."""

    def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        """Emails with a UID above `since_uid`, oldest first, at most `limit`.

        With no `since_uid` (a first run) the newest `limit` emails, still oldest first."""

    def find(self, message_id: str) -> RawEmail | None:
        """The email with this Message-ID, or None when it is no longer in the mailbox."""


def build_provider(kind: str, connection: Connection) -> MailProvider:
    if kind == "imap":
        from app.mail_providers.imap import ImapProvider

        return ImapProvider(connection)
    if kind == "pop3":
        from app.mail_providers.pop3 import Pop3Provider

        return Pop3Provider(connection)
    raise ProviderError(f"The mail provider '{kind}' is not supported yet.")
