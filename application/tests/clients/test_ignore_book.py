"""What the ignore list matches, and what still gets through."""

import time

from app.clientbook import BLOCKED, CLIENT, Book
from tests.pipeline.fakes_mail import mail


def book(*rules, active=(), blocked=()) -> Book:
    return Book(active=frozenset(active), blocked=frozenset(blocked), ignored=tuple(rules))


def from_(sender: str, **options) -> str | None:
    return options.pop("by").verdict(mail(1, sender=sender), **options)


def sent_to(book_: Book, *to: str) -> str | None:
    from dataclasses import replace

    return book_.verdict(replace(mail(1, sender="me@us.com"), to=to), sent=True)


def test_an_address_is_matched_whole_and_without_the_display_name():
    ignoring = book(("address", "mailer@shopify.com"))
    assert from_("Shopify <Mailer@Shopify.com>", by=ignoring) == BLOCKED
    assert from_("othermailer@shopify.com", by=ignoring) is None


def test_a_domain_takes_its_subdomains_but_not_a_look_alike():
    ignoring = book(("domain", "microsoft.com"))
    assert from_("a@microsoft.com", by=ignoring) == from_("a@mail.microsoft.com", by=ignoring) == BLOCKED
    assert from_("a@notmicrosoft.com", by=ignoring) is None


def test_a_pattern_is_searched_in_the_address_only_and_ignores_case():
    ignoring = book(("pattern", "no-?reply"))
    assert from_("account-security-NOREPLY@x.com", by=ignoring) == BLOCKED
    assert from_("No Reply <bob@x.com>", by=ignoring) is None


def test_a_slow_pattern_gives_up_and_matches_nothing():
    ignoring = book(("pattern", r"^(\w+\.?)+(\w+\.?)+(\w+\.?)+!$"))
    began = time.monotonic()
    assert from_("a" * 200 + "@x.com", by=ignoring) is None
    assert time.monotonic() - began < 2


def test_a_sent_email_is_ignored_only_when_everyone_it_went_to_is():
    ignoring = book(("pattern", "noreply"))
    assert sent_to(ignoring, "noreply@x.com", "me@us.com") == BLOCKED  # our own address does not count
    assert sent_to(ignoring, "noreply@x.com", "bob@x.com") is None
    assert sent_to(ignoring) is None


def test_an_added_client_wins_and_one_that_is_off_stays_off():
    ignoring = book(("domain", "x.com"), active=["bob@x.com"], blocked=["carol@x.com"])
    assert from_("bob@x.com", by=ignoring) == CLIENT and from_("carol@x.com", by=ignoring) == BLOCKED
    assert from_("dan@x.com", by=ignoring) == BLOCKED
    assert ignoring.reads(mail(1, sender="dan@x.com"), matched=True) is False


def test_the_list_is_part_of_the_version_only_when_there_is_one():
    assert Book().listed() == [] and Book(active=frozenset({"a@x.com"})).listed() == [["a@x.com"], []]
    assert book(("domain", "x.com")).listed() == [[], [], [("domain", "x.com")]]


def test_a_run_gives_ignored_mail_to_no_model_and_stores_nothing(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from service_kit.db import Base

    from tests.pipeline.fakes import FakeLLM
    from tests.pipeline.fakes_mail import FakeSources, FetchingProvider
    from tests.pipeline.test_service import run, service

    url = f"sqlite:///{tmp_path}/i.db"
    Base.metadata.create_all(create_engine(url))
    sessions = async_sessionmaker(create_async_engine(url.replace("sqlite:", "sqlite+aiosqlite:")), expire_on_commit=False)
    sources, llm = FakeSources(), FakeLLM()
    sources.client_book = book(("domain", "example.com"))
    summary = run(service(sessions, sources, FetchingProvider([mail(1)]), llm).run_mailbox("m1"))
    assert (summary.fetched, summary.matched, llm.count()) == (1, 0, 0)
