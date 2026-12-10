"""The Staff page with what is waiting, most pressing first. Only the person's own mailboxes are read."""

from typing import Annotated

from litestar import Controller, Request, get
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page
from ui_kit import Action, Actions, Badge, Column, Stacked, Table

from app.auth import current_actor
from app.loops.models import LOOP_KINDS
from app.loops.service import Entry, LoopService
from app.promptspec import ESCALATIONS

PATH = "/loops"
KINDS = {"escalation": ("Escalation", "danger"), "question": ("Question", "warning"),
         "promise": ("Promise", "neutral"), "opportunity": ("Opportunity", "success")}


def service(request: Request) -> LoopService:
    return request.app.state.loop_service


def kind_badge(entry: Entry) -> Badge:
    return Badge(*KINDS[entry.loop.loop_kind])


def waiting(entry: Entry) -> Stacked:
    age = f"{entry.age_days} day{'s' if entry.age_days != 1 else ''}"
    under = []
    if entry.loop.due:
        under.append(f"Overdue since {entry.loop.due}" if entry.overdue else f"Due {entry.loop.due}")
    if entry.asks > 1:
        under.append(f"{entry.asks} asks in this conversation")
    return Stacked(age, " · ".join(under))


def loop_actions(entry: Entry) -> list[Action]:
    return [Action("Open the email", "la-envelope-open", href=f"/results/{entry.loop.result_id}")]


def loop_table(entries: list[Entry], names: dict[str, str]) -> Table:
    rows = []
    for entry in entries:
        loop = entry.loop
        title = ESCALATIONS.get(loop.subtype) or loop.note or KINDS[loop.loop_kind][0]
        rows.append({"kind": kind_badge(entry), "client": Stacked(loop.client, names.get(loop.mailbox_id, "")),
                     "what": Stacked(title, f"“{loop.quote}”"), "waiting": waiting(entry),
                     "actions": Actions(loop_actions(entry))})
    return Table("loops", [Column("kind", "Kind"), Column("client", "Client"), Column("what", "What is waiting"),
                           Column("waiting", "Waiting"), Column("actions", "")], rows,
                 "Nothing is waiting. This covers email only: calls and chats are not seen.")


class LoopController(Controller):
    path = PATH
    guards = [require("use_loops", "loops")]

    @get()
    async def index(self, request: Request, kind: str = "",
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        kind = kind if kind in LOOP_KINDS else ""
        mailboxes = await request.app.state.mailbox_service.list_for_staff(await current_actor(request))
        entries = await service(request).queue([m.uuid for m in mailboxes], kind)
        shown, pages = paged(entries, page_number, f"{PATH}?kind={kind}")
        return app_page(request, "loops.html", PATH, title="Open loops", choice=kind, pages=pages,
                        kinds=[("", "All"), *((name, KINDS[name][0]) for name in LOOP_KINDS)],
                        loop_table=loop_table(shown, {m.uuid: m.name for m in mailboxes}))
