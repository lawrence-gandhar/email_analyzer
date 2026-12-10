"""The page about one client. Staff see it from their own mailboxes; Management from every mailbox that is not
private, and each of their views is written to the audit log."""

from datetime import UTC, datetime
from typing import Annotated

from litestar import Controller, Request, get
from litestar.exceptions import NotFoundException
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page

from app.auth import current_actor
from app.health.page import client_list, context, ranked
from app.health.service import HealthService, Standing
from app.scope import own_mailboxes, visible_mailboxes

STAFF_PATH = "/clients"
PATH = "/insights/clients"


def service(request: Request) -> HealthService:
    return request.app.state.health_service


def tracked(mailboxes: list) -> list[str]:
    return [m.uuid for m in mailboxes if m.track_loops]


async def standing(request: Request, mailboxes: list, client: str) -> Standing:
    """A client these mailboxes have no mail from does not exist for this person."""
    client = client.lstrip("/")
    found = (await service(request).clients(tracked(mailboxes), client)).get(client)
    if found is None:
        raise NotFoundException()
    return found


class ClientPageController(Controller):
    path = STAFF_PATH
    guards = [require("use_loops", "clients")]

    @get("/{client:path}")
    async def client(self, request: Request, client: str) -> Template:
        found = await standing(request, await own_mailboxes(request), client)
        return app_page(request, "client.html", STAFF_PATH, title=found.facts.client, email_base="/results",
                        left_out=0, logged=False, **context(found, datetime.now(UTC)))


class ClientInsightController(Controller):
    path = PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request, page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        mailboxes = await visible_mailboxes(request)
        found = ranked(list((await service(request).clients(tracked(mailboxes))).values()))
        shown, pages = paged(found, page_number, PATH)
        left_out = await request.app.state.mailbox_service.left_out(await current_actor(request))
        return app_page(request, "client_insights.html", PATH, title="Client insights", pages=pages,
                        clients=client_list(shown, PATH), left_out=left_out)

    @get("/{client:path}")
    async def client(self, request: Request, client: str) -> Template:
        found = await standing(request, await visible_mailboxes(request), client)
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "insight.client_viewed", found.facts.client, "success", {})
        left_out = await request.app.state.mailbox_service.left_out(actor)
        return app_page(request, "client.html", PATH, title=found.facts.client, email_base="/insights/email",
                        left_out=left_out, logged=True, **context(found, datetime.now(UTC)))
