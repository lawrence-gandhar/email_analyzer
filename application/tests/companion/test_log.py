"""Everything a companion app does is logged; nothing from an email and no secret ever is."""

import json
import logging

import pytest

from tests.companion.test_api_auth import API, bearer, login
from tests.companion.test_intake import App, mail
from tests.conftest import STAFF_PASSWORD


@pytest.fixture
def app(web, queue):
    return App(web, queue)


def entries(app):
    from sqlalchemy import create_engine, text

    with create_engine(app.web.db_url.replace("+aiosqlite", "")).connect() as connection:
        rows = connection.execute(text("SELECT * FROM companion_log ORDER BY id")).mappings()
        return [dict(row) | {"detail": json.loads(row["detail"])} for row in rows]


def events(app):
    return [(e["event"], e["owner_username"], e["level"]) for e in entries(app)]


def finish(app):
    return app.web.post(f"{API}/mailboxes/{app.mailbox}/sync/finish", json={"sent": 1, "matched": 1},
                        headers=bearer(app.tokens))


def send_log(app, *items):
    return app.web.post(f"{API}/logs", json={"entries": list(items)}, headers=bearer(app.tokens))


def test_sign_ins_batches_and_syncs_are_recorded_with_counts(app):
    app.send(mail())
    finish(app)
    assert events(app) == [("login", "alice", "info"), ("batch", "alice", "info"), ("sync_finished", "alice", "info")]
    batch = entries(app)[1]["detail"]
    assert (batch["count"], batch["accepted"], batch["matched"], batch["duplicates"]) == (1, 1, 1, 0)
    assert batch["bytes"] > 0 and "duration_ms" in batch


def test_a_failed_sign_in_and_a_rejected_request_are_recorded(app):
    login(app.web, "alice", "wrong-password")
    app.send(*[mail(n) for n in range(11)])
    app.web.get(f"{API}/mailboxes", headers={"Authorization": "Bearer nonsense"})
    found = events(app)
    assert ("login_failed", "alice", "warning") in found and ("rejected", "alice", "warning") in found
    assert ("rejected", "", "warning") in found
    assert [e["detail"]["status"] for e in entries(app) if e["event"] == "rejected"] == [413, 401]


def test_a_server_error_is_recorded_without_its_message(app):
    async def broken(*args):
        raise RuntimeError("secret words from an email")

    app.web.app.state.companion_intake.receive = broken
    assert app.send(mail()).status_code == 500
    assert entries(app)[-1]["event"] == "failed" and entries(app)[-1]["level"] == "error"
    assert "secret words" not in json.dumps(entries(app), default=str)


def test_what_the_app_saw_while_offline_is_kept_with_its_own_time(app):
    reply = send_log(app, {"level": "error", "event": "network_failed", "at": "2026-12-11T04:00:00+00:00",
                           "detail": {"error": "timeout", "attempts": 3, "subject": "Salary", "password": "hunter2",
                                      "version": "the whole email text"}})
    assert reply.status_code == 204, reply.text
    entry = entries(app)[-1]
    assert entry["event"] == "app.network_failed" and entry["happened_at"].startswith("2026-12-11 04:00")
    assert entry["detail"] == {"error": "timeout", "attempts": 3}


@pytest.mark.parametrize("bad", [{"level": "loud"}, {"event": "Subject: salary"}, {"at": "noon"}])
def test_a_log_entry_that_makes_no_sense_is_refused(app, bad):
    item = {"level": "info", "event": "started", "at": "2026-12-11T04:00:00+00:00", "detail": {}} | bad
    assert send_log(app, item).status_code == 400


def test_more_than_a_hundred_entries_are_refused(app):
    item = {"level": "info", "event": "started", "at": "2026-12-11T04:00:00+00:00", "detail": {}}
    assert send_log(app, *[item] * 101).status_code == 413
    assert send_log(app).status_code == 400


def test_no_password_token_or_mail_reaches_the_logs(app, caplog):
    caplog.set_level(logging.INFO)  # the level the server runs at; below it the database driver logs rows
    app.send(mail(subject="Very private subject", text="very private body"))
    login(app.web, "alice", STAFF_PASSWORD)
    app.web.post(f"{API}/refresh", json={"refresh_token": app.tokens["refresh_token"]})
    stored = json.dumps(entries(app), default=str) + caplog.text
    for secret in (STAFF_PASSWORD, app.tokens["access_token"], app.tokens["refresh_token"], "Very private",
                   "very private", "ann@client.com"):
        assert secret not in stored
