"""The opportunity pages. Staff work the opportunities of their own mailboxes; Management reads those of every
mailbox that is not private, merged by client and service, and each view is written to the audit log."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotFoundException
from litestar.params import Body, Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, redirect, refused

from app.auth import current_actor
from app.opportunities.facts import Report
from app.opportunities.page import ABOUT, STAGES, UNNAMED, VIEWS, Reader, address, kind_of, rows_of, table
from app.opportunities.pipeline import CLOSED_STAGES, OPEN_STAGES, Opportunity, merge
from app.opportunities.service import OpportunityService
from app.promptspec import SALE_TYPES
from app.scope import own_mailboxes, visible_mailboxes

PATH = "/opportunities"
INSIGHT_PATH = "/insights/opportunities"
REASON_LENGTH = 500


def report_reader(request: Request) -> Callable[[list[str]], Awaitable[Report]]:
    return request.app.state.opportunity_report


def service(request: Request) -> OpportunityService:
    return request.app.state.opportunity_service


async def report_of(request: Request, mailboxes: list, merged: bool) -> Report:
    report = await report_reader(request)([m.uuid for m in mailboxes if m.track_loops])
    if merged:
        report.opportunities = merge(report.opportunities)
    return report


def listing(request: Request, path: str, report: Report, reader: Reader, view: str, stage: str, sale_type: str,
            number: int, **extra) -> Template:
    view = view if view in ABOUT else "pipeline"
    stage = stage if stage in OPEN_STAGES else ""
    sale_type = sale_type if sale_type in SALE_TYPES else ""
    rows, pages = paged(rows_of(view, report, stage, sale_type), number,
                        f"{path}?view={view}&stage={stage}&type={sale_type}")
    return app_page(request, "opportunities.html", path, title="Opportunities", path=path, views=VIEWS, choice=view,
                    about=ABOUT[view], pages=pages, stage=stage, sale_type=sale_type,
                    stages=[("", "Every stage"), *((name, STAGES[name][0]) for name in OPEN_STAGES)],
                    types=[("", "Every type"), *SALE_TYPES.items()], opportunity_table=table(view, rows, reader),
                    **extra)


def find(report: Report, client: str, box: str, named: str, row: str) -> Opportunity:
    """The one a page is about: an open one by client and service, a closed one by its row."""
    for item in report.opportunities:
        if (item.client, item.mailbox_id) != (client.lstrip("/"), box):
            continue
        if row and item.uuid == row and item.closed_at:
            return item
        if not row and not item.closed_at and item.service.casefold() == named.casefold():
            return item
    raise NotFoundException()


def detail(request: Request, path: str, item: Opportunity, reader: Reader, **extra) -> Template:
    return app_page(request, "opportunity.html", path, title=item.client, item=item, path=path, here=address(reader, item),
                    service_name=item.service or UNNAMED, type_name=kind_of(item), stage_name=STAGES[item.stage][0],
                    closed=item.stage in CLOSED_STAGES, email_base=reader.email_base, **extra)


class OpportunityController(Controller):
    path = PATH
    guards = [require("use_loops", "opportunities")]

    @get()
    async def index(self, request: Request, view: str = "", stage: str = "",
                    sale_type: Annotated[str, Parameter(query="type")] = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        mailboxes = await own_mailboxes(request)
        report = await report_of(request, mailboxes, merged=False)
        reader = Reader(PATH, "/results", {m.uuid: m.name for m in mailboxes})
        return listing(request, PATH, report, reader, view, stage, sale_type, page_number, left_out=0, logged=False)

    @get("/{client:path}")
    async def one(self, request: Request, client: str, box: str = "",
                  named: Annotated[str, Parameter(query="service")] = "", row: str = "") -> Template:
        mailboxes = await own_mailboxes(request)
        report = await report_of(request, mailboxes, merged=False)
        reader = Reader(PATH, "/results", {m.uuid: m.name for m in mailboxes})
        staff = await request.app.state.staff_service.active_names()
        item = find(report, client, box, named, row)
        return detail(request, PATH, item, reader, can_act=True, staff=staff, types=SALE_TYPES, logged=False)

    @post("/{client:path}", status_code=200)
    async def change(self, request: Request, client: str,
                     data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)],
                     box: str = "", named: Annotated[str, Parameter(query="service")] = "", row: str = "") -> Response:
        mailboxes = await own_mailboxes(request)
        report = await report_of(request, mailboxes, merged=False)
        item = find(report, client, box, named, row)  # only one of this person's mailboxes can be found
        actor, action = await current_actor(request), data.get("action", "")
        key = item.mailbox_id, item.client, item.service
        if action == "reopen" and item.closed_at:
            try:
                await service(request).reopen([m.uuid for m in mailboxes], item.uuid)
            except Rejected as error:
                return refused(request, error.errors["row"])
            event, said = "opportunity.changed", {"reopened": True}
        elif action in CLOSED_STAGES and not item.closed_at:
            reason = data.get("reason", "").strip()[:REASON_LENGTH]
            await service(request).close(*key, action, reason, actor.name)
            event, said = "opportunity.closed", {"result": action}
        elif action == "save" and not item.closed_at:
            owner, sale_type = data.get("owner", ""), data.get("sale_type", "")
            expected = data.get("expected", "").strip()
            if owner and owner != item.owner and owner not in await request.app.state.staff_service.active_names():
                return refused(request, "Choose an active Staff user.")
            if sale_type and sale_type not in SALE_TYPES:
                return refused(request, "Choose one of the types.")
            if expected:
                try:
                    expected = date.fromisoformat(expected).isoformat()
                except ValueError:
                    return refused(request, "Enter the date as YYYY-MM-DD.")
            await service(request).decide(*key, owner=owner, sale_type=sale_type, expected=expected)
            event, said = "opportunity.changed", {"owner": owner, "type": sale_type, "expected": expected}
        else:
            raise NotFoundException()
        await request.app.state.audit.record(actor.name, event, item.client, "success", said)
        return redirect(f"{PATH}?view={'closed' if action in CLOSED_STAGES else 'pipeline'}")


class OpportunityInsightController(Controller):
    path = INSIGHT_PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request, view: str = "", stage: str = "",
                    sale_type: Annotated[str, Parameter(query="type")] = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        actor = await current_actor(request)
        view = view if view in ABOUT else "pipeline"
        await request.app.state.audit.record(actor.name, "insight.opportunities_viewed", view, "success", {})
        report = await report_of(request, await visible_mailboxes(request), merged=True)
        return listing(request, INSIGHT_PATH, report, Reader(INSIGHT_PATH, "/insights/email", {}), view, stage,
                       sale_type, page_number, logged=True,
                       left_out=await request.app.state.mailbox_service.left_out(actor))

    @get("/{client:path}")
    async def one(self, request: Request, client: str,
                  named: Annotated[str, Parameter(query="service")] = "", row: str = "") -> Template:
        actor = await current_actor(request)
        report = await report_of(request, await visible_mailboxes(request), merged=True)
        item = find(report, client, "", named, row)
        await request.app.state.audit.record(actor.name, "insight.opportunities_viewed", item.client, "success", {})
        return detail(request, INSIGHT_PATH, item, Reader(INSIGHT_PATH, "/insights/email", {}), can_act=False,
                      staff={}, types=SALE_TYPES, logged=True)
