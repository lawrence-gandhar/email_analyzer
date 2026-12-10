"""The next best actions. Staff work those of their own mailboxes; Management reads those of every mailbox that is
not private, one for each client and rule, and each view is written to the audit log."""

from datetime import UTC, datetime
from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotFoundException
from litestar.params import Body, Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, redirect

from app.actions.models import DISMISSED, DONE
from app.actions.page import ordered, table, unique
from app.actions.service import ActionService
from app.auth import current_actor
from app.scope import own_mailboxes, visible_mailboxes

PATH = "/actions"
INSIGHT_PATH = "/insights/actions"
VIEWS = (("open", "Open"), ("closed", "Closed"))
EMPTY = {"open": "Nothing to do right now. This covers email only: calls and meetings are not seen.",
         "closed": "Nothing has been closed yet."}


def service(request: Request) -> ActionService:
    return request.app.state.action_service


async def listing(request: Request, path: str, mailboxes: list, view: str, number: int, *, can_act: bool,
                  **extra) -> Template:
    view = view if view in EMPTY else "open"
    rows = ordered(await service(request).listed([m.uuid for m in mailboxes if m.track_loops]), view)
    if not can_act:
        rows = unique(rows)
    shown, pages = paged(rows, number, f"{path}?view={view}")
    staff = await request.app.state.staff_service.active_names() if can_act else None
    return app_page(request, "actions.html", path, title="Next actions", path=path, views=VIEWS, choice=view,
                    pages=pages, action_table=table(
                        shown, path, "/results" if can_act else "/insights/email",
                        {m.uuid: m.name for m in mailboxes}, staff, datetime.now(UTC).date(), EMPTY[view]), **extra)


class ActionController(Controller):
    path = PATH
    guards = [require("use_loops", "actions")]

    @get()
    async def index(self, request: Request, view: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        return await listing(request, PATH, await own_mailboxes(request), view, page_number, can_act=True, left_out=0,
                             logged=False)

    @post("/{action_id:str}/done", status_code=200)
    async def done(self, request: Request, action_id: str) -> Response:
        return await self._finish(request, action_id, DONE)

    @post("/{action_id:str}/dismiss", status_code=200)
    async def dismiss(self, request: Request, action_id: str) -> Response:
        return await self._finish(request, action_id, DISMISSED)

    @post("/{action_id:str}/assign", status_code=200)
    async def assign(self, request: Request, action_id: str,
                     data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]) -> Response:
        owner = data.get("owner", "")
        if owner and owner not in await request.app.state.staff_service.active_names():
            raise NotFoundException()
        try:
            row = await service(request).assign([m.uuid for m in await own_mailboxes(request)], action_id, owner)
        except LookupError:
            raise NotFoundException() from None
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "action.assigned", row.client, "success", {"owner": owner})
        return redirect(PATH)

    @staticmethod
    async def _finish(request: Request, action_id: str, status: str) -> Response:
        actor = await current_actor(request)
        try:
            row = await service(request).finish([m.uuid for m in await own_mailboxes(request)], action_id, status,
                                                actor.name)
        except LookupError:
            raise NotFoundException() from None
        await request.app.state.audit.record(actor.name, "action.changed", row.client, "success",
                                             {"rule": row.rule, "status": status})
        return redirect(PATH)


class ActionInsightController(Controller):
    path = INSIGHT_PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request, view: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        actor = await current_actor(request)
        view = view if view in EMPTY else "open"
        await request.app.state.audit.record(actor.name, "insight.actions_viewed", view, "success", {})
        return await listing(request, INSIGHT_PATH, await visible_mailboxes(request), view, page_number, can_act=False,
                             logged=True, left_out=await request.app.state.mailbox_service.left_out(actor))
