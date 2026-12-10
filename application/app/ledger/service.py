"""Keeps the ledger level with a mailbox: new mail every run, and a year of history a batch at a time."""

import asyncio
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.ledger.models import MailMessage
from app.ledger.repository import LedgerRepository
from app.mail_providers.base import MailProvider, RawEmail
from app.mailrules import address_of, carries_quote, is_automated, side

HISTORY = timedelta(days=365)
INBOX_BATCH = 500  # headers only
SENT_BATCH = 100  # whole messages, for their attachment names and, later, their text


@dataclass(frozen=True)
class Sent:
    """A message we sent since tracking began, with where it belongs."""

    mail: RawEmail
    thread_key: str
    client: str


@dataclass
class Synced:
    state: str  # the mailbox's cursors, to be saved
    recorded: int = 0
    sent_missing: bool = False
    new_sent: list[Sent] = field(default_factory=list)


def _choose(uids: list[int], cursor: dict, limit: int) -> tuple[list[int], list[int]]:
    """(new since last time, older ones to backfill), together at most `limit`; moves the cursor over them."""
    low, high = cursor.get("low"), cursor.get("high")
    if low is None:
        taken = uids[-limit:]
        # An empty folder is level too: what arrives in it next is new, not history.
        cursor.update(low=taken[0] if taken else 0, high=taken[-1] if taken else 0)
        return [], taken
    new = [uid for uid in uids if uid > high][:limit]
    older = [uid for uid in reversed(uids) if uid < low][:limit - len(new)]
    if new:
        cursor["high"] = new[-1]
    if older:
        cursor["low"] = older[-1]
    return new, older


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class LedgerService:
    def __init__(self, repository: LedgerRepository, *, inbox_batch: int = INBOX_BATCH,
                 sent_batch: int = SENT_BATCH) -> None:
        self._repository, self._batch = repository, {"inbox": inbox_batch, "sent": sent_batch}

    async def sync(self, mailbox: Any, provider: MailProvider, ours: frozenset[str],
                   now: datetime | None = None) -> Synced:
        """`mailbox` gives uuid, username and ledger_state. Cursors move only for mail that was recorded."""
        now = now or datetime.now(UTC)
        state = json.loads(mailbox.ledger_state or "{}")
        result = Synced(state="")
        for folder in ("inbox", "sent"):
            listing = await asyncio.to_thread(provider.list_uids, folder, (now - HISTORY).date())
            if listing is None:
                state[folder] = {"missing": True}
                result.sent_missing = folder == "sent"
                continue
            validity, uids = listing
            cursor = state.get(folder) or {}
            # A renumbered folder (or a POP3 maildrop that shrank) is read again; message ids stop duplicates.
            if cursor.get("missing") or cursor.get("validity") != validity \
                    or (uids and cursor.get("high", 0) > uids[-1]):
                cursor = {"validity": validity}
            new, older = _choose(uids, cursor, self._batch[folder])
            mails = await asyncio.to_thread(provider.fetch_uids, folder, new + older, folder == "sent") \
                if new or older else []
            await self._record(mailbox, mails, ours, now, result, set(new) if folder == "sent" else set())
            state[folder] = cursor
        result.state = json.dumps(state)
        return result

    async def _record(self, mailbox: Any, mails: list[RawEmail], ours: frozenset[str], now: datetime,
                      result: Synced, new_sent: set[int]) -> None:
        wanted = []
        for mail in sorted((m for m in mails if m.date), key=lambda m: _aware(m.date)):
            found = side(mail.sender, (*mail.to, *mail.cc), mailbox.username, ours)
            if found is None or _aware(mail.date) < now - HISTORY:
                continue
            if found[0] == "in" and is_automated(address_of(mail.sender), mail.automated):
                continue
            wanted.append((mail, *found))
        named = [i for mail, _, _ in wanted for i in (mail.message_id, mail.in_reply_to, *mail.references) if i]
        threads = await self._repository.threads(mailbox.uuid, list(dict.fromkeys(named)))
        rows = []
        for mail, direction, client in wanted:
            if mail.message_id in threads:
                continue
            parents = [i for i in (mail.in_reply_to, *mail.references) if i]
            thread = next((threads[i] for i in parents if i in threads), None) \
                or next(iter((*mail.references, *parents)), mail.message_id)
            threads[mail.message_id] = thread
            out = direction == "out"
            rows.append(MailMessage(mailbox_id=mailbox.uuid, message_id=mail.message_id, thread_key=thread,
                                    direction=direction, client=client, sent_at=_aware(mail.date).astimezone(UTC),
                                    carries_quote=out and carries_quote(mail.subject, mail.attachments),
                                    has_attachment=bool(mail.attachments)))
            if mail.uid in new_sent and out:
                result.new_sent.append(Sent(mail, thread, client))
        await self._repository.add(rows)
        result.recorded += len(rows)
