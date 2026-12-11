"""The uploaded mail, read the way a mail server is read, so the pipeline and the ledger need no second path."""

import asyncio
from collections.abc import Coroutine
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from app.companion.intake import as_email
from app.companion.repository import CompanionRepository
from app.mail_providers.base import Folder, RawEmail

VALIDITY = "local"  # the numbers are ours and never start again


class LocalProvider:
    """Its methods are called from a worker thread, as every provider's are, and ask the database on `loop`."""

    def __init__(self, repository: CompanionRepository, mailbox_id: str, loop: asyncio.AbstractEventLoop) -> None:
        self._repository, self._mailbox_id, self._loop = repository, mailbox_id, loop

    def _ask(self, query: Coroutine) -> Any:
        return asyncio.run_coroutine_threadsafe(query, self._loop).result()

    def test_connection(self) -> None:
        return None

    def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        """Matching received mail, oldest upload first. A first run starts at the beginning, not at the newest, or
        what was uploaded before it would never be read."""
        rows = self._ask(self._repository.matched_after(self._mailbox_id, since_uid or 0, limit))
        return [as_email(row) for row in rows]

    def fetch_sent(self, since_uid: int | None, limit: int) -> list[RawEmail]:
        rows = self._ask(self._repository.matched_after(self._mailbox_id, since_uid or 0, limit, "sent"))
        return [as_email(row) for row in rows]

    def find(self, message_id: str) -> RawEmail | None:
        row = self._ask(self._repository.with_text(self._mailbox_id, message_id))
        return as_email(row) if row else None

    def list_uids(self, folder: Folder, since: date) -> tuple[str, list[int]]:
        start = datetime(since.year, since.month, since.day, tzinfo=UTC)
        return VALIDITY, self._ask(self._repository.numbers(self._mailbox_id, folder, start))

    def fetch_uids(self, folder: Folder, uids: list[int], full: bool) -> list[RawEmail]:
        rows = self._ask(self._repository.by_numbers(self._mailbox_id, folder, uids))
        mails = [replace(as_email(row), quote=row.carries_quote) for row in rows]
        return mails if full else [replace(mail, text=None, html=None) for mail in mails]
