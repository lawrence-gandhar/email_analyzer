"""The Prepare page of one client: Staff from their own mailboxes, Management from those not private."""

from dataclasses import dataclass
from urllib.parse import quote

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, app_page, redirect, refused, when

from app.auth import current_actor
from app.narratives.service import NarrativeService, Written
from app.scope import own_mailboxes, visible_mailboxes

OWN, SHARED = "own", "shared"
PATH, INSIGHT_PATH = "/prepare", "/insights/prepare"
# kind -> its card: title, what it is for, and its parts (key, heading, whether it is only a possibility)
CARDS = {"client_briefing": ("Briefing and meeting preparation", "Where things stand and what to raise.",
                             (("where_we_stand", "Where we stand", False), ("to_raise", "To raise", False),
                              ("hypotheses", "Possible, not established", True))),
         "follow_up": ("Follow-up email draft", "A draft to copy into your own mail. It is never sent from here.",
                       (("paragraphs", "What it rests on", False),))}


def service(request: Request) -> NarrativeService:
    return request.app.state.narrative_service


@dataclass(frozen=True)
class Card:
    kind: str
    title: str
    about: str
    written: str  # when, empty if nothing is kept
    outdated: bool
    parts: list  # (heading, possibility, statements)
    facts: list
    draft: str = ""  # the email to copy, for a follow-up


def draft_of(sections: dict) -> str:
    """The greeting and sign-off are added here: they rest on no fact, so the model is not asked for them."""
    paragraphs = [item["text"] for item in sections.get("paragraphs", [])]
    if not paragraphs:
        return ""
    return "\n\n".join([f"Subject: {sections.get('subject', '')}", "Hello,", *paragraphs, "Kind regards,"])


async def facts_of(request: Request, mailboxes: list, client: str, view: str, kind: str) -> list:
    """A client these mailboxes have no mail from does not exist for this person."""
    ids = [m.uuid for m in mailboxes if m.track_loops]
    found = await request.app.state.narrative_facts(ids, client, kind, view == SHARED)
    if found is None:
        raise NotFoundException()
    return found


def card(kind: str, kept: Written | None, current: str) -> Card:
    title, about, parts = CARDS[kind]
    if kept is None:
        return Card(kind, title, about, "", False, [], [])
    return Card(kind, title, about, when(kept.created_at), kept.digest != current,
                [(heading, maybe, kept.sections.get(key, [])) for key, heading, maybe in parts], kept.facts,
                draft_of(kept.sections))


async def shown(request: Request, mailboxes: list, client: str, view: str, base: str, email_base: str) -> Template:
    if not client:  # opened without a client: say where to choose one
        return app_page(request, "prepare.html", base, title="Prepare", client="", cards=[], base=base,
                        email_base=email_base, back=f"{'/insights' if view == SHARED else ''}/clients")
    actor = await current_actor(request)
    ids = [m.uuid for m in mailboxes if m.track_loops]
    cards = []
    for kind in CARDS:
        facts = await facts_of(request, mailboxes, client, view, kind)
        kept = await service(request).kept(actor.name, view, kind, client, ids)
        cards.append(card(kind, kept, await service(request).fingerprint(kind, facts)))
    return app_page(request, "prepare.html", base, title=f"Prepare: {client}", client=client, cards=cards,
                    base=base, email_base=email_base,
                    back=f"{'/insights' if view == SHARED else ''}/clients/{quote(client, safe='@.')}")


async def written(request: Request, mailboxes: list, client: str, view: str, base: str, kind: str) -> Response:
    if kind not in CARDS:
        raise NotFoundException()
    actor = await current_actor(request)
    if client in await request.app.state.client_service.off_names(actor.name):
        return refused(request, "This client is not active, so nothing new is written about them.")
    facts = await facts_of(request, mailboxes, client, view, kind)
    try:
        _, fresh = await service(request).write(actor=actor.name, kind=kind, view=view, client=client, facts=facts)
    except Rejected as refusal:
        return refused(request, refusal.code)
    if not fresh:
        return refused(request, "Nothing has changed since it was written.")
    await request.app.state.audit.record(actor.name, "narrative.written", client, "success", {"kind": kind})
    return redirect(f"{base}?client={quote(client, safe='@.')}")


class PrepareController(Controller):
    path = PATH
    guards = [require("use_loops", "clients")]

    @get()
    async def index(self, request: Request, client: str = "") -> Template:
        return await shown(request, await own_mailboxes(request), client, OWN, PATH, "/results")

    @post("/{kind:str}", status_code=200)
    async def write(self, request: Request, kind: str, data: FormData) -> Response:
        return await written(request, await own_mailboxes(request), data.get("client", ""), OWN, PATH, kind)


class PrepareInsightController(Controller):
    path = INSIGHT_PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request, client: str = "") -> Template:
        found = await shown(request, await visible_mailboxes(request), client, SHARED, INSIGHT_PATH, "/insights/email")
        actor = await current_actor(request)
        if client:
            await request.app.state.audit.record(actor.name, "insight.narrative_viewed", client, "success", {})
        return found

    @post("/{kind:str}", status_code=200)
    async def write(self, request: Request, kind: str, data: FormData) -> Response:
        return await written(request, await visible_mailboxes(request), data.get("client", ""), SHARED, INSIGHT_PATH,
                             kind)
