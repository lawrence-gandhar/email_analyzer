"""The address list decides before the rules do."""

from types import SimpleNamespace

from app.clientbook import Book

BOOK = Book({"ann@acme.com": "Acme", "old@gone.com": "Gone"}, frozenset({"ann@acme.com"}),
            frozenset({"old@gone.com"}))


def mail(sender="x@else.com", to=(), cc=()):
    return SimpleNamespace(sender=sender, to=to, cc=cc)


def test_an_active_client_is_read_whatever_the_rules_say():
    assert BOOK.reads(mail("Ann <ANN@acme.com>"), matched=False)


def test_a_blocked_client_is_not_read_even_when_a_rule_matches():
    assert not BOOK.reads(mail("old@gone.com"), matched=True)


def test_anyone_else_follows_the_rules():
    assert BOOK.reads(mail("bob@acme.com"), matched=True)
    assert not BOOK.reads(mail("bob@acme.com"), matched=False)


def test_sent_mail_goes_by_who_it_went_to_and_blocked_wins():
    assert BOOK.reads(mail("me@us.com", to=("ann@acme.com",)), matched=False, sent=True)
    assert not BOOK.reads(mail("me@us.com", to=("ann@acme.com",), cc=("old@gone.com",)), matched=True, sent=True)


def test_a_listed_address_is_named_and_others_keep_the_domain():
    assert BOOK.client_of("ann@acme.com") == "Acme"
    assert BOOK.client_of("bob@acme.com") == "acme.com"


def test_an_empty_list_has_nothing_to_tell():
    assert Book().listed() == []
