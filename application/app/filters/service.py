"""Staff manage the rules of their own mailboxes."""

import re
from collections.abc import Awaitable, Callable
from typing import Any

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.permissions import Actor

from app.filters.models import FilterRule
from app.filters.repository import FilterRepository

FIELDS = ("subject", "from")
MATCHES = ("contains", "equals", "domain")
MAX_VALUE = 200
DOMAIN = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
# Raises LookupError unless the Staff member owns the mailbox; returns the mailbox (it has `.name`).
Owns = Callable[[Actor, str], Awaitable[Any]]


class FilterService:
    def __init__(self, repository: FilterRepository, audit: AuditService, owns: Owns) -> None:
        self._repository, self._audit, self._owns = repository, audit, owns

    async def mailbox(self, actor: Actor, mailbox_id: str):
        return await self._owns(actor, mailbox_id)

    async def rules(self, actor: Actor, mailbox_id: str) -> list[FilterRule]:
        await self._owns(actor, mailbox_id)
        return await self._repository.rules_for(mailbox_id)

    async def add(self, actor: Actor, mailbox_id: str, field: str, match: str, value: str) -> FilterRule:
        box = await self._owns(actor, mailbox_id)
        value, errors = value.strip(), {}
        if field not in FIELDS:
            errors["field"] = "Choose subject or from."
        if match not in MATCHES:
            errors["match"] = "Choose contains, equals or domain."
        elif match == "domain" and field != "from":
            errors["match"] = "The domain match works only on the from address."
        if not value or len(value) > MAX_VALUE:
            errors["value"] = f"Enter a value of up to {MAX_VALUE} characters."
        elif match == "domain":
            value = value.removeprefix("@").lower()
            if not DOMAIN.fullmatch(value):
                errors["value"] = "Enter a domain such as example.com."
        if errors:
            raise Rejected("invalid", errors)
        rule = FilterRule(mailbox_id=mailbox_id, field=field, match=match, value=value)
        await self._repository.add(rule)
        await self._audit.record(actor.name, "filter.added", box.name, "success", {"rule": f"{field} {match}"})
        return rule

    async def toggle(self, actor: Actor, mailbox_id: str, rule_id: str) -> None:
        box = await self._owns(actor, mailbox_id)
        rule = await self._rule(mailbox_id, rule_id)
        await self._repository.change(FilterRule, rule.uuid, is_enabled=not rule.is_enabled)
        await self._audit.record(actor.name, "filter.toggled", box.name, "success")

    async def remove(self, actor: Actor, mailbox_id: str, rule_id: str) -> None:
        box = await self._owns(actor, mailbox_id)
        rule = await self._rule(mailbox_id, rule_id)
        await self._repository.remove(FilterRule, FilterRule.uuid == rule.uuid)
        await self._audit.record(actor.name, "filter.removed", box.name, "success")

    async def _rule(self, mailbox_id: str, rule_id: str) -> FilterRule:
        rule = await self._repository.in_mailbox(mailbox_id, rule_id)
        if rule is None:
            raise LookupError(rule_id)
        return rule
