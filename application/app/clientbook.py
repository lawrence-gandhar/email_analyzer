"""One Staff user's client addresses: who they belong to, and whether their mail may be read. Pure: no database.

An address on the list decides before the mailbox's rules do."""

from collections.abc import Iterable
from dataclasses import dataclass, field

import regex

from app import mailrules

CLIENT, BLOCKED = "client", "blocked"
ADDRESS, DOMAIN, PATTERN = "address", "domain", "pattern"  # the kinds of ignore rule
PATTERN_SECONDS = 0.05  # a pattern written badly enough to run for ever is given up on, and matches nothing


@dataclass(frozen=True)
class Book:
    names: dict[str, str] = field(default_factory=dict)  # address -> the client's name
    active: frozenset[str] = frozenset()  # always read
    blocked: frozenset[str] = frozenset()  # never read: deactivated, removed or deleted
    ignored: tuple[tuple[str, str], ...] = ()  # (kind, value): senders on the ignore list

    def is_ignored(self, address: str) -> bool:
        domain = mailrules.domain_of(address)
        for kind, value in self.ignored:
            if kind == ADDRESS and address == value:
                return True
            if kind == DOMAIN and (domain == value or domain.endswith(f".{value}")):
                return True
            if kind == PATTERN:
                try:
                    if regex.search(value, address, regex.IGNORECASE, timeout=PATTERN_SECONDS):
                        return True
                except TimeoutError:
                    pass
        return False

    def ignores(self, parties: Iterable[str]) -> bool:
        """Whether mail with these on the other side is ignored: every one of them is, and none is an added client."""
        parties = set(parties) - {""}
        return bool(parties) and not parties & self.active and all(map(self.is_ignored, parties))

    def verdict(self, mail, sent: bool = False) -> str | None:
        """None: not on either list, so the mailbox's rules decide. Received mail is judged by its sender; mail we
        sent by who it went to. A blocked address wins, then an added client, then the ignore list."""
        who = (*mail.to, *mail.cc) if sent else (mail.sender,)
        found = {mailrules.address_of(value) for value in who}
        if found & self.blocked:
            return BLOCKED
        if found & self.active:
            return CLIENT
        others = found - {mailrules.address_of(mail.sender)} if sent else found
        return BLOCKED if self.ignored and self.ignores(others) else None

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
        if not (self.active or self.blocked or self.ignored):
            return []
        return [sorted(self.active), sorted(self.blocked), *([sorted(self.ignored)] if self.ignored else [])]
