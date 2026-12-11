"""Staff keep their own client list: a name, its addresses and how long it is held once removed."""

import re
from collections.abc import Awaitable, Callable
from datetime import timedelta

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id, now

from app.clientbook import Book
from app.clients.models import ACTIVE, INACTIVE, LONGEST, PURGED, REMOVED, SHORTEST, UNITS, Client
from app.clients.repository import ClientRepository

MAX_NAME, MAX_EMAILS = 100, 50
ADDRESS = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")
# After a change: (owner, {old name: new name}, addresses whose client may be different now).
Rekey = Callable[[str, dict[str, str], set[str]], Awaitable[None]]


def addresses_in(text: str) -> tuple[list[str], list[str]]:
    """(addresses, what could not be read) from a list typed one a line or separated by commas."""
    found, wrong = [], []
    for part in re.split(r"[,;\n]+", text):
        part = part.strip()
        if not part:
            continue
        inside = re.search(r"<([^<>]*)>", part)
        address = (inside.group(1) if inside else part).strip().lower()
        (found if ADDRESS.fullmatch(address) else wrong).append(address)
    return list(dict.fromkeys(found)), wrong


def _retention(amount: str, unit: str, errors: dict) -> int:
    if unit not in UNITS:
        errors["unit"] = "Choose minutes, hours or days."
        return 0
    number = int(amount) if amount.strip().isdecimal() and len(amount.strip()) < 8 else 0
    if not number or not SHORTEST <= timedelta(**{unit: number}) <= LONGEST:
        errors["amount"] = "Enter a whole number, from 1 minute to 365 days."
    return number


class ClientService:
    def __init__(self, repository: ClientRepository, audit: AuditService, rekey: Rekey) -> None:
        self._repository, self._audit, self._rekey = repository, audit, rekey

    async def all(self, owner: str) -> list[tuple[Client, list[str]]]:
        emails = await self._repository.emails(owner)
        return [(row, emails.get(row.uuid, [])) for row in await self._repository.owned(owner)]

    async def get(self, owner: str, client_id: str) -> tuple[Client, list[str]]:
        for row, emails in await self.all(owner):
            if row.uuid == client_id:
                return row, emails
        raise LookupError(client_id)

    async def book(self, owner: str) -> Book:
        names, active, blocked = {}, set(), set()
        for row, emails in await self.all(owner):
            if row.status in (ACTIVE, INACTIVE):
                names.update(dict.fromkeys(emails, row.name))
            (active if row.status == ACTIVE else blocked).update(emails)
        ignored = tuple((rule.kind, rule.value) for rule in await self._repository.ignored(owner))
        return Book(names, frozenset(active), frozenset(blocked), ignored)

    async def off_names(self, owner: str) -> set[str]:
        """The clients nothing new is made about."""
        return {row.name for row, _ in await self.all(owner) if row.status != ACTIVE}

    async def add(self, owner: str, name: str, emails: str, amount: str, unit: str) -> Client:
        name, found, number = await self._check(owner, None, name, emails, amount, unit)
        row = Client(uuid=new_id(), owner_username=owner, name=name, status=ACTIVE, retention_amount=number,
                     retention_unit=unit, bookmarks="{}", created_at=now(), updated_at=now())
        await self._repository.save(row, found)
        await self._audit.record(owner, "client.added", name, "success", {"addresses": len(found)})
        await self._rekey(owner, {}, set(found))
        return row

    async def edit(self, owner: str, client_id: str, name: str, emails: str, amount: str, unit: str) -> None:
        row, before = await self.get(owner, client_id)
        if row.status in (REMOVED, PURGED):
            raise Rejected("invalid", {"name": "Restore or add the client again before changing it."})
        name, found, number = await self._check(owner, row, name, emails, amount, unit)
        renamed = {row.name: name} if row.name != name else {}
        row.name, row.retention_amount, row.retention_unit, row.updated_at = name, number, unit, now()
        await self._repository.save(row, found)
        await self._audit.record(owner, "client.changed", name, "success", {"addresses": len(found)})
        await self._rekey(owner, renamed, {*before, *found})

    async def _check(self, owner: str, current: Client | None, name: str, emails: str, amount: str,
                     unit: str) -> tuple[str, list[str], int]:
        name, errors = " ".join(name.split()), {}
        found, wrong = addresses_in(emails)
        if not name or len(name) > MAX_NAME or "/" in name:
            errors["name"] = f"Enter a name of up to {MAX_NAME} characters, without a slash."
        if wrong:
            errors["emails"] = f"Not an email address: {', '.join(wrong[:3])}."
        elif not found or len(found) > MAX_EMAILS:
            errors["emails"] = f"Enter from 1 to {MAX_EMAILS} email addresses."
        number = _retention(amount, unit, errors)
        for row, taken in await self.all(owner):
            if current is not None and row.uuid == current.uuid:
                continue
            if row.name.casefold() == name.casefold():
                errors["name"] = f"You already have a client called {row.name}."
            shared = set(found) & set(taken)
            if shared:
                errors["emails"] = f"{min(shared)} already belongs to {row.name}."
        if errors:
            raise Rejected("invalid", errors)
        return name, found, number
