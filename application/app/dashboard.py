"""The landing page: usage, spend and service health for the Admin, what is waiting for Staff."""

from datetime import UTC, datetime

from litestar.params import Parameter
from litestar import Request, get
from litestar.response import Template
from service_kit.audit.presenter import activity_table
from service_kit.auth.guards import require
from service_kit.health import run_checks
from service_kit.permissions import Actor
from service_kit.web import app_page, shown_name
from ui_kit import Badge, Column, Table, Tile

from app.analytics import view
from app.analytics.controller import overview
from app.auth import current_actor
from app.dashboards.page import VIEWS, dashboard_of, staff_tiles, summed_up, view_tabs
from app.ledger.controller import my_clients
from app.scope import own_mailboxes

CHECK_NAMES = {"database": "Application database", "redis": "Job queue"}


async def staff_parts(request: Request, days: str, view_name: str = "") -> dict:
    """Everything about a Staff member's own mail: what is waiting, what was analyzed and spent, and their
    clients."""
    state = request.app.state
    mailboxes = await own_mailboxes(request)
    entries = await state.loop_service.queue([m.uuid for m in mailboxes])
    escalations = sum(entry.loop.loop_kind == "escalation" for entry in entries)
    quiet = sum(client.gone_quiet for client in await my_clients(request))
    now = datetime.now(UTC)
    tracked = [m.uuid for m in mailboxes if m.track_loops]
    mine = await state.overview(tracked, False, now)
    waiting = [Tile("Open loops", str(len(entries)), "la-tasks"),
               Tile("Escalations", str(escalations), "la-exclamation-triangle", "danger" if escalations else "neutral"),
               Tile("Clients gone quiet", str(quiet), "la-user-clock", "warning" if quiet else "neutral"),
               *staff_tiles(mine, now)]
    usage = await overview(request, days, (await current_actor(request)).name)
    report = usage["report"]
    view_name = view_name if view_name in dict(VIEWS) else VIEWS[0][0]
    clients = dashboard_of(view_name, mine, now, "/results")
    name = shown_name(request, request.session.get("staff"))
    headline, summary = {
        "leadership": (f"Welcome back, {name}.", summed_up("Waiting for you", waiting)),
        "business": ("Your pipeline.", summed_up("In your pipeline", clients["tiles"])),
        "delivery": ("Your delivery.", summed_up("To deliver", clients["tiles"]))}[view_name]
    return {"waiting": waiting, "base": "/", "clients": clients, "choice_view": view_name,
            "tabs": view_tabs(view_name, "/"), "headline": headline, "summary": summary,
            "left_out": await state.left_out(tracked), "task_bars": view.task_bars(report),
            "sentiment_ring": view.sentiment_ring(report), "category_bars": view.mix_bars(report, "category"),
            "mailbox_table": view.group_table("usage-mailboxes", "Mailbox", report, lambda row: row.mailbox_name),
            "model_table": view.group_table("usage-models", "Model", report, lambda row: row.model), **usage}


@get("/", guards=[require("view_dashboard", "dashboard")])
async def dashboard(request: Request, days: str = "30",
                    view_name: str = Parameter(query="view", default="")) -> Template:
    state = request.app.state
    if request.session.get("staff"):
        return app_page(request, "dashboard.html", "/", title="Dashboard", services=None, activity=None,
                        **await staff_parts(request, days, view_name))
    checks = await run_checks(state.health_checks)
    rows = [{"name": CHECK_NAMES.get(name, name.title()), "status":
             Badge("Available", "success") if result == "ok" else Badge("Unavailable", "danger")}
            for name, result in checks.items()]
    services = Table("services", [Column("name", "Service"), Column("status", "Status")], rows)
    parts = await overview(request, days)
    report = parts["report"]
    staff = await state.staff_service.list(Actor(request.session["user"], is_admin=True))
    return app_page(request, "dashboard.html", "/", title="Dashboard", services=services,
                    activity=activity_table(await state.audit.recent(8), state.product.audit_actions), base="/",
                    staff_table=view.staff_table(report, staff, parts["choice"]),
                    model_table=view.group_table("usage-models", "Model", report, lambda row: row.model),
                    sentiment_ring=view.sentiment_ring(report),
                    category_bars=view.mix_bars(report, "category"), **parts)
