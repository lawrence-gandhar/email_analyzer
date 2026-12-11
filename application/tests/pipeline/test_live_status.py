"""Each email of a run says where it stands: in the run's own memory, then on the Results page."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

from app.runs.store import RunStore
from app.runstate import STUCK_AFTER, live_state
from tests.conftest import get
from tests.pipeline.fakes import FakeLLM, failing
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_results_web import add_result
from tests.runs.test_runs import alice_with_mailbox, run, sessions, tracked  # noqa: F401 - the fixture

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


def ago(minutes: float) -> str:
    return (NOW - timedelta(minutes=minutes)).isoformat()


def test_stuck_means_five_minutes_without_progress():
    assert STUCK_AFTER == timedelta(minutes=5)
    said = lambda state, item, run_at=0: live_state({"state": state, "at": ago(item)}, ago(run_at), NOW)  # noqa: E731
    assert said("waiting", 60) == "waiting"  # queued: only the run has to be alive
    assert said("running", 4) == "running" and said("running", 6) == "stuck"
    assert said("waiting", 60, run_at=6) == "stuck" and said("done", 6, run_at=6) == "stuck"  # the worker died
    assert said("done", 1) == "running"  # analyzed, not saved yet
    assert said("failed", 60, run_at=60) == "failed"


def test_each_email_moves_from_waiting_to_done_or_failed(sessions):  # noqa: F811
    seen = []

    class Watching(FakeLLM):
        async def generate(self, system, user, schema):
            [(_, _, items)] = await RunStore(redis).live("alice")
            seen.append({key: item["state"] for key, item in items.items()})
            if "body 2" in user and schema.__name__ == "SummaryReply":
                raise failing()
            return await super().generate(system, user, schema)

    service, redis = tracked(sessions, FakeSources(), FetchingProvider([mail(1), mail(2)]), Watching())
    final = {}
    finish = service._tracker.finish

    async def remember(run_id, *rest):
        [(_, _, items)] = await RunStore(redis).live("alice")
        final.update(items)
        return await finish(run_id, *rest)

    service._tracker.finish = remember
    run(service.run_mailbox("m1"))
    assert set(seen[0]) == {"<1@x>", "<2@x>"} and "running" in seen[0].values()
    assert (final["<1@x>"]["state"], final["<2@x>"]["state"]) == ("done", "failed")
    assert final["<2@x>"]["reason"] and final["<1@x>"]["subject"] == "Refund"
    assert run(RunStore(redis).live("alice")) == [] and not redis.hashes  # nothing is left behind


def going(redis, owner, mailbox, items, at=None):
    """A run in progress holding these emails."""
    store, at = RunStore(redis), at or datetime.now(UTC)

    async def go():
        run_id = await store.create(owner=owner, mailbox_id=mailbox, mailbox_name="Support inbox", kind="mailbox")
        for key, (state, subject, direction) in items.items():
            await store.put_item(run_id, key, {"state": state, "subject": subject, "sender": "bob@example.com",
                                               "direction": direction, "at": at.isoformat()})
        await redis.hset(f"run:{run_id}", "at", at.isoformat())
        return run_id

    return asyncio.run(go())


def test_results_list_the_emails_being_analyzed_with_their_icons(web, redis):
    ident = alice_with_mailbox(web)
    run_id = going(redis, "alice", ident, {"<2@x>": ("running", "Now reading", "in"),
                                           "<3@x>": ("waiting", "Next in line", "out"),
                                           "<4@x>": ("failed", "Went wrong", "in")})
    going(redis, "bob", ident, {"<5@x>": ("running", "Bob only", "in")})
    page = get(web, "/results").text
    assert "Now reading" in page and "Next in line" in page and "Bob only" not in page
    assert "spinner-border" in page and "la-clock" in page and "la-exclamation-circle" in page
    assert f'hx-get="/runs/{run_id}"' in page and "every 4s" in page
    received = get(web, "/results?show=in").text
    assert "Now reading" in received and "Next in line" not in received


def test_a_silent_run_shows_a_snowflake_and_a_saved_email_a_tick(web, redis):
    ident = alice_with_mailbox(web)
    add_result(web, ident, "<1@x>")
    old = datetime.now(UTC) - timedelta(minutes=30)
    going(redis, "alice", ident, {"<1@x>": ("done", "Refund please", "in"), "<2@x>": ("running", "Left behind", "in")},
          at=old)
    page = get(web, "/results").text
    assert "la-snowflake" in page and "la-check-circle" in page
    assert page.count("Refund please") >= 1 and page.count("ui-status--") == 2  # one icon per email
    assert "every 4s" not in page  # nothing is moving


def test_an_email_analyzed_again_shows_the_live_icon_on_its_own_row(web, redis):
    ident = alice_with_mailbox(web)
    add_result(web, ident, "<1@x>")
    going(redis, "alice", ident, {"<1@x>": ("running", "Refund please", "in")}, at=datetime.now(UTC) + timedelta(seconds=5))
    page = get(web, "/results").text
    assert "ui-status--running" in page and page.count("ui-status--") == 1
