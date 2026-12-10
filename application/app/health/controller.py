"""The page about one client. Staff see it from their own mailboxes; Management from every mailbox that is not
private, and each of their views is written to the audit log."""

from datetime import UTC, datetime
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
from app.health.page import address, client_list, context, ranked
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


async def reply_target(request: Request, client: str) -> dict:
    """The client's own reply target, if any, beside the general one."""
    settings = request.app.state.settings_service
    return {"own_hours": (await settings.client_hours()).get(client), "general_hours": (await settings.live()).reply_hours}


async def growth(request: Request, mailboxes: list, client: str, merged: bool) -> dict:
    """Growth potential, counted from the client's opportunities and shown beside the score."""
    rating, open_ones = await request.app.state.growth(tracked(mailboxes), client, merged)
    return {"growth": rating, "opportunities": open_ones}


async def missing(request: Request, mailboxes: list, client: str, tab: str, merged: bool) -> dict:
    """The "What are we missing?" tab, read only when it is the one shown."""
    if tab != "missing":
        return {"tab": ""}
    return {"tab": tab, **await request.app.state.missing(tracked(mailboxes), client, merged)}


async def tabbed(request: Request, mailboxes: list, client: str, tab: str, merged: bool) -> dict:
    """The tab other than the overview, read only when it is the one shown."""
    if tab == "people":
        names = await request.app.state.staff_service.people()
        return {"tab": tab, **await request.app.state.people(tracked(mailboxes), client, names, merged)}
    return await missing(request, mailboxes, client, tab, merged)


class ClientPageController(Controller):
    path = STAFF_PATH
    guards = [require("use_loops", "clients")]

    @get("/{client:path}")
    async def client(self, request: Request, client: str, tab: str = "") -> Template:
        mailboxes = await own_mailboxes(request)
        found = await standing(request, mailboxes, client)
        return app_page(request, "client.html", STAFF_PATH, title=found.facts.client, email_base="/results",
                        prepare="/prepare",
                        left_out=0, logged=False, set_target="", here=address(STAFF_PATH, found.facts.client),
                        **await tabbed(request, mailboxes, found.facts.client, tab, merged=False),
                        **await reply_target(request, found.facts.client), **context(found, datetime.now(UTC)),
                        **await growth(request, mailboxes, found.facts.client, merged=False))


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
    async def client(self, request: Request, client: str, tab: str = "") -> Template:
        mailboxes = await visible_mailboxes(request)
        found = await standing(request, mailboxes, client)
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "insight.client_viewed", found.facts.client, "success", {})
        left_out = await request.app.state.mailbox_service.left_out(actor)
        return app_page(request, "client.html", PATH, title=found.facts.client, email_base="/insights/email",
                        prepare="/insights/prepare",
                        left_out=left_out, logged=True, set_target=address(PATH, found.facts.client),
                        here=address(PATH, found.facts.client),
                        **await tabbed(request, mailboxes, found.facts.client, tab, merged=True),
                        **await reply_target(request, found.facts.client), **context(found, datetime.now(UTC)),
                        **await growth(request, mailboxes, found.facts.client, merged=True))

    @post("/{client:path}", status_code=200)
    async def set_target(self, request: Request, client: str,
                         data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]) -> Response:
        found = await standing(request, await visible_mailboxes(request), client)
        actor = await current_actor(request)
        try:
            await request.app.state.settings_service.set_client_hours(actor.name, found.facts.client,
                                                                      data.get("reply_hours", ""))
        except Rejected as error:
            return refused(request, error.errors["reply_hours"])
        return redirect(address(PATH, found.facts.client))
