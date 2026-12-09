"""Which emails a mailbox's rules let through. Pure: no database, no network."""

from collections.abc import Sequence
from email.utils import parseaddr

from app.filters.models import FilterRule
from app.mail_providers.base import RawEmail


def _address(sender: str) -> str:
    return (parseaddr(sender)[1] or "").lower()


def _domain(sender: str) -> str:
    address = _address(sender)
    return address.rsplit("@", 1)[1] if "@" in address else ""


def _one(email: RawEmail, rule: FilterRule) -> bool:
    value = rule.value.strip().lower()
    if rule.field == "subject":
        subject = email.subject.strip().lower()
        return value in subject if rule.match == "contains" else subject == value if rule.match == "equals" else False
    if rule.field == "from":
        if rule.match == "contains":
            return value in email.sender.lower()
        if rule.match == "equals":
            return (_address(email.sender) or email.sender.strip().lower()) == value
        if rule.match == "domain":
            return _domain(email.sender) == value
    return False


def matches(email: RawEmail, rules: Sequence[FilterRule]) -> bool:
    """True when any enabled rule matches. With no enabled rule nothing is read."""
    return any(rule.is_enabled and _one(email, rule) for rule in rules)
