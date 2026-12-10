"""Who is involved, who has gone silent, and whether the relationship hangs on one person."""

from app.contacts.pipeline import contacts, dependency
from app.ledger.silence import Message, clients
from tests.contacts.lines import NOW, line


def silence(lines):
    """As the application does it: the ledger's own judgement, one contact at a time."""
    messages = [Message("", thread, direction, address, at) for address, thread, direction, at in lines]
    return {c.name: c.gone_quiet for c in clients(messages, NOW)}


def by_address(lines):
    return {c.address: c for c in contacts(lines, NOW, silence)}


def test_each_contact_is_counted_from_what_they_wrote_and_were_sent():
    found = by_address([line(1, 5, score=0.5, to=["carol@acme.com"]), line(2, 20, score=-0.1),
                        line(3, 2, "out", to=["carol@acme.com", "bob@acme.com"])])
    bob, carol = found["bob@acme.com"], found["carol@acme.com"]
    assert (bob.wrote, bob.included, bob.scored, round(bob.mean_score, 2)) == (2, 1, 2, 0.2)
    assert (carol.wrote, carol.included, carol.mean_score, carol.last_wrote) == (0, 2, None, None)
    assert [c.address for c in contacts([line(1, who="a@acme.com"), line(2), line(3)], NOW, silence)] == [
        "bob@acme.com", "a@acme.com"]


def test_an_email_in_two_mailboxes_counts_once():
    assert by_address([line(1), line(1, owner="carl")])["bob@acme.com"].wrote == 1


def test_a_contact_who_used_to_write_often_has_gone_quiet():
    regular = [line(n, 40 + n * 2) for n in range(10)] + [line(50 + n, 40 + n * 2, "out", to=["bob@acme.com"])
                                                         for n in range(8)]
    talking = [line(100 + n, 1 + n * 3, who="carol@acme.com") for n in range(10)]
    found = by_address(regular + talking)
    assert found["bob@acme.com"].silent and not found["carol@acme.com"].silent


def mostly_alice(alice: int, carl: int, both: int = 0):
    return ([line(n, owner="alice") for n in range(alice)] + [line(100 + n, owner="carl") for n in range(carl)]
            + [line(200 + n, owner=owner) for n in range(both) for owner in ("alice", "carl")])


def test_one_colleague_holding_four_fifths_is_a_risk():
    found = dependency(mostly_alice(18, 2))
    assert (found.person, found.share, found.total) == ("alice", 90, 20)
    assert dependency(mostly_alice(15, 5)).person == ""
    # Mail both of them hold is not mail only one of them knows.
    assert dependency(mostly_alice(2, 2, both=16)).person == ""


def test_nothing_is_claimed_from_one_mailbox_or_too_little_mail():
    assert dependency(mostly_alice(20, 0)).person == "" and dependency(mostly_alice(20, 0)).people == 1
    assert dependency(mostly_alice(12, 1)).person == ""


def test_only_one_contact_ever_writing_is_a_risk_once_every_row_has_been_read():
    ones = [line(n) for n in range(15)]
    assert dependency(ones).only_contact == "bob@acme.com"
    assert dependency(ones[:14]).only_contact == ""
    assert dependency([*ones, line(20, who="carol@acme.com")]).only_contact == ""
    assert dependency([*ones, line(20, who="", read=False)]).only_contact == ""
