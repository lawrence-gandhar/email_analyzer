"""The Staff page about clients: silence and reply times, from the person's own mailboxes only."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from litestar import Controller, Request, get
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, when
from ui_kit import Badge, Badges, Column, Stacked, Table

from app.auth import current_actor
from app.ledger.service import HISTORY
from app.ledger.silence import Client, clients

PATH = "/clients"


async def my_clients(request: Request) -> list[Client]:
    mailboxes = await request.app.state.mailbox_service.list_for_staff(await current_actor(request))
    now = datetime.now(UTC)
    tracked = [m.uuid for m in mailboxes if m.track_loops]
    return clients(await request.app.state.ledger_repository.history(tracked, now - HISTORY), now)


def took(duration: timedelta | None) -> str:
    if duration is None:
        return "—"
    minutes = int(duration.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} days"


def times(recent: timedelta | None, before: timedelta | None) -> Stacked:
    return Stacked(took(recent), f"before: {took(before)}")


def flags(client: Client) -> Badges | str:
    found = ([Badge("Gone quiet", "danger")] if client.gone_quiet else []) \
        + ([Badge("Replies slowing", "warning")] if client.slowing else [])
    if found:
        return Badges(found)
    return "—" if client.judged else "Not enough mail to judge"


def client_table(found: list[Client]) -> Table:
    rows = []
    for client in found:
        gap = "" if client.usual_gap is None else f"usually every {client.usual_gap:g} days"
        quiet = "Never" if client.days_quiet is None else f"{client.days_quiet} days ago"
        rows.append({"client": Stacked(client.name, f"{client.messages} messages"), "flags": flags(client),
                     "heard": Stacked(quiet, gap or when(client.last_heard)),
                     "ours": times(client.our_reply, client.our_reply_before),
                     "theirs": times(client.their_reply, client.their_reply_before)})
    return Table("clients", [Column("client", "Client"), Column("flags", "Signals"), Column("heard", "Last heard from"),
                             Column("ours", "Our reply time"), Column("theirs", "Their reply time")], rows,
                 "No mail recorded yet. It appears after a mailbox that tracks clients has run.")


class ClientController(Controller):
    path = PATH
    guards = [require("use_loops", "clients")]

    @get()
    async def index(self, request: Request,
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        shown, pages = paged(await my_clients(request), page_number, PATH)
        return app_page(request, "clients.html", PATH, title="Clients", pages=pages, client_table=client_table(shown))
