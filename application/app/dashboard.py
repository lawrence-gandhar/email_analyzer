"""The landing page: usage, spend and service health for the Admin, a short welcome for Staff."""

from litestar import Request, get
from litestar.response import Template
from service_kit.audit.presenter import activity_table
from service_kit.auth.guards import require
from service_kit.health import run_checks
from service_kit.permissions import Actor
from service_kit.web import app_page
from ui_kit import Badge, Column, Table

from app.analytics import view
from app.analytics.controller import overview

CHECK_NAMES = {"database": "Application database", "redis": "Job queue"}


@get("/", guards=[require("view_dashboard", "dashboard")])
async def dashboard(request: Request, days: str = "30") -> Template:
    state = request.app.state
    if request.session.get("staff"):
        return app_page(request, "dashboard.html", "/", title="Dashboard", services=None, activity=None)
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
                    sentiment_bars=view.mix_bars(report, "sentiment"),
                    category_bars=view.mix_bars(report, "category"), **parts)
