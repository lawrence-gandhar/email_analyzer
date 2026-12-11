"""The list itself: what is accepted, and the book it makes."""

import pytest
from ai_kit.errors import Rejected

from app.clients.models import ClientEmail
from tests.clients.helpers import add_client, all_of, run


def test_addresses_are_stored_bare_and_lower_case(web):
    add_client(web, emails="Ann <ANN@Acme.com>, bill@acme.com\nann@acme.com")
    assert [row.address for row in all_of(web, ClientEmail)] == ["ann@acme.com", "bill@acme.com"]


def test_the_book_knows_the_client(web):
    add_client(web)
    book = run(web, web.app.state.client_service.book, "alice")
    assert book.names == {"ann@acme.com": "Acme"} and book.active == {"ann@acme.com"}


def test_one_persons_list_is_not_anothers(web):
    add_client(web)
    assert run(web, web.app.state.client_service.book, "bob").names == {}
    add_client(web, owner="bob")


@pytest.mark.parametrize("given, field", [
    ({"name": "acme", "emails": "z@z.com"}, "name"),
    ({"name": "Other"}, "emails"),
    ({"name": "a/b", "emails": "z@z.com"}, "name"),
    ({"name": "Other", "emails": "nonsense"}, "emails"),
    ({"name": "Other", "emails": ""}, "emails"),
    ({"name": "Other", "emails": "z@z.com", "amount": "0"}, "amount"),
    ({"name": "Other", "emails": "z@z.com", "amount": "366"}, "amount"),
    ({"name": "Other", "emails": "z@z.com", "unit": "years"}, "unit"),
])
def test_what_is_refused(web, given, field):
    add_client(web)
    with pytest.raises(Rejected) as refusal:
        add_client(web, **given)
    assert field in refusal.value.errors


def test_retention_may_be_minutes_or_hours(web):
    assert add_client(web, amount="1", unit="minutes").retention.total_seconds() == 60
    assert add_client(web, "B", "b@b.com", "8760", "hours").retention.days == 365
