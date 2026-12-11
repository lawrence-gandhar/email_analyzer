"""Keeps the ledger level with a mailbox: new mail every run, and a year of history a batch at a time."""

import asyncio
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.clientbook import BLOCKED, Book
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


def _listed(mail: RawEmail, direction: str, client: str, book: Book) -> str:
    """The client's name when an address on the other side is on the list."""
    others = (mail.sender,) if direction == "in" else (*mail.to, *mail.cc)
    return book.named(map(address_of, others), client)


def _people(mail: RawEmail, client: str, book: Book) -> dict[str, str]:
    """The client's own addresses on a message: who wrote, and who was in To or Cc."""
    sender = address_of(mail.sender)
    others = (a for a in map(address_of, (*mail.to, *mail.cc)) if a and a != sender and book.client_of(a) == client)
    return {"contact": sender if book.client_of(sender) == client else "", "recipients": " ".join(dict.fromkeys(others))}


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class LedgerService:
    def __init__(self, repository: LedgerRepository, *, inbox_batch: int = INBOX_BATCH,
                 sent_batch: int = SENT_BATCH) -> None:
        self._repository, self._batch = repository, {"inbox": inbox_batch, "sent": sent_batch}

    async def sync(self, mailbox: Any, provider: MailProvider, ours: frozenset[str],
                   now: datetime | None = None, book: Book | None = None) -> Synced:
        """`mailbox` gives uuid, username and ledger_state. Cursors move only for mail that was recorded."""
        now, book = now or datetime.now(UTC), book or Book()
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
            first = not cursor or cursor.get("missing")  # nothing recorded yet: nothing to go back for
            # A renumbered folder (or a POP3 maildrop that shrank) is read again; message ids stop duplicates.
            if cursor.get("missing") or cursor.get("validity") != validity \
                    or (uids and cursor.get("high", 0) > uids[-1]):
                # A folder whose rows already have their addresses is not gone back over just for being renumbered.
                cursor = {"validity": validity, **({"people": "done"} if cursor.get("people") == "done" else {})}
            if first:
                cursor["people"] = "done"
            elif cursor.get("people") != "done":
                await self._fill_people(mailbox, provider, folder, uids, cursor, ours, book)
            new, older = _choose(uids, cursor, self._batch[folder])
            mails = await asyncio.to_thread(provider.fetch_uids, folder, new + older, folder == "sent") \
                if new or older else []
            await self._record(mailbox, mails, ours, now, result, folder, set(new) if folder == "sent" else set(),
                               book)
            state[folder] = cursor
        result.state = json.dumps(state)
        return result

    async def _fill_people(self, mailbox: Any, provider: MailProvider, folder: str, uids: list[int], cursor: dict,
                           ours: frozenset[str], book: Book) -> None:
        """Mail recorded before addresses were kept has its headers read again, newest first, a batch each time."""
        waiting = [uid for uid in uids if uid < cursor.get("people", uids[-1] + 1)] if uids else []
        batch = waiting[-self._batch["inbox"]:]
        if batch:
            mails = await asyncio.to_thread(provider.fetch_uids, folder, batch, False)
            found = {}
            for mail in mails:
                sides = side(mail.sender, (*mail.to, *mail.cc), mailbox.username, ours)
                if sides:
                    found[mail.message_id] = _people(mail, _listed(mail, *sides, book), book)
            await self._repository.fill(mailbox.uuid, found, sent_here=folder == "sent")
        cursor["people"] = batch[0] if len(waiting) > len(batch) else "done"

    async def _record(self, mailbox: Any, mails: list[RawEmail], ours: frozenset[str], now: datetime,
                      result: Synced, folder: str, new_sent: set[int],
                      book: Book) -> None:
        wanted = []
        for mail in sorted((m for m in mails if m.date), key=lambda m: _aware(m.date)):
            found = side(mail.sender, (*mail.to, *mail.cc), mailbox.username, ours)
            if found is None or _aware(mail.date) < now - HISTORY:
                continue
            if found[0] == "in" and is_automated(address_of(mail.sender), mail.automated):
                continue
            direction, client = found
            if book.verdict(mail, sent=direction == "out") == BLOCKED:
                continue
            wanted.append((mail, direction, _listed(mail, direction, client, book)))
        named = [i for mail, _, _ in wanted for i in (mail.message_id, mail.in_reply_to, *mail.references) if i]
        threads = await self._repository.threads(mailbox.uuid, list(dict.fromkeys(named)))
        rows, seen_again = [], []
        for mail, direction, client in wanted:
            if mail.message_id in threads:
                seen_again.append(mail.message_id)
                continue
            parents = [i for i in (mail.in_reply_to, *mail.references) if i]
            thread = next((threads[i] for i in parents if i in threads), None) \
                or next(iter((*mail.references, *parents)), mail.message_id)
            threads[mail.message_id] = thread
            out = direction == "out"
            rows.append(MailMessage(mailbox_id=mailbox.uuid, message_id=mail.message_id, thread_key=thread,
                                    direction=direction, client=client, sent_at=_aware(mail.date).astimezone(UTC),
                                    carries_quote=out and (carries_quote(mail.subject, mail.attachments) if mail.quote is None
                                                           else mail.quote),
                                    has_attachment=bool(mail.attachments), sent_here=folder == "sent", **_people(mail, client, book)))
            if mail.uid in new_sent and out:
                result.new_sent.append(Sent(mail, thread, client))
        await self._repository.add(rows)
        if folder == "sent":  # a copy in the inbox may have been recorded first
            await self._repository.sent_here(mailbox.uuid, seen_again)
        result.recorded += len(rows)
