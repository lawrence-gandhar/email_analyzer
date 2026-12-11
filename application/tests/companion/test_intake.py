"""Taking mail from the companion app: ten at a time, rules applied here, and only matching mail keeps its words."""

import json

import pytest
from sqlalchemy import create_engine, text

from tests.companion.test_api_auth import API, bearer, login
from tests.conftest import STAFF_PASSWORD, post, sign_in
from tests.mailboxes.test_mailboxes_web import LOCAL_FORM, mailbox_id, sign_out
from tests.test_staff_auth import add_staff


class App:
    """A signed-in companion app with a Local mailbox that has one rule: from ann@client.com."""

    def __init__(self, web, queue, *, rule=True, track=True) -> None:
        self.web, self.queue = web, queue
        add_staff(web, "alice")
        add_staff(web, "bob")
        sign_in(web, "alice", STAFF_PASSWORD)
        post(web, "/mailboxes", LOCAL_FORM | {"track_loops": "yes" if track else "no"})
        self.mailbox = mailbox_id(web)
        if rule:
            self.add_rule("from", "equals", "ann@client.com")
        sign_out(web)
        web.cookies.clear()
        self.tokens = login(web, "alice").json()

    def add_rule(self, field, match, value):
        reply = post(self.web, f"/mailboxes/{self.mailbox}/filters", {"field": field, "match": match, "value": value})
        assert reply.status_code in (200, 204, 303), reply.text

    def another_rule(self, field, match, value):
        sign_in(self.web, "alice", STAFF_PASSWORD)
        self.add_rule(field, match, value)
        sign_out(self.web)
        self.web.cookies.clear()

    def get(self, path):
        return self.web.get(f"{API}{path}", headers=bearer(self.tokens))

    def config(self):
        return self.get(f"/mailboxes/{self.mailbox}/config").json()

    def send(self, *messages, mailbox=None):
        return self.web.post(f"{API}/mailboxes/{mailbox or self.mailbox}/messages",
                             json={"messages": list(messages)}, headers=bearer(self.tokens))

    def rows(self):
        with create_engine(self.web.db_url.replace("+aiosqlite", "")).connect() as connection:
            return list(connection.execute(text("SELECT * FROM companion_message ORDER BY id")).mappings())


def mail(number=1, **changed):
    return {"folder": "inbox", "message_id": f"<{number}@client.com>", "subject": "Quote please",
            "sender": "Ann <ann@client.com>", "to": ["me@company.com"], "date": "2026-12-10T09:30:00+05:30",
            "text": "Please send the quote.", "attachments": ["brief.pdf"]} | changed


def other(number=9, **changed):
    return mail(number, sender="Zed <zed@elsewhere.com>", subject="Lunch", text="secret words") | changed


@pytest.fixture
def app(web, queue):
    return App(web, queue)


def test_the_app_lists_its_local_mailboxes_and_reads_the_rules(app):
    assert app.get("/mailboxes").json() == [{"id": app.mailbox, "name": "My computer", "address": "me@company.com"}]
    config = app.config()
    assert config["rules"] == [{"field": "from", "match": "equals", "value": "ann@client.com"}]
    assert (config["accepting"], config["batch_limit"], config["history_days"]) == (True, 10, 365)


def test_a_matching_email_is_stored_with_its_text_and_queued(app):
    assert app.send(mail()).json() == {"accepted": 1, "matched": 1, "duplicates": 0}
    row, = app.rows()
    assert (row["matched"], row["body_text"], row["subject"]) == (1, "Please send the quote.", "Quote please")
    assert app.queue.sent == [("pipeline.run_mailbox", app.mailbox)]


def test_an_unmatched_email_keeps_only_its_headers_and_queues_nothing(app):
    reply = app.send(other(folder="sent", sender="me@company.com", subject="Our proposal", to=["zed@elsewhere.com"],
                           attachments=["proposal.pdf"]))
    assert reply.json() == {"accepted": 1, "matched": 0, "duplicates": 0}
    row, = app.rows()
    assert (row["subject"], row["body_text"], row["body_html"], row["carries_quote"]) == ("", "", "", 1)
    assert json.loads(row["attachments"]) == [""]  # that there was one, never its name
    assert app.queue.sent == []


def test_with_tracking_off_an_unmatched_email_is_not_stored(web, queue):
    app = App(web, queue, track=False)
    assert app.send(other()).json() == {"accepted": 1, "matched": 0, "duplicates": 0}
    assert app.rows() == []


def test_the_same_batch_twice_counts_duplicates(app):
    batch = [mail(1), mail(2), other(3)]
    app.send(*batch)
    assert app.send(*batch).json() == {"accepted": 0, "matched": 0, "duplicates": 3}
    assert len(app.rows()) == 3 and len(app.queue.sent) == 1


def test_one_email_twice_in_a_batch_is_stored_once(app):
    assert app.send(mail(1), mail(1)).json() == {"accepted": 1, "matched": 1, "duplicates": 1}


def test_more_than_ten_is_refused_and_nothing_is_stored(app):
    reply = app.send(*[mail(n) for n in range(11)])
    assert reply.status_code == 413 and app.rows() == [] and app.queue.sent == []


def test_no_enabled_rule_means_nothing_is_taken(web, queue):
    app = App(web, queue, rule=False)
    assert app.config()["accepting"] is False
    assert app.send(mail()).json() == {"accepted": 0, "matched": 0, "duplicates": 0}
    assert app.rows() == []


def test_a_new_rule_changes_the_version_and_the_resent_email_is_taken_again(app):
    app.send(other(1))
    before, first = app.config()["rules_version"], app.rows()[0]["id"]
    app.another_rule("subject", "contains", "lunch")
    assert app.config()["rules_version"] != before
    assert app.send(other(1)).json() == {"accepted": 1, "matched": 1, "duplicates": 0}
    row, = app.rows()
    assert row["body_text"] == "secret words" and row["id"] > first  # a new number, so the run sees it


def test_a_reply_in_a_conversation_that_is_analyzed_keeps_its_text(app):
    app.send(mail(1))
    reply = mail(2, folder="sent", sender="me@company.com", to=["zed@elsewhere.com"], subject="Re: Quote please",
                 text="I'll send it by Friday.", in_reply_to="<1@client.com>")
    assert app.send(reply).json() == {"accepted": 1, "matched": 0, "duplicates": 0}
    assert app.rows()[1]["body_text"] == "I'll send it by Friday." and len(app.queue.sent) == 2
    stranger = reply | {"message_id": "<3@client.com>", "in_reply_to": "<77@x>", "references": ["<77@x>"]}
    app.send(stranger)
    assert app.rows()[2]["body_text"] == ""


def test_nul_characters_do_not_break_a_batch(app):
    assert app.send(mail(subject="a\u0000b", text="c\u0000d")).status_code == 200
    assert (app.rows()[0]["subject"], app.rows()[0]["body_text"]) == ("ab", "cd")


@pytest.mark.parametrize("bad", [{"folder": "drafts"}, {"message_id": ""}, {"date": "yesterday"}])
def test_a_message_that_makes_no_sense_is_refused(app, bad):
    assert app.send(mail() | bad).status_code == 400 and app.rows() == []


def test_a_message_without_a_date_is_taken(app):
    assert app.send(mail(date=None)).json()["matched"] == 1


def test_someone_elses_or_an_unknown_mailbox_is_404(app):
    app.tokens = login(app.web, "bob").json()
    assert app.get("/mailboxes").json() == []
    assert app.send(mail()).status_code == 404
    assert app.get(f"/mailboxes/{app.mailbox}/config").status_code == 404
    assert app.send(mail(), mailbox="f" * 32).status_code == 404


def test_a_disabled_mailbox_takes_nothing(app):
    sign_in(app.web, "alice", STAFF_PASSWORD)
    post(app.web, f"/mailboxes/{app.mailbox}/disable", {})
    sign_out(app.web)
    app.web.cookies.clear()
    assert app.config()["accepting"] is False and app.send(mail()).json()["accepted"] == 0 and app.rows() == []


def test_a_body_over_a_million_characters_is_cut(app):
    app.send(mail(text="x" * 1_200_000))
    assert len(app.rows()[0]["body_text"]) == 1_000_000


OURS = {"folder": "sent", "sender": "me@company.com", "to": ["ann@client.com"], "subject": "Our offer"}


def test_sent_mail_to_a_ruled_address_is_matched_and_keeps_its_text(app):
    assert app.send(mail(**OURS)).json() == {"accepted": 1, "matched": 1, "duplicates": 0}
    row, = app.rows()
    assert (row["matched"], row["subject"], row["body_text"]) == (1, "Our offer", "Please send the quote.")


def test_a_reply_stored_unmatched_becomes_matched_when_sent_again(app):
    """A reply kept for its promises, then matched by a new rule: it must be taken for full analysis."""
    reply = mail(2, folder="sent", sender="me@company.com", to=["zed@elsewhere.com"], subject="Re: Quote please",
                 in_reply_to="<1@client.com>")
    app.send(mail(), reply)
    assert [r["matched"] for r in app.rows()] == [1, 0]
    app.another_rule("subject", "contains", "quote")
    assert app.send(reply).json()["matched"] == 1
    assert [r["matched"] for r in app.rows()] == [1, 1]


def test_the_matching_change_makes_apps_send_again():
    from app.companion.intake import MATCHING

    assert MATCHING == "2"
