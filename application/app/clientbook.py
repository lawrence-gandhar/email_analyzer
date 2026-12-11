"""One Staff user's client addresses: who they belong to, and whether their mail may be read. Pure: no database.

An address on the list decides before the mailbox's rules do."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from app import mailrules

CLIENT, BLOCKED = "client", "blocked"


@dataclass(frozen=True)
class Book:
    names: dict[str, str] = field(default_factory=dict)  # address -> the client's name
    active: frozenset[str] = frozenset()  # always read
    blocked: frozenset[str] = frozenset()  # never read: deactivated, removed or deleted

    def verdict(self, mail, sent: bool = False) -> str | None:
        """None: not on the list, so the rules decide. Received mail is judged by its sender; mail we sent by who
        it went to, and a blocked address wins."""
        who = (*mail.to, *mail.cc) if sent else (mail.sender,)
        found = {mailrules.address_of(value) for value in who}
        if found & self.blocked:
            return BLOCKED
        return CLIENT if found & self.active else None

    def reads(self, mail, matched: bool, sent: bool = False) -> bool:
        verdict = self.verdict(mail, sent)
        return matched if verdict is None else verdict == CLIENT

    def client_of(self, address: str) -> str:
        return self.names.get(address) or mailrules.client_of(address)

    def named(self, addresses: Iterable[str], default: str) -> str:
        """The name of the first listed address, else `default`."""
        return next((self.names[a] for a in addresses if a in self.names), default)

    def listed(self) -> list:
        """What the list holds, to tell when it has changed."""
        return [sorted(self.active), sorted(self.blocked)] if self.active or self.blocked else []
