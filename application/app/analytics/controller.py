"""The Admin's page for one Staff member's usage and spend."""

from litestar import Controller, Request, get
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.permissions import Actor
from service_kit.web import app_page

from app.analytics import view


async def overview(request: Request, choice: str, owner: str | None = None) -> dict:
    """The parts both the dashboard and the Staff page show."""
    choice, days = view.days_of(choice)
    report = await request.app.state.analytics_service.report(days, owner)
    return {"report": report, "choice": choice, "ranges": view.RANGES, "tiles": view.tiles(report.totals),
            "notes": view.notes(report.totals), "charts": view.charts(report)}


class UsageController(Controller):
    path = "/staff/{staff_id:str}/usage"
    guards = [require("manage_staff", "staff")]

    @get()
    async def index(self, request: Request, staff_id: str, days: str = "30") -> Template:
        everyone = await request.app.state.staff_service.list(Actor(request.session["user"], is_admin=True))
        person = next((one for one in everyone if one.uuid == staff_id), None)
        if person is None:
            raise NotFoundException()
        parts = await overview(request, days, person.username)
        report = parts["report"]
        return app_page(
            request, "staff_usage.html", "/staff", title=f"Usage: {person.display_name}", person=person,
            base=f"/staff/{staff_id}/usage", task_bars=view.task_bars(report),
            sentiment_bars=view.mix_bars(report, "sentiment"), category_bars=view.mix_bars(report, "category"),
            mailbox_table=view.group_table("usage-mailboxes", "Mailbox", report, lambda row: row.mailbox_name),
            model_table=view.group_table("usage-models", "Model", report, lambda row: row.model), **parts)
