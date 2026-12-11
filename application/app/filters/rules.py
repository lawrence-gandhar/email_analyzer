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


def _from(sender: str, rule: FilterRule, value: str) -> bool:
    if rule.match == "contains":
        return value in sender.lower()
    if rule.match == "equals":
        return (_address(sender) or sender.strip().lower()) == value
    return rule.match == "domain" and _domain(sender) == value


def _one(email: RawEmail, rule: FilterRule, sent: bool) -> bool:
    value = rule.value.strip().lower()
    if rule.field == "subject":
        subject = email.subject.strip().lower()
        return value in subject if rule.match == "contains" else subject == value if rule.match == "equals" else False
    if rule.field == "from":
        # On mail we sent we are always the sender, so the rule is about who it went to.
        return any(_from(who, rule, value) for who in ((*email.to, *email.cc) if sent else (email.sender,)))
    return False


def matches(email: RawEmail, rules: Sequence[FilterRule], sent: bool = False) -> bool:
    """True when any enabled rule matches. With no enabled rule nothing is read."""
    return any(rule.is_enabled and _one(email, rule, sent) for rule in rules)
