"""Which emails a mailbox's rules let through."""

import pytest

from app.filters.models import FilterRule
from app.filters.rules import matches
from app.mail_providers.base import RawEmail


def email(subject="Hello", sender="Bob <bob@example.com>") -> RawEmail:
    return RawEmail(uid=1, message_id="<1@x>", subject=subject, sender=sender, date=None, text="t", html=None)


def rule(field="subject", match="contains", value="invoice", enabled=True) -> FilterRule:
    return FilterRule(mailbox_id="m", field=field, match=match, value=value, is_enabled=enabled)


def test_no_rules_lets_nothing_through():
    assert matches(email(), []) is False


def test_disabled_rules_are_ignored():
    assert matches(email("Invoice 1"), [rule(enabled=False)]) is False


@pytest.mark.parametrize(("subject", "expected"), [
    ("Your INVOICE is ready", True), ("invoice", True), ("Receipt", False), ("", False)])
def test_subject_contains_ignores_case(subject, expected):
    assert matches(email(subject), [rule()]) is expected


def test_subject_equals_must_match_the_whole_subject():
    equals = [rule(match="equals", value="Invoice")]
    assert matches(email("  invoice "), equals) is True
    assert matches(email("Invoice 2"), equals) is False


def test_from_contains_searches_the_whole_sender():
    assert matches(email(sender="Ann Acme <ann@mail.com>"), [rule("from", "contains", "acme")]) is True
    assert matches(email(sender="ann@mail.com"), [rule("from", "contains", "acme")]) is False


def test_from_equals_compares_the_address_not_the_display_name():
    equals = [rule("from", "equals", "Bob@Example.com")]
    assert matches(email(sender='"Boss" <bob@example.com>'), equals) is True
    assert matches(email(sender="Bobby <bobby@example.com>"), equals) is False


@pytest.mark.parametrize(("sender", "expected"), [
    ("Bob <bob@Acme.com>", True), ("bob@acme.com", True), ("bob@sub.acme.com", False),
    ("bob@notacme.com", False), ("Acme Corp", False), ("", False)])
def test_from_domain_is_the_exact_domain_of_the_address(sender, expected):
    assert matches(email(sender=sender), [rule("from", "domain", "acme.com")]) is expected


def test_any_enabled_rule_is_enough():
    rules = [rule(value="invoice"), rule("from", "domain", "acme.com"), rule(value="refund", enabled=False)]
    assert matches(email("Refund", "x@acme.com"), rules) is True
    assert matches(email("Refund", "x@other.com"), rules) is False
    assert matches(email("Your invoice", "x@other.com"), rules) is True


@pytest.mark.parametrize(("match", "value"), [("equals", "ann@client.com"), ("contains", "client"),
                                              ("domain", "client.com")])
def test_from_rule_matches_recipients_on_sent_mail(match, value):
    ours = RawEmail(uid=1, message_id="<1@x>", subject="Hello", sender="Me <me@agency.com>", date=None, text="t",
                    html=None, to=("bob@other.com",), cc=("ann@client.com",))
    assert matches(ours, [rule("from", match, value)], sent=True) is True
    assert matches(ours, [rule("from", match, value)]) is False


def test_from_rule_on_sent_mail_ignores_the_sender_and_subject_rules_are_unchanged():
    ours = RawEmail(uid=1, message_id="<1@x>", subject="Your invoice", sender="me@agency.com", date=None, text="t",
                    html=None, to=("bob@other.com",))
    assert matches(ours, [rule("from", "domain", "agency.com")], sent=True) is False
    assert matches(ours, [rule()], sent=True) is True
