"""The dashboards, KPIs and briefing pages, filled from what the other features stored."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from service_kit.db import create_engine_and_sessions

from app.actions.models import Action
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.observations.models import Observation
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, sign_in
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import db, store
from tests.pipeline.test_results_web import add_result
from tests.test_scope_web import three_mailboxes

NOW = datetime.now(UTC)


@pytest.fixture
def world(web):
    """alice has a client waiting, an escalation, a late promise, praise, a new opportunity and an action due."""
    boxes = three_mailboxes(web)
    box = boxes["alice"]
    result = add_result(web, box, "<a1>", "Where is the report", body="we will cancel; great work")

    def line(message_id, direction, days):
        return MailMessage(mailbox_id=box, message_id=message_id, thread_key=message_id, direction=direction,
                           client="acme.com", sent_at=NOW - timedelta(days=days))

    def loop(kind, quote, **values):
        return OpenLoop(**{"mailbox_id": box, "fingerprint": quote, "loop_kind": kind, "client": "acme.com",
                           "thread_key": "<a1>", "message_id": "<a1>", "result_id": result, "quote": quote,
                           "opened_at": NOW - timedelta(hours=5), **values})

    def seen(kind, quote, **values):
        return Observation(mailbox_id=box, fingerprint=quote, message_id="<a1>", result_id=result, kind=kind,
                           client="acme.com", quote=quote, observed_at=NOW - timedelta(hours=5), **values)

    store(web, line("<out>", "out", 20), line("<a1>", "in", 4),
          loop("escalation", "we will cancel", subtype="churn"),
          loop("promise", "report by Monday", due="2026-01-05"),
          seen("appreciation", "great work"), seen("service_interest", "we want cloud", value="Cloud"),
          Action(mailbox_id=box, client="acme.com", rule="engagement", owner="alice", due="2000-01-01",
                 reason="Counted.", evidence="[]", evidence_at=NOW))
    return boxes


def build_briefings(web) -> int:
    from app.notifications.repository import NotificationRepository
    from app.settings.repository import SettingsRepository
    from app.settings.service import SettingsService
    from app.wiring import briefing_builder, notifier

    async def run():
        engine, sessions = create_engine_and_sessions(web.db_url.replace("sqlite:", "sqlite+aiosqlite:"))
        try:
            settings = SettingsService(SettingsRepository(sessions), None, None, {})
            return await briefing_builder(sessions, settings, notifier(NotificationRepository(sessions)))()
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_staff_tiles_keep_the_old_ones_and_add_what_is_theirs(web, world):
    sign_in(web, "alice", STAFF_PASSWORD)
    page = get(web, "/").text
    for label in ("Open loops", "Escalations", "Clients gone quiet", "Pending replies", "Late promises",
                  "Actions due", "Appreciation, last 30 days"):
        assert label in page, label


@pytest.mark.parametrize("view, expected", [
    ("leadership", ("Open escalations", "we will cancel", "Client feeling by month", "Messages by month")),
    ("business", ("New opportunities", "Without an owner", "Cloud")),
    ("delivery", ("Late promises", "report by Monday", "Pending replies", "Where is the report"))])
def test_management_has_three_dashboards_and_each_view_is_logged(web, world, view, expected):
    sign_in(web, "mia", STAFF_PASSWORD)
    page = get(web, f"/insights/dashboard?view={view}").text
    for part in (*expected, "recorded in the audit log"):
        assert part in page, part
    sign_out(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    assert get(web, f"/insights/dashboard?view={view}").status_code == 403


def test_management_reads_the_nine_kpis_with_their_definitions(web, world):
    sign_in(web, "mia", STAFF_PASSWORD)
    page = get(web, "/insights/kpis?days=7").text
    for part in ("Opportunities identified", "Unresolved issue rate", "Escalations and questions raised",
                 "Not enough data", "Previous 7 days"):
        assert part in page, part
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/insights/kpis").status_code == 403


def test_the_briefing_reaches_its_owner_and_management_and_hides_a_mailbox_made_private(web, world):
    assert build_briefings(web) >= 2 and build_briefings(web) == 0
    sign_in(web, "alice", STAFF_PASSWORD)
    page = get(web, "/briefing").text
    assert "Client risks" in page and "we will cancel" in page and "great work" in page
    assert "briefing is ready" in get(web, "/notifications").text
    assert get(web, "/insights/briefing").status_code == 403
    sign_out(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    assert "we will cancel" in get(web, "/insights/briefing").text
    with db(web) as session:
        session.query(Mailbox).filter(Mailbox.uuid == world["alice"]).update({"private": True})
        session.commit()
    assert "we will cancel" not in get(web, "/insights/briefing").text
