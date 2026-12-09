"""Reads an IMAP inbox without changing it."""

import hashlib
import logging
from collections.abc import Callable
from datetime import datetime

from imap_tools import A, H, MailBox, MailBoxStartTls, MailBoxUnencrypted, MailboxLoginError

from app.mail_providers.base import Connection, ProviderError, RawEmail

TIMEOUT_SECONDS = 10
INBOX = "INBOX"
EARLIEST_REAL_YEAR = 1971  # imap_tools answers with year 1900 when a Date header cannot be read
logger = logging.getLogger(__name__)


def _connect(connection: Connection):
    kinds = {"ssl": MailBox, "starttls": MailBoxStartTls, "none": MailBoxUnencrypted}
    return kinds[connection.security](connection.host, connection.port, timeout=TIMEOUT_SECONDS)


def _message_id(message) -> str:
    found = message.headers.get("message-id") or ()
    if found and found[0].strip():
        return found[0].strip()
    basis = f"{message.uid}|{message.subject}|{message.from_values.full}|{message.date_str}"
    return "hash:" + hashlib.sha256(basis.encode()).hexdigest()


def _raw(message) -> RawEmail:
    date: datetime | None = message.date if message.date and message.date.year >= EARLIEST_REAL_YEAR else None
    return RawEmail(uid=int(message.uid), message_id=_message_id(message), subject=message.subject or "",
                    sender=message.from_values.full if message.from_values else "", date=date,
                    text=message.text or None, html=message.html or None)


class ImapProvider:
    def __init__(self, connection: Connection, connect: Callable[[Connection], object] = _connect) -> None:
        self._connection, self._connect = connection, connect

    def _open(self):
        """A signed-in mailbox with the inbox selected read-only. Errors become ProviderError."""
        try:
            box = self._connect(self._connection)
            box.login(self._connection.username, self._connection.secret, initial_folder=None)
            box.folder.set(INBOX, readonly=True)
            return box
        except MailboxLoginError:
            raise ProviderError("Login failed. Check the username and password.") from None
        except Exception as error:
            # Only the kind is logged: the text can carry the server's reply.
            logger.warning("IMAP connection failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not reach the mail server or open the inbox.") from None

    def test_connection(self) -> None:
        with self._open():
            pass

    def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        box = self._open()
        try:
            with box:
                if since_uid is None:
                    found = list(box.fetch("ALL", mark_seen=False, bulk=False, reverse=True, limit=limit))
                else:
                    found = list(box.fetch(f"UID {since_uid + 1}:*", mark_seen=False, bulk=False, reverse=False))
        except ProviderError:
            raise
        except Exception as error:
            logger.warning("IMAP fetch failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the inbox.") from None
        # "n:*" always includes the newest message even when its UID is below n.
        wanted = [m for m in found if since_uid is None or int(m.uid) > since_uid]
        return [_raw(m) for m in sorted(wanted, key=lambda m: int(m.uid))[:limit]]

    def find(self, message_id: str) -> RawEmail | None:
        if message_id.startswith("hash:"):
            return None  # no Message-ID header to search for
        box = self._open()
        try:
            with box:
                found = list(box.fetch(A(header=H("Message-ID", message_id)), mark_seen=False, bulk=False))
        except Exception as error:
            logger.warning("IMAP search failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the inbox.") from None
        return next((_raw(m) for m in found if _message_id(m) == message_id), None)
