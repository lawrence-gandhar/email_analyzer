"""Building the briefings that are due, storing them, and taking mail-derived lines out when mail is deleted."""

import asyncio
import json
from datetime import UTC, datetime

from service_kit.db import create_engine_and_sessions

from app.dashboards.facts import Client, Overview, Praise
from app.dashboards.models import Briefing
from app.dashboards.repository import BriefingRepository
from app.dashboards.service import Audience, BriefingService
from tests.conftest import post, sign_in, STAFF_PASSWORD
from tests.pipeline.test_clearing_web import all_of, store
from tests.test_scope_web import three_mailboxes

NOW = datetime(2026, 12, 10, 8, tzinfo=UTC)


def build_due(web, audiences, overview, frequency="daily", times=1):
    told = []

    async def read(mailbox_ids, merged, now):
        return overview

    async def notify(username, title, body, tone):
        told.append((username, title, body))

    async def run():
        engine, sessions = create_engine_and_sessions(web.db_url.replace("sqlite:", "sqlite+aiosqlite:"))
        service = BriefingService(BriefingRepository(sessions), lambda: NOW)
        try:
            return [await service.build_due(frequency, 7, "UTC", audiences, read, notify) for _ in range(times)]
        finally:
            await engine.dispose()

    return asyncio.run(run()), told


def test_each_audience_gets_one_briefing_for_a_slot_and_is_told_once(web):
    overview = Overview(clients=[Client("acme.com", ("m1",), 40, "At risk")])
    built, told = build_due(web, [Audience("alice", ["m1"], ["alice"]), Audience("", ["m1"], ["mia", "max"])],
                            overview, times=2)
    assert built == [2, 0]
    assert [(row.owner_username, row.slot) for row in all_of(web, Briefing)] == [("alice", "2026-12-10"),
                                                                                ("", "2026-12-10")]
    assert [name for name, _, _ in told] == ["alice", "mia", "max"]
    assert "1 item" in told[0][2]


def test_a_briefing_with_nothing_in_it_is_kept_and_nobody_is_told(web):
    built, told = build_due(web, [Audience("alice", ["m1"], ["alice"])], Overview(), "weekly")
    assert built == [1] and told == [] and all_of(web, Briefing)[0].slot == "2026-12-07"


def test_clearing_a_mailbox_takes_its_lines_out_of_stored_briefings(web):
    boxes = three_mailboxes(web)
    alice, bob = boxes["alice"], boxes["bob"]
    sections = [{"key": "good", "title": "Good", "lines": [
        {"client": "a", "mailboxes": [alice], "text": "x", "quote": "gone", "result_id": ""},
        {"client": "b", "mailboxes": [bob], "text": "y", "quote": "kept", "result_id": ""},
        {"client": "c", "mailboxes": [bob, alice], "text": "z", "quote": "gone too", "result_id": ""}]}]
    store(web, Briefing(owner_username="", frequency="daily", slot="2026-12-10", sections=json.dumps(sections)))
    sign_in(web, "alice", STAFF_PASSWORD)
    assert post(web, "/results/clear", {}).status_code in (200, 204)
    left = json.loads(all_of(web, Briefing)[0].sections)[0]["lines"]
    assert [line["quote"] for line in left] == ["kept"]
