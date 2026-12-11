"""Staff keep a list of senders that are never read: addresses, domains and patterns."""

import re

import regex
from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id, now

from app.clientbook import ADDRESS, DOMAIN, PATTERN
from app.clients.models import IgnoreRule
from app.clients.repository import ClientRepository
from app.clients.service import ADDRESS as AN_ADDRESS

MAX_RULES, MAX_PATTERN = 500, 200
A_DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
Rules = list[tuple[str, str]]  # (kind, value)


class IgnoreService:
    def __init__(self, repository: ClientRepository, audit: AuditService) -> None:
        self._repository, self._audit = repository, audit

    async def all(self, owner: str) -> list[IgnoreRule]:
        return await self._repository.ignored(owner)

    @staticmethod
    def parse(entries: str, patterns: str) -> Rules:
        """The rules in what was typed: addresses and domains one a line or separated by commas, patterns one a line."""
        rules: Rules = []
        errors, wrong = {}, []
        for part in re.split(r"[,;\n]+", entries):
            value = part.strip().lower()
            if not value:
                continue
            if value.removeprefix("@") != value and A_DOMAIN.fullmatch(value[1:]):
                rules.append((DOMAIN, value[1:]))
            elif AN_ADDRESS.fullmatch(value):
                rules.append((ADDRESS, value))
            elif A_DOMAIN.fullmatch(value):
                rules.append((DOMAIN, value))
            else:
                wrong.append(value)
        if wrong:
            errors["entries"] = f"Not an address or a domain: {', '.join(wrong[:3])}."
        for value in filter(None, (line.strip() for line in patterns.splitlines())):
            if len(value) > MAX_PATTERN:
                errors["pattern"] = f"Keep a pattern to {MAX_PATTERN} characters."
                continue
            try:
                everything = regex.compile(value).search("", timeout=1) is not None
            except regex.error as error:
                errors["pattern"] = f"Not a regular expression: {error}."
                continue
            if everything:
                errors["pattern"] = f"{value} would match every sender."
            rules.append((PATTERN, value))
        if not rules and not errors:
            errors["entries"] = "Enter an address, a domain or a pattern."
        if errors:
            raise Rejected("invalid", errors)
        return list(dict.fromkeys(rules))

    async def save(self, owner: str, rules: Rules) -> None:
        held = {(row.kind, row.value) for row in await self.all(owner)}
        fresh = [rule for rule in rules if rule not in held]
        if len(held) + len(fresh) > MAX_RULES:
            raise Rejected("invalid", {"entries": f"The list holds {MAX_RULES} rules at most."})
        for kind, value in fresh:
            await self._repository.add(IgnoreRule(uuid=new_id(), owner_username=owner, kind=kind, value=value,
                                                  created_at=now()))
        await self._audit.record(owner, "ignore.added", "ignore list", "success", {"rules": len(fresh)})

    async def remove(self, owner: str, rule_id: str) -> None:
        if not any(row.uuid == rule_id for row in await self.all(owner)):
            raise LookupError(rule_id)
        await self._repository.remove(IgnoreRule, IgnoreRule.uuid == rule_id)
        await self._audit.record(owner, "ignore.removed", "ignore list", "success")
