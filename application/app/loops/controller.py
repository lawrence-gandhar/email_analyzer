"""The Staff pages for what is waiting, most pressing first, and what has been closed. Only the person's own
mailboxes are read."""

from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, redirect, when
from ui_kit import Action, Actions, Badge, Column, Stacked, Table

from app.auth import current_actor
from app.loops.models import LOOP_KINDS, OpenLoop
from app.loops.service import Entry, LoopService
from app.promptspec import ESCALATIONS

PATH = "/loops"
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
    return Stacked(reason.get(loop.closed_reason, loop.status.title()), when(loop.closed_at))


def loop_table(entries: list[Entry], names: dict[str, str]) -> Table:
    rows = []
    for entry in entries:
        loop = entry.loop
        rows.append({"kind": kind_badge(loop), "client": Stacked(loop.client, names.get(loop.mailbox_id, "")),
                     "what": what(loop), "waiting": waiting(entry), "actions": Actions(loop_actions(loop))})
    return Table("loops", [Column("kind", "Kind"), Column("client", "Client"), Column("what", "What is waiting"),
                           Column("waiting", "Waiting"), Column("actions", "")], rows,
                 "Nothing is waiting. This covers email only: calls and chats are not seen.")


def closed_table(loops: list[OpenLoop], names: dict[str, str]) -> Table:
    rows = [{"kind": kind_badge(loop), "client": Stacked(loop.client, names.get(loop.mailbox_id, "")),
             "what": what(loop), "closed": how_closed(loop),
             "actions": Actions([open_email(loop), Action("Undo", "la-undo", post=f"{PATH}/{loop.uuid}/reopen",
                                                           target="body")])}
            for loop in loops]
    return Table("loops", [Column("kind", "Kind"), Column("client", "Client"), Column("what", "What it was"),
                           Column("closed", "Closed"), Column("actions", "")], rows, "Nothing has been closed yet.")


async def my_mailboxes(request: Request) -> dict[str, str]:
    mailboxes = await request.app.state.mailbox_service.list_for_staff(await current_actor(request))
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
        return app_page(request, "loops.html", PATH, title="Open loops", choice=kind, closed=closed, pages=pages,
                        kinds=[("", "All"), *((name, KINDS[name][0]) for name in LOOP_KINDS)],
                        loop_table=(closed_table if closed else loop_table)(shown, names))

    @post("/{loop_id:str}/done", status_code=200)
    async def done(self, request: Request, loop_id: str) -> Response:
        actor = await current_actor(request)
        return await self._change(request, service(request).done, loop_id, actor.name)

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
