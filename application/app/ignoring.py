"""What an ignore rule matches in what is already stored, and deleting it when the rule is saved."""

import json
from dataclasses import dataclass

from service_kit.audit.service import AuditService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clearing import Clearing
from app.clientbook import Book
from app.clients.ignore import IgnoreService, Rules
from app.clients.models import ACTIVE, Client, ClientEmail
from app.companion.models import CompanionMessage
from app.ledger.models import MailMessage
from app.mailboxes.models import Mailbox
from app.mailrules import address_of
from app.pipeline.models import PipelineResult
from app.retention import Busy
from app.runstate import in_progress


@dataclass(frozen=True)
class Found:
    emails: set[tuple[str, str]]  # (mailbox, message id)
    addresses: list[str]  # the senders and recipients that matched
    clients: list[str]  # the names that leave the Clients list
    still_read: list[str]  # added clients the rules match too: they stay


def _uploaded(row: CompanionMessage) -> list[str]:
    """The other side of an uploaded email."""
    if row.folder != "sent":
        return [address_of(row.sender)]
    who = (*json.loads(row.recipients_to), *json.loads(row.recipients_cc))
    return [a for a in map(address_of, who) if a != address_of(row.sender)]


def _recorded(line: MailMessage) -> list[str]:
    """The other side of a ledger line. An old one without addresses still names its domain."""
    found = (line.recipients or "").split() if line.direction == "out" else []
    return found or [line.contact or (line.client if "@" in line.client else f"@{line.client}")]


class Ignoring:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], rules: IgnoreService, clearing: Clearing,
                 audit: AuditService) -> None:
        self._sessions, self._rules, self._clearing, self._audit = sessions, rules, clearing, audit

    async def find(self, owner: str, rules: Rules) -> Found:
        """What these rules would delete. Mail we sent counts only when everyone it went to matches."""
        async with self._sessions() as session:
            added = (await session.execute(select(Client.name, ClientEmail.address).join(
                ClientEmail, ClientEmail.client_id == Client.uuid).where(
                Client.owner_username == owner, Client.status == ACTIVE))).all()
            book = Book(active=frozenset(address for _, address in added), ignored=tuple(rules))
            emails: set[tuple[str, str]] = set()
            addresses: set[str] = set()
            going: set[str] = set()
            staying: set[str] = set()
            for box in await session.scalars(select(Mailbox).where(Mailbox.owner_username == owner)):
                async def rows(model, mailbox=box.uuid):
                    return list(await session.scalars(select(model).where(model.mailbox_id == mailbox)))

                stored, ledger, uploads = await rows(PipelineResult), await rows(MailMessage), \
                    await rows(CompanionMessage)
                seen = [(r.message_id, (r.recipients or "").split() if r.direction == "out"
                         else [address_of(r.sender)]) for r in stored]
                seen += [(u.message_id, _uploaded(u)) for u in uploads]
                told = {message for message, parties in seen if any(parties)}  # who it was with is known in full
                seen += [(m.message_id, _recorded(m)) for m in ledger if m.message_id not in told]
                gone, kept = {}, set()
                for message, parties in seen:
                    if not any(parties):
                        continue
                    if book.ignores(parties):
                        gone.setdefault(message, set()).update(parties)
                    else:
                        kept.add(message)
                ids = set(gone) - kept
                addresses.update(a for message in ids for a in gone[message] if a and not a.startswith("@"))
                if ids:
                    ids |= await Clearing._replies(session, box.uuid, stored, ids)
                emails.update((box.uuid, message) for message in ids)
                going.update(m.client for m in ledger if m.message_id in ids)
                staying.update(m.client for m in ledger if m.message_id not in ids)
        still = sorted({name for name, address in added if book.is_ignored(address)})
        return Found(emails, sorted(addresses), sorted(going - staying), still)

    async def add(self, owner: str, rules: Rules) -> int:
        """Save the rules and delete what they match. Gives back how many emails went."""
        found = await self.find(owner, rules)
        if found.emails:
            async with self._sessions() as session:
                boxes = list(await session.scalars(select(Mailbox).where(Mailbox.owner_username == owner)))
            if any(in_progress(box.last_status, box.last_run_at) for box in boxes):
                raise Busy
        await self._rules.save(owner, rules)
        if not found.emails:
            return 0
        return await self._clearing.clear(owner, sorted({box for box, _ in found.emails}), found.emails, rewind=False)
