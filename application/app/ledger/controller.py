"""The Staff page about clients: silence and reply times, from the person's own mailboxes only."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import quote, urlencode

from litestar import Controller, Request, get
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, when
from ui_kit import Action, Actions, Badge, Badges, Column, Stacked, Table

from app.ledger.service import HISTORY
from app.ledger.silence import Client, clients
from app.replies import took
from app.scope import own_mailboxes

PATH = "/clients"
BAND_TONES = {"Healthy": "success", "Needs attention": "warning", "At risk": "danger"}


async def my_clients(request: Request) -> list[Client]:
    mailboxes = await own_mailboxes(request)
    now = datetime.now(UTC)
    tracked = [m.uuid for m in mailboxes if m.track_loops]
    return clients(await request.app.state.ledger_repository.history(tracked, now - HISTORY), now)


def times(recent: timedelta | None, before: timedelta | None) -> Stacked:
    return Stacked(took(recent), f"before: {took(before)}")


def flags(client: Client) -> Badges | str:
    found = ([Badge("Gone quiet", "danger")] if client.gone_quiet else []) \
        + ([Badge("Replies slowing", "warning")] if client.slowing else [])
    if found:
        return Badges(found)
    return "—" if client.judged else "Not enough mail to judge"


def health(client: Client, standing) -> Badge:
    """The client's score, which opens their page."""
    href = f"{PATH}/{quote(client.name, safe='@.')}"
    if standing is None or standing.health.score is None:
        return Badge("Not enough data", "neutral", href=href)
    band = standing.health.band
    return Badge(f"{standing.health.score} · {band}", BAND_TONES[band], href=href)


# A name that is still the sender's own domain or address; a client Staff named is not offered.
A_SENDER = re.compile(r"[^\s/]+\.[a-z]{2,}")


def ignore(name: str):
    if not A_SENDER.fullmatch(name):
        return ""
    return Actions([Action("Ignore", "la-ban", href=f"/ignored?{urlencode({'entry': name})}")])


def client_table(found: list[Client], standings: dict) -> Table:
    rows = []
    for client in found:
        gap = "" if client.usual_gap is None else f"usually every {client.usual_gap:g} days"
        quiet = "Never" if client.days_quiet is None else f"{client.days_quiet} days ago"
        rows.append({"client": Stacked(client.name, f"{client.messages} messages"), "flags": flags(client),
                     "heard": Stacked(quiet, gap or when(client.last_heard)),
                     "ours": times(client.our_reply, client.our_reply_before),
                     "theirs": times(client.their_reply, client.their_reply_before),
                     "health": health(client, standings.get(client.name)), "actions": ignore(client.name)})
    return Table("clients", [Column("client", "Client"), Column("flags", "Signals"), Column("heard", "Last heard from"),
                             Column("ours", "Our reply time"), Column("theirs", "Their reply time"),
                             Column("health", "Health"), Column("actions", "")], rows,
                 "No mail recorded yet. It appears after a mailbox that tracks clients has run.")


class ClientController(Controller):
    path = PATH
    guards = [require("use_loops", "clients")]

    @get()
    async def index(self, request: Request,
                    page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        shown, pages = paged(await my_clients(request), page_number, PATH)
        mailboxes = [m.uuid for m in await own_mailboxes(request) if m.track_loops]
        standings = await request.app.state.health_service.clients(mailboxes)
        return app_page(request, "clients.html", PATH, title="Clients", pages=pages,
                        client_table=client_table(shown, standings), **await request.app.state.client_panel(request))
