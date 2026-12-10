"""The Admin's System prompts page and the Staff Prompts page. Another Staff member's mailbox is a 404."""

from dataclasses import dataclass

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.permissions import Actor
from service_kit.web import FormData, app_page, page, redirect, when
from ui_kit import Field

from app.auth import current_actor
from app.promptspec import MAX_INSTRUCTIONS, NARRATIVE_TASKS, TASKS, TITLES, rules
from app.prompts.models import SYSTEM
from app.prompts.service import PromptService, label
from app.scope import own_mailboxes

SYSTEM_PATH = "/system-prompts"
OWN_PATH = "/prompts"


def service(request: Request) -> PromptService:
    return request.app.state.prompt_service


def tasks(mailbox_id: str) -> tuple[str, ...]:
    """The Admin also words the narratives; a mailbox only what is asked about its email."""
    return TASKS + NARRATIVE_TASKS if mailbox_id == SYSTEM else TASKS


def admin(request: Request) -> Actor:
    return Actor(request.session["user"], is_admin=True, display_name="Admin")


@dataclass(frozen=True)
class Version:
    name: str
    saved: str  # when and by whom
    instructions: str
    restore_url: str  # empty for the version in use, and for "back to the system prompt"


@dataclass(frozen=True)
class Card:
    title: str
    source: str  # which prompt is in use
    own: bool  # the mailbox's own prompt is in use
    instructions: str
    rules: str
    edit_url: str
    reset_url: str
    versions: list[Version]


async def cards(request: Request, mailbox_id: str, base: str) -> list[Card]:
    prompts = await service(request).in_force(mailbox_id)
    live = await request.app.state.settings_service.live()
    out = []
    for task in tasks(mailbox_id):
        current, history = prompts[task], await service(request).history(mailbox_id, task)
        own = mailbox_id != SYSTEM and bool(history) and bool(history[0].instructions)
        versions = [Version(label(row), f"{when(row.created_at)} by {row.created_by}",
                            row.instructions or "Went back to the system prompt.",
                            f"{base}/{task}/restore/{row.uuid}" if row.instructions and row.uuid != current.version_id
                            else "") for row in history]
        out.append(Card(TITLES[task], current.label, own, current.instructions,
                        rules(task, live.categories, live.services),
                        f"{base}/{task}/edit", f"{base}/{task}/reset" if own else "", versions))
    return out


def form(request: Request, action: str, text: str, error: str = "") -> Template:
    field = Field("instructions", "Instructions", "textarea", value=text, error=error, rows=16,
                  help=f"Up to {MAX_INSTRUCTIONS:,} characters. The fixed rules shown on the page are always added.")
    return page(request, "prompt_form.html", action=action, field=field)


async def edit_form(request: Request, mailbox_id: str, base: str, task: str) -> Template:
    if task not in tasks(mailbox_id):
        raise NotFoundException()
    current = (await service(request).in_force(mailbox_id))[task]
    return form(request, f"{base}/{task}", current.instructions)


class SystemPromptController(Controller):
    path = SYSTEM_PATH
    guards = [require("manage_prompts", "prompts")]

    @get()
    async def index(self, request: Request) -> Template:
        return app_page(request, "system_prompts.html", SYSTEM_PATH, title="System prompts",
                        cards=await cards(request, SYSTEM, SYSTEM_PATH))

    @get("/{task:str}/edit")
    async def edit(self, request: Request, task: str) -> Template:
        return await edit_form(request, SYSTEM, SYSTEM_PATH, task)

    @post("/{task:str}", status_code=200)
    async def save(self, request: Request, task: str, data: FormData) -> Response | Template:
        text = data.get("instructions", "")
        try:
            await service(request).save_system(admin(request), task, text)
        except LookupError:
            raise NotFoundException() from None
        except Rejected as refusal:
            return form(request, f"{SYSTEM_PATH}/{task}", text, refusal.errors["instructions"])
        return redirect(SYSTEM_PATH)

    @post("/{task:str}/restore/{version_id:str}", status_code=200)
    async def restore(self, request: Request, task: str, version_id: str) -> Response:
        try:
            await service(request).restore_system(admin(request), task, version_id)
        except LookupError:
            raise NotFoundException() from None
        except Rejected:
            pass  # that wording is already in use: the page shows it
        return redirect(SYSTEM_PATH)


class PromptController(Controller):
    path = OWN_PATH
    guards = [require("use_prompts", "prompts")]

    @get()
    async def index(self, request: Request, mailbox: str = "") -> Template:
        actor = await current_actor(request)
        mailboxes = await own_mailboxes(request)
        chosen = next((m for m in mailboxes if m.uuid == mailbox), None)
        if mailbox and chosen is None:
            raise NotFoundException()
        chosen = chosen or (mailboxes[0] if mailboxes else None)
        shown = await cards(request, chosen.uuid, f"{OWN_PATH}/{chosen.uuid}") if chosen else []
        return app_page(request, "prompts.html", OWN_PATH, title="Prompts", mailboxes=mailboxes, chosen=chosen,
                        cards=shown)

    @get("/{mailbox_id:str}/{task:str}/edit")
    async def edit(self, request: Request, mailbox_id: str, task: str) -> Template:
        await _own(request, mailbox_id)
        return await edit_form(request, mailbox_id, f"{OWN_PATH}/{mailbox_id}", task)

    @post("/{mailbox_id:str}/{task:str}", status_code=200)
    async def save(self, request: Request, mailbox_id: str, task: str, data: FormData) -> Response | Template:
        text = data.get("instructions", "")
        try:
            await service(request).save_own(await current_actor(request), mailbox_id, task, text)
        except LookupError:
            raise NotFoundException() from None
        except Rejected as refusal:
            return form(request, f"{OWN_PATH}/{mailbox_id}/{task}", text, refusal.errors["instructions"])
        return redirect(f"{OWN_PATH}?mailbox={mailbox_id}")

    @post("/{mailbox_id:str}/{task:str}/reset", status_code=200)
    async def reset(self, request: Request, mailbox_id: str, task: str) -> Response:
        try:
            await service(request).reset(await current_actor(request), mailbox_id, task)
        except LookupError:
            raise NotFoundException() from None
        return redirect(f"{OWN_PATH}?mailbox={mailbox_id}")

    @post("/{mailbox_id:str}/{task:str}/restore/{version_id:str}", status_code=200)
    async def restore(self, request: Request, mailbox_id: str, task: str, version_id: str) -> Response:
        try:
            await service(request).restore_own(await current_actor(request), mailbox_id, task, version_id)
        except LookupError:
            raise NotFoundException() from None
        except Rejected:
            pass  # that wording is already in use: the page shows it
        return redirect(f"{OWN_PATH}?mailbox={mailbox_id}")


async def _own(request: Request, mailbox_id: str):
    try:
        return await service(request).mailbox(await current_actor(request), mailbox_id)
    except LookupError:
        raise NotFoundException() from None
