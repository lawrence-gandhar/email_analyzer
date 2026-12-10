"""Who a mail is from and to, which conversation it belongs to, and whether it carries a quote."""

import pytest

from app.mailrules import address_of, carries_quote, client_of, is_automated, our_domains, side


def test_an_address_is_taken_out_of_its_display_form():
    assert address_of('"Bob Smith" <Bob@Acme.COM>') == "bob@acme.com"
    assert address_of("not an address") == ""


def test_our_domains_are_the_mailbox_domain_and_the_configured_ones_but_never_free_mail():
    assert our_domains("me@agency.com", ["Agency.co.uk"]) == {"agency.com", "agency.co.uk"}
    assert our_domains("me@gmail.com", []) == frozenset()
    assert our_domains("loginname", []) == frozenset()


def test_a_client_is_a_domain_or_for_free_mail_the_whole_address():
    assert client_of("bob@acme.com") == "acme.com"
    assert client_of("bob@gmail.com") == "bob@gmail.com"


@pytest.mark.parametrize("sender, recipients, expected", [
    ("bob@acme.com", ["me@agency.com"], ("in", "acme.com")),
    ("me@agency.com", ["colleague@agency.com", "bob@acme.com"], ("out", "acme.com")),
    ("me@agency.com", ["colleague@agency.com"], None),  # internal only
    ("colleague@agency.com", ["me@agency.com"], None),
])
def test_side_says_the_direction_and_the_client(sender, recipients, expected):
    assert side(sender, recipients, "me@agency.com", frozenset({"agency.com"})) == expected


def test_without_a_company_domain_only_the_mailbox_itself_is_us():
    assert side("me@gmail.com", ["bob@acme.com"], "me@gmail.com", frozenset()) == ("out", "acme.com")
    assert side("bob@acme.com", ["me@gmail.com"], "me@gmail.com", frozenset()) == ("in", "acme.com")


@pytest.mark.parametrize("sender, flag, expected", [
    ("no-reply@acme.com", False, True), ("noreply@acme.com", False, True),
    ("notifications@acme.com", False, True), ("bob@acme.com", True, True), ("bob@acme.com", False, False)])
def test_automated_mail_is_recognised(sender, flag, expected):
    assert is_automated(sender, flag) is expected


@pytest.mark.parametrize("subject, names, expected", [
    ("Re: your question", ["Website Proposal V1.pdf"], True),
    ("Quotation for phase 2", [], False),  # a subject alone, with nothing attached, sends no quote
    ("Quotation for phase 2", ["scope.pdf"], True),
    ("Our estimate", ["SOW.docx"], True),
    ("Re: bug", ["screenshot.png"], False),
    ("Re: quick question", ["image001.jpg"], False)])
def test_a_quote_is_recognised_by_its_attachment_or_subject(subject, names, expected):
    assert carries_quote(subject, names) is expected
