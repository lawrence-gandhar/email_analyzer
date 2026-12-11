"""Reads an IMAP inbox without changing it."""

import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from imap_tools import A, H, MailBox, MailBoxStartTls, MailBoxUnencrypted, MailboxLoginError

from app.mail_providers.base import Connection, Folder, ProviderError, RawEmail, thread_headers

TIMEOUT_SECONDS = 10
SENT_HISTORY = timedelta(days=365)  # how far back a Sent folder is looked at
INBOX = "INBOX"
SENT_FLAG = "\\sent"
SENT_NAMES = ("sent", "sent items", "sent mail", "sent messages", "inbox.sent", "inbox/sent", "[gmail]/sent mail")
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
    sent_at: datetime | None = message.date if message.date and message.date.year >= EARLIEST_REAL_YEAR else None
    def header(name: str) -> str:
        return ", ".join(message.headers.get(name) or ())

    files = tuple(a.filename for a in getattr(message, "attachments", ()) if a.filename)
    return RawEmail(uid=int(message.uid), message_id=_message_id(message), subject=message.subject or "",
                    sender=message.from_values.full if message.from_values else "", date=sent_at,
                    text=message.text or None, html=message.html or None, attachments=files, **thread_headers(header))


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

    def fetch_sent(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        listing = self.list_uids("sent", (datetime.now(UTC) - SENT_HISTORY).date())
        if not listing or not listing[1]:
            return []
        uids = listing[1]
        if since_uid is None or since_uid > uids[-1]:  # a first run, or the folder was renumbered
            wanted = uids[-limit:]
        else:
            wanted = [uid for uid in uids if uid > since_uid][:limit]
        return sorted(self.fetch_uids("sent", wanted, True), key=lambda mail: mail.uid)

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

    def _sent_name(self, box) -> str | None:
        folders = box.folder.list()
        flagged = next((f.name for f in folders if SENT_FLAG in (flag.lower() for flag in f.flags)), None)
        return flagged or next((f.name for want in SENT_NAMES for f in folders if f.name.lower() == want), None)

    def _select(self, box, folder: Folder) -> str | None:
        """Selects the folder read-only and gives its name; None when the mailbox has no Sent folder."""
        if folder == "inbox":
            return INBOX
        name = self._sent_name(box)
        if name:
            box.folder.set(name, readonly=True)
        return name

    def list_uids(self, folder: Folder, since: date) -> tuple[str, list[int]] | None:
        box = self._open()
        try:
            with box:
                name = self._select(box, folder)
                if name is None:
                    return None
                validity = str(box.folder.status(name, ["UIDVALIDITY"]).get("UIDVALIDITY", ""))
                return validity, sorted(int(uid) for uid in box.uids(A(date_gte=since)))
        except Exception as error:
            logger.warning("IMAP listing failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the folder.") from None

    def fetch_uids(self, folder: Folder, uids: list[int], full: bool) -> list[RawEmail]:
        if not uids:
            return []
        box = self._open()
        try:
            with box:
                if self._select(box, folder) is None:
                    return []
                # By UID list, so no SEARCH is sent: not every server accepts a search by UID.
                found = box.fetch(uid_list=[str(uid) for uid in uids], mark_seen=False, bulk=False,
                                  headers_only=not full)
                wanted = set(uids)
                return [_raw(m) for m in found if int(m.uid) in wanted]
        except Exception as error:
            logger.warning("IMAP fetch failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the folder.") from None
