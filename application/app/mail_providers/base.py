"""What every mail provider offers. IMAP and POP3 today; Gmail and Microsoft 365 add an adapter each."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import getaddresses
from typing import Literal, Protocol

Security = Literal["ssl", "starttls", "none"]
Folder = Literal["inbox", "sent"]
_MESSAGE_ID = re.compile(r"<[^<>\s]+>")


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
    to: tuple[str, ...] = ()
    cc: tuple[str, ...] = ()
    in_reply_to: str = ""
    references: tuple[str, ...] = ()
    attachments: tuple[str, ...] = ()  # file names, only when the whole message was read
    automated: bool = False  # a mailing list or an auto-reply, by its own headers
    quote: bool | None = None  # whether it sends a quote, where that was decided before the names were dropped


def thread_headers(value: Callable[[str], str]) -> dict:
    """The recipient, thread and automation fields from a way to read one header's text."""

    def addresses(name: str) -> tuple[str, ...]:
        return tuple(address.lower() for _, address in getaddresses([value(name)]) if "@" in address)

    parents = _MESSAGE_ID.findall(value("in-reply-to"))
    submitted = value("auto-submitted").strip().lower()
    return {"to": addresses("to"), "cc": addresses("cc"), "in_reply_to": parents[0] if parents else "",
            "references": tuple(_MESSAGE_ID.findall(value("references"))),
            "automated": bool(value("list-id") or value("list-unsubscribe")) or submitted not in ("", "no")
            or value("precedence").strip().lower() in ("bulk", "list", "junk")}


class MailProvider(Protocol):
    def test_connection(self) -> None:
        """Raise ProviderError unless the mailbox can be signed in to."""

    def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        """Emails with a UID above `since_uid`, oldest first, at most `limit`.

        With no `since_uid` (a first run) the newest `limit` emails, still oldest first."""

    def fetch_sent(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        """Sent mail as `fetch` gives received mail; empty when there is no Sent folder."""

    def find(self, message_id: str) -> RawEmail | None:
        """The email with this Message-ID, or None when it is no longer in the mailbox."""

    def list_uids(self, folder: Folder, since: date) -> tuple[str, list[int]] | None:
        """The folder's validity stamp and the UIDs dated `since` or later; None when there is no such folder."""

    def fetch_uids(self, folder: Folder, uids: list[int], full: bool) -> list[RawEmail]:
        """These messages. Without `full` only the headers are read: no text and no attachment names."""


def build_provider(kind: str, connection: Connection) -> MailProvider:
    if kind == "imap":
        from app.mail_providers.imap import ImapProvider

        return ImapProvider(connection)
    if kind == "pop3":
        from app.mail_providers.pop3 import Pop3Provider

        return Pop3Provider(connection)
    raise ProviderError(f"The mail provider '{kind}' is not supported yet.")
