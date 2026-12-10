"""The Staff pages for what is waiting, most pressing first, and what has been closed. Only the person's own
mailboxes are read."""

from datetime import UTC, datetime
from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotFoundException
from litestar.params import Body, Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, redirect, when
from ui_kit import Action, Actions, Badge, Choice, Column, Stacked, Table

from app.auth import current_actor
from app.loops.fulfilment import fulfilment
from app.loops.models import LOOP_KINDS, OpenLoop
from app.loops.service import Entry, LoopService, ownership_gap
from app.promptspec import ESCALATIONS
from app.scope import own_mailboxes

PATH = "/loops"
BACK = {"closed": f"{PATH}?view=closed", "delivery": "/delivery?view=promises"}  # where a Done goes back to
KINDS = {"escalation": ("Escalation", "danger"), "question": ("Question", "warning"),
         "promise": ("Promise", "neutral"), "opportunity": ("Opportunity", "success")}


def service(request: Request) -> LoopService:
    return request.app.state.loop_service


def kind_badge(loop: OpenLoop) -> Badge:
    return Badge(*KINDS[loop.loop_kind])


def waiting(entry: Entry) -> Stacked:
    age = f"{entry.age_days} day{'s' if entry.age_days != 1 else ''}"
    under = []
    if entry.loop.due:
        under.append(f"Overdue since {entry.loop.due}" if entry.overdue else f"Due {entry.loop.due}")
    if entry.asks > 1:
        under.append(f"{entry.asks} asks in this conversation")
    return Stacked(age, " · ".join(under))


def open_email(loop: OpenLoop) -> Action:
    return Action("Open the email", "la-envelope-open", href=f"/results/{loop.result_id}")


def loop_actions(loop: OpenLoop) -> list[Action]:
    return [open_email(loop),
            Action("Done", "la-check", post=f"{PATH}/{loop.uuid}/done", target="body"),
            Action("Not real", "la-times", post=f"{PATH}/{loop.uuid}/not-real", target="body",
                   confirm="Mark this as not real? It leaves the list and is kept as an example of a wrong finding.")]


def what(loop: OpenLoop) -> Stacked:
    return Stacked(ESCALATIONS.get(loop.subtype) or loop.note or KINDS[loop.loop_kind][0], f"“{loop.quote}”")


def how_closed(loop: OpenLoop) -> Stacked:
    reason = {"replied": "You replied", "quote_sent": "You sent a quote", "expired": "Untouched for 90 days",
              "manual": f"Marked done by {loop.verdict_by}", "not_real": f"Marked not real by {loop.verdict_by}"}
    said = reason.get(loop.closed_reason, loop.status.title())
    state = fulfilment(loop, datetime.now(UTC).date()) if loop.loop_kind == "promise" else None
    return Stacked(f"{state.title()} · {said}" if state else said, when(loop.closed_at))


def owner_choice(loop: OpenLoop, staff: dict[str, str]) -> Choice:
    options = [("", "Nobody"), *sorted(staff.items(), key=lambda item: item[1])]
    if loop.owner and loop.owner not in staff:
        options.append((loop.owner, loop.owner))  # since disabled: still who was named
    return Choice("owner", f"{PATH}/{loop.uuid}/assign", options, loop.owner, f"Owner of this item from {loop.client}",
                  "Ownership gap" if ownership_gap(loop, datetime.now(UTC)) else "")


def closed_actions(loop: OpenLoop) -> list[Action]:
    actions = [open_email(loop), Action("Undo", "la-undo", post=f"{PATH}/{loop.uuid}/reopen", target="body")]
    if loop.loop_kind == "promise" and fulfilment(loop, datetime.now(UTC).date()) == "unconfirmed":
        actions.insert(1, Action("Mark fulfilled", "la-check-double", post=f"{PATH}/{loop.uuid}/done?view=closed",
                                 target="body"))
    return actions


def loop_table(entries: list[Entry], names: dict[str, str], staff: dict[str, str]) -> Table:
    rows = []
    for entry in entries:
        loop = entry.loop
        rows.append({"kind": kind_badge(loop), "client": Stacked(loop.client, names.get(loop.mailbox_id, "")),
                     "what": what(loop), "waiting": waiting(entry), "owner": owner_choice(loop, staff),
                     "actions": Actions(loop_actions(loop))})
    return Table("loops", [Column("kind", "Kind"), Column("client", "Client"), Column("what", "What is waiting"),
                           Column("waiting", "Waiting"), Column("owner", "Owner"), Column("actions", "")], rows,
                 "Nothing is waiting. This covers email only: calls and chats are not seen.")


def closed_table(loops: list[OpenLoop], names: dict[str, str]) -> Table:
    rows = [{"kind": kind_badge(loop), "client": Stacked(loop.client, names.get(loop.mailbox_id, "")),
             "what": what(loop), "closed": how_closed(loop),
             "actions": Actions(closed_actions(loop))}
            for loop in loops]
    return Table("loops", [Column("kind", "Kind"), Column("client", "Client"), Column("what", "What it was"),
                           Column("closed", "Closed"), Column("actions", "")], rows, "Nothing has been closed yet.")


async def my_mailboxes(request: Request) -> dict[str, str]:
    mailboxes = await own_mailboxes(request)
    return {m.uuid: m.name for m in mailboxes}


class LoopController(Controller):
    path = PATH
    guards = [require("use_loops", "loops")]

    @get()
    async def index(self, request: Request, kind: str = "", view: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        kind = kind if kind in LOOP_KINDS else ""
        closed = view == "closed"
        names = await my_mailboxes(request)
        found = await (service(request).closed if closed else service(request).queue)(list(names), kind)
        shown, pages = paged(found, page_number, f"{PATH}?kind={kind}" + ("&view=closed" if closed else ""))
        table = (closed_table(shown, names) if closed
                 else loop_table(shown, names, await request.app.state.staff_service.active_names()))
        return app_page(request, "loops.html", PATH, title="Open loops", choice=kind, closed=closed, pages=pages,
                        kinds=[("", "All"), *((name, KINDS[name][0]) for name in LOOP_KINDS)], loop_table=table)

    @post("/{loop_id:str}/done", status_code=200)
    async def done(self, request: Request, loop_id: str, view: str = "") -> Response:
        actor = await current_actor(request)
        changed = await self._change(request, service(request).done, loop_id, actor.name)
        return redirect(BACK[view]) if view in BACK else changed

    @post("/{loop_id:str}/assign", status_code=200)
    async def assign(self, request: Request, loop_id: str, data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)],
                     view: str = "") -> Response:
        owner = data.get("owner", "")
        if owner and owner not in await request.app.state.staff_service.active_names():
            raise NotFoundException()
        try:
            loop = await service(request).assign(list(await my_mailboxes(request)), loop_id, owner)
        except LookupError:
            raise NotFoundException() from None
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "loop.assigned", loop.client, "success", {"owner": owner})
        return redirect("/delivery?view=unowned" if view == "delivery" else PATH)

    @post("/{loop_id:str}/not-real", status_code=200)
    async def not_real(self, request: Request, loop_id: str) -> Response:
        actor = await current_actor(request)
        return await self._change(request, service(request).not_real, loop_id, actor.name)

    @post("/{loop_id:str}/reopen", status_code=200)
    async def reopen(self, request: Request, loop_id: str) -> Response:
        return await self._change(request, service(request).reopen, loop_id)

    @staticmethod
    async def _change(request: Request, action, loop_id: str, *who: str) -> Response:
        try:
            await action(list(await my_mailboxes(request)), loop_id, *who)
        except LookupError:
            raise NotFoundException() from None
        return redirect(f"{PATH}?view=closed" if action.__name__ == "reopen" else PATH)
