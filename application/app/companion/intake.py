"""Takes a batch: applies the mailbox's rules, keeps the words of matching mail only, and queues the analysis."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC
from typing import Any, Protocol

from service_kit.columns import now

from app.clientbook import BLOCKED, Book
from app.companion.models import CompanionDevice, CompanionMessage
from app.companion.repository import CompanionRepository
from app.companion.schemas import BATCH_LIMIT, MAX_TEXT, Incoming, Received, SyncDone
from app.mail_providers.base import RawEmail
from app.mailrules import carries_quote

HISTORY_DAYS = 365  # how far back the app's first sync goes: the ledger's history
Notify = Callable[[str, str, str, str], Awaitable[None]]  # (username, title, text, tone)
# Raise this when the way rules are matched changes, so apps send their mail again.
MATCHING = "2"


class Mailboxes(Protocol):
    """What intake needs from the mailbox and filter features, handed in so the packages stay apart."""

    async def all(self, owner: str) -> list[Any]: ...
    async def get(self, owner: str, mailbox_id: str) -> Any | None: ...
    async def rules(self, mailbox_id: str) -> list[Any]: ...
    async def book(self, owner: str) -> Book: ...
    def matches(self, email: RawEmail, rules: list[Any], sent: bool = False) -> bool: ...


def rules_version(rules: list[Any], book: Book) -> str:
    listed = sorted((rule.field, rule.match, rule.value) for rule in rules)
    clients = book.listed()  # left out when empty, so that nothing is sent again by an upgrade
    return hashlib.sha256(json.dumps([MATCHING, listed, *([clients] if clients else [])]).encode()).hexdigest()


def _clean(value: str) -> str:
    return value.replace("\x00", "")  # Postgres text cannot hold it, and real mail sometimes does


def _row(mailbox_id: str, mail: Incoming) -> CompanionMessage:
    sent_at = mail.date if mail.date is None or mail.date.tzinfo else mail.date.replace(tzinfo=UTC)
    subject, names = _clean(mail.subject), [_clean(name) for name in mail.attachments]
    return CompanionMessage(
        mailbox_id=mailbox_id, folder=mail.folder, message_id=_clean(mail.message_id), subject=subject,
        sender=_clean(mail.sender), recipients_to=json.dumps([_clean(a) for a in mail.to]),
        recipients_cc=json.dumps([_clean(a) for a in mail.cc]), in_reply_to=_clean(mail.in_reply_to),
        reference_ids=json.dumps([_clean(r) for r in mail.references]), attachments=json.dumps(names),
        automated=mail.automated, sent_at=sent_at.astimezone(UTC) if sent_at else None,
        carries_quote=mail.folder == "sent" and carries_quote(subject, names),
        body_text=_clean(mail.text or "")[:MAX_TEXT], body_html=_clean(mail.html or "")[:MAX_TEXT], matched=False)


def as_email(row: CompanionMessage) -> RawEmail:
    """A stored row as the rest of the application reads mail."""
    return RawEmail(uid=row.id or 0, message_id=row.message_id, subject=row.subject, sender=row.sender,
                    date=row.sent_at, text=row.body_text or None, html=row.body_html or None,
                    to=tuple(json.loads(row.recipients_to)), cc=tuple(json.loads(row.recipients_cc)),
                    in_reply_to=row.in_reply_to, references=tuple(json.loads(row.reference_ids)),
                    attachments=tuple(json.loads(row.attachments)), automated=row.automated)


def _forget_words(row: CompanionMessage) -> None:
    """An email no rule matches keeps what the client history needs: who, when and which conversation."""
    row.subject, row.body_text, row.body_html = "", "", ""
    row.attachments = json.dumps([""] * len(json.loads(row.attachments)))


class Intake:
    def __init__(self, repository: CompanionRepository, mailboxes: Mailboxes,
                 queue_run: Callable[[str], Awaitable[None]],
                 pending: Callable[[str], Awaitable[bool]], notify: Notify) -> None:
        self._repository, self._mailboxes, self._queue_run = repository, mailboxes, queue_run
        self._pending, self._notify = pending, notify

    async def finish(self, mailbox: Any, device: CompanionDevice, done: SyncDone) -> None:
        """The app has sent everything it had: say so once, and take up anything a run has not reached."""
        await self._repository.change(CompanionDevice, device.uuid, last_sync_at=now())
        if await self._pending(mailbox.uuid):
            await self._queue_run(mailbox.uuid)
        if done.sent > 0:
            await self._notify(mailbox.owner_username, f"Mail received: {mailbox.name}",
                               f"{done.sent} emails received, {done.matched} matched your rules.", "success")

    async def config(self, mailbox: Any) -> dict:
        rules = await self._mailboxes.rules(mailbox.uuid)
        book = await self._mailboxes.book(mailbox.owner_username)
        return {"rules": [{"field": r.field, "match": r.match, "value": r.value} for r in rules],
                "ignored": [{"kind": kind, "value": value} for kind, value in book.ignored],
                "rules_version": rules_version(rules, book),
                "accepting": bool(mailbox.is_active and (rules or book.active)),
                "history_days": HISTORY_DAYS, "batch_limit": BATCH_LIMIT}

    async def receive(self, mailbox: Any, device: CompanionDevice, messages: list[Incoming]) -> Received:
        rules = await self._mailboxes.rules(mailbox.uuid)
        book = await self._mailboxes.book(mailbox.owner_username)
        if not (mailbox.is_active and (rules or book.active)):
            return Received()  # a mailbox with no rules is not read at all
        accepted = matched = duplicates = 0
        analyze = False
        for mail in messages:  # in order: a reply may follow its question in the same batch
            row = _row(mailbox.uuid, mail)
            email, sent = as_email(row), row.folder == "sent"
            if book.verdict(email, sent) == BLOCKED:
                continue  # nothing of a client who is off is kept, not even that it arrived
            row.matched = book.reads(email, self._mailboxes.matches(email, rules, sent), sent)
            keep = row.matched or (mailbox.track_loops and await self._answers_analyzed(row))
            if not keep:
                _forget_words(row)
            known = await self._repository.message(mailbox.uuid, row.folder, row.message_id)
            newly_matched = row.matched and known is not None and not known.matched
            if known is not None and not newly_matched and (known.matched or known.body_text or known.body_html
                                                            or not keep):
                duplicates += 1
                continue
            accepted += 1
            if not keep and not mailbox.track_loops:
                continue
            # A row that now qualifies replaces the bare one, and gets a new number so the next run sees it.
            await self._repository.store(row, replaces=known)
            matched += row.matched
            analyze = analyze or keep
        await self._repository.change(CompanionDevice, device.uuid, last_sync_at=now())
        if analyze:
            await self._queue_run(mailbox.uuid)
        return Received(accepted, matched, duplicates)

    async def _answers_analyzed(self, row: CompanionMessage) -> bool:
        """A reply we sent, in a conversation whose incoming email is analyzed: it is read for promises."""
        if row.folder != "sent":
            return False
        parents = [i for i in (row.in_reply_to, *json.loads(row.reference_ids)) if i]
        return bool(parents) and await self._repository.matched_incoming(row.mailbox_id, parents)
