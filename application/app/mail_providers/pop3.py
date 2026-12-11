"""Reads a POP3 mailbox without changing it: messages are only retrieved, never deleted.

POP3 has no folders, no read flags and no search. A message's number in the maildrop stands in for the IMAP UID, so
a mailbox that shrinks (another mail program deleting from the server) is read again from the newest messages; the
pipeline skips emails it has already analyzed by Message-ID."""

import hashlib
import logging
import poplib
import ssl
from collections.abc import Callable
from datetime import date, datetime
from email import message_from_bytes, policy, utils
from email.message import EmailMessage

from app.mail_providers.base import Connection, Folder, ProviderError, RawEmail, thread_headers

TIMEOUT_SECONDS = 10
logger = logging.getLogger(__name__)


def _connect(connection: Connection):
    host, port = connection.host, connection.port
    if connection.security == "ssl":
        return poplib.POP3_SSL(host, port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context())
    box = poplib.POP3(host, port, timeout=TIMEOUT_SECONDS)
    if connection.security == "starttls":
        box.stls(context=ssl.create_default_context())
    return box


def _body(message: EmailMessage, kind: str) -> str | None:
    part = message.get_body(preferencelist=(kind,))
    try:
        return (part.get_content() or None) if part is not None else None
    except (LookupError, UnicodeError):
        return None


def _date(message: EmailMessage) -> datetime | None:
    try:
        return utils.parsedate_to_datetime(str(message["date"])) if message["date"] else None
    except (TypeError, ValueError, IndexError):
        return None


def _raw(number: int, data: bytes) -> RawEmail:
    message = message_from_bytes(data, policy=policy.default)
    subject, sender = str(message["subject"] or ""), str(message["from"] or "")
    found = str(message["message-id"] or "").strip()
    message_id = found or "hash:" + hashlib.sha256(f"{number}|{subject}|{sender}|{message['date']}".encode()).hexdigest()
    files = tuple(name for part in message.iter_attachments() if (name := part.get_filename()))
    return RawEmail(uid=number, message_id=message_id, subject=subject, sender=sender, date=_date(message),
                    text=_body(message, "plain"), html=_body(message, "html"), attachments=files,
                    **thread_headers(lambda name: ", ".join(str(value) for value in message.get_all(name, []))))


SEARCH_LIMIT = 500  # how many of the newest messages a search looks through


class Pop3Provider:
    def __init__(self, connection: Connection, connect: Callable[[Connection], object] = _connect) -> None:
        self._connection, self._connect = connection, connect

    def _open(self):
        """A signed-in maildrop. Errors become ProviderError."""
        try:
            box = self._connect(self._connection)
        except Exception as error:
            logger.warning("POP3 connection failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not reach the mail server.") from None
        try:
            box.user(self._connection.username)
            box.pass_(self._connection.secret)
        except poplib.error_proto:
            self._close(box)
            raise ProviderError("Login failed. Check the username and password.") from None
        except Exception as error:
            self._close(box)
            logger.warning("POP3 login failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not reach the mail server.") from None
        return box

    @staticmethod
    def _close(box) -> None:
        try:
            box.quit()
        except Exception:  # noqa: BLE001 - closing a broken connection must not hide the real problem
            pass

    def test_connection(self) -> None:
        self._close(self._open())

    def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        box = self._open()
        try:
            count = len(box.list()[1])
            if since_uid is not None and since_uid > count:
                since_uid = None  # the maildrop shrank: the old position means nothing any more
            numbers = list(range(1, count + 1))
            numbers = numbers[-limit:] if since_uid is None else [n for n in numbers if n > since_uid][:limit]
            return [_raw(n, b"\r\n".join(box.retr(n)[1])) for n in numbers]
        except Exception as error:
            logger.warning("POP3 fetch failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the mailbox.") from None
        finally:
            self._close(box)

    def find(self, message_id: str) -> RawEmail | None:
        """POP3 cannot search: the newest messages' headers are read and the match is fetched whole."""
        box = self._open()
        try:
            count = len(box.list()[1])
            for number in range(count, max(count - SEARCH_LIMIT, 0), -1):
                head = message_from_bytes(b"\r\n".join(box.top(number, 0)[1]), policy=policy.default)
                if str(head["message-id"] or "").strip() == message_id:
                    return _raw(number, b"\r\n".join(box.retr(number)[1]))
            return None
        except Exception as error:
            logger.warning("POP3 search failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the mailbox.") from None
        finally:
            self._close(box)

    def fetch_sent(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        return []  # POP3 has no Sent folder

    def list_uids(self, folder: Folder, since: date) -> tuple[str, list[int]] | None:
        """POP3 has one folder and cannot search, so every message number is listed; dates are checked later."""
        if folder != "inbox":
            return None
        box = self._open()
        try:
            return "", list(range(1, len(box.list()[1]) + 1))
        except Exception as error:
            logger.warning("POP3 listing failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the mailbox.") from None
        finally:
            self._close(box)

    def fetch_uids(self, folder: Folder, uids: list[int], full: bool) -> list[RawEmail]:
        if folder != "inbox" or not uids:
            return []
        box = self._open()
        try:
            return [_raw(n, b"\r\n".join((box.retr(n) if full else box.top(n, 0))[1])) for n in uids]
        except Exception as error:
            logger.warning("POP3 fetch failed", extra={"context": {"error": type(error).__name__}})
            raise ProviderError("Could not read the mailbox.") from None
        finally:
            self._close(box)
