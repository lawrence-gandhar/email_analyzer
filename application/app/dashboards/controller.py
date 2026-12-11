"""The dashboards, KPIs and briefing pages. Management reads across every mailbox that is not private, and each view
is written to the audit log; Staff read the briefing of their own."""

import json
from datetime import UTC, datetime

from litestar import Controller, Request, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.auth import current_actor
from app.dashboards.builder import shown
from app.dashboards.kpis import PERIODS, kpis
from app.dashboards.page import VIEWS, dashboard_of, summed_up, view_tabs
from app.scope import own_mailboxes, visible_mailboxes

USE = "use_insights"


async def shared_boxes(request: Request) -> list[str]:
    """Tracked mailboxes not marked private: what a figure for Management may be made of."""
    return [m.uuid for m in await visible_mailboxes(request) if m.track_loops and not m.private]


async def seen(request: Request, event: str, target: str) -> int:
    """Record the view; gives back how many private mailboxes are left out."""
    actor = await current_actor(request)
    await request.app.state.audit.record(actor.name, event, target, "success", {})
    return await request.app.state.mailbox_service.left_out(actor)


async def briefing_page(request: Request, path: str, owner: str, mailbox_ids: set[str], base: str, chosen: str,
                        **extra) -> Template:
    stored = await request.app.state.briefing_service.latest(owner)
    row = next((row for row in stored if row.slot == chosen), stored[0] if stored else None)
    sections = shown(json.loads(row.sections), mailbox_ids) if row else []
    return app_page(request, "briefing.html", path, title="Briefing", path=path, briefing=row, sections=sections,
                    slots=[r.slot for r in stored], email_base=base, **extra)


class BriefingController(Controller):
    path = "/briefing"
    guards = [require("use_loops", "briefing")]

    @get()
    async def index(self, request: Request, date: str = "") -> Template:
        actor = await current_actor(request)
        mine = {m.uuid for m in await own_mailboxes(request)}
        return await briefing_page(request, self.path, actor.name, mine, "/results", date, logged=False, left_out=0)


class BriefingInsightController(Controller):
    path = "/insights/briefing"
    guards = [require(USE, "insights")]

    @get()
    async def index(self, request: Request, date: str = "") -> Template:
        left_out = await seen(request, "insight.briefing_viewed", date or "latest")
        return await briefing_page(request, self.path, "", set(await shared_boxes(request)), "/insights/email", date,
                                   logged=True, left_out=left_out)


class DashboardInsightController(Controller):
    path = "/insights/dashboard"
    guards = [require(USE, "insights")]

    @get()
    async def index(self, request: Request, view: str = "") -> Template:
        view = view if view in dict(VIEWS) else VIEWS[0][0]
        left_out = await seen(request, "insight.dashboard_viewed", view)
        now = datetime.now(UTC)
        overview = await request.app.state.overview(await shared_boxes(request), True, now)
        parts = dashboard_of(view, overview, now, "/insights/email")
        headline, lead = {"leadership": ("Clients at a glance.", "Needs attention"),
                          "business": ("The pipeline.", "In the pipeline"),
                          "delivery": ("Delivery.", "To deliver")}[view]
        return app_page(request, "dashboards.html", self.path, title="Dashboards", tabs=view_tabs(view, self.path),
                        headline=headline, summary=summed_up(lead, parts["tiles"]), left_out=left_out, **parts)


class KpiController(Controller):
    path = "/insights/kpis"
    guards = [require(USE, "insights")]

    @get()
    async def index(self, request: Request, days: str = "30") -> Template:
        period = int(days) if days in {str(p) for p in PERIODS} else 30
        left_out = await seen(request, "insight.kpis_viewed", str(period))
        now = datetime.now(UTC)
        facts = await request.app.state.kpi_facts(await shared_boxes(request), period, now)
        return app_page(request, "kpis.html", self.path, title="KPIs", path=self.path, periods=PERIODS, period=period,
                        left_out=left_out, rows=kpis(facts, now, period))
