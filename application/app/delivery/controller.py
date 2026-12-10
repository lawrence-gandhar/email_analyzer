"""The delivery pages. Staff see their own mailboxes and can act; Management reads every mailbox that is not
private, and each of their views is written to the audit log."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from litestar import Controller, Request, get
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page

from app.auth import current_actor
from app.delivery.page import ABOUT, VIEWS, Reader, table
from app.scope import own_mailboxes, visible_mailboxes

PATH = "/delivery"
INSIGHT_PATH = "/insights/delivery"


def report_reader(request: Request) -> Callable[[list[str]], Awaitable]:
    return request.app.state.delivery_report


async def show(request: Request, path: str, view: str, number: int, mailboxes: list, reader: Callable,
               **extra) -> Template:
    view = view if view in ABOUT else VIEWS[0][0]
    report = await report_reader(request)([m.uuid for m in mailboxes if m.track_loops])
    rows, pages = paged(getattr(report, view), number, f"{path}?view={view}")
    return app_page(request, "delivery.html", path, title="Delivery", path=path, views=VIEWS, choice=view,
                    about=ABOUT[view], pages=pages, unjudged=report.unjudged,
                    delivery_table=table(view, report, rows, reader({m.uuid: m.name for m in mailboxes})), **extra)


class DeliveryController(Controller):
    path = PATH
    guards = [require("use_loops", "delivery")]

    @get()
    async def index(self, request: Request, view: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        staff = await request.app.state.staff_service.active_names()
        return await show(request, PATH, view, page_number, await own_mailboxes(request),
                          lambda names: Reader(names, "/results", staff), left_out=0, logged=False)


class DeliveryInsightController(Controller):
    path = INSIGHT_PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request, view: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        actor = await current_actor(request)
        view = view if view in ABOUT else VIEWS[0][0]
        await request.app.state.audit.record(actor.name, "insight.delivery_viewed", view, "success", {})
        return await show(request, INSIGHT_PATH, view, page_number, await visible_mailboxes(request),
                          lambda names: Reader(names, "/insights/email"),
                          left_out=await request.app.state.mailbox_service.left_out(actor), logged=True)
