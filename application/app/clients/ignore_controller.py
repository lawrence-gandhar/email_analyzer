"""The Ignore list page. Adding what would delete stored mail is shown first and confirmed."""

import hashlib
import json

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, app_page, page, redirect, refused
from ui_kit import Action, Actions, Column, Field, Table

from app.auth import current_actor
from app.clients.ignore import IgnoreService, Rules
from app.clients.models import IgnoreRule

PATH = "/ignored"
KINDS = {"address": "Address", "domain": "Domain and its subdomains", "pattern": "Pattern"}


def service(request: Request) -> IgnoreService:
    return request.app.state.ignore_service


def fields(data: dict[str, str] | None = None, errors: dict[str, str] | None = None) -> list[Field]:
    data, errors = data or {}, errors or {}
    return [
        Field("entries", "Addresses and domains", "textarea", value=data.get("entries", ""),
              error=errors.get("entries", ""), help="One a line: mailer@shopify.com, or microsoft.com for a whole "
                                                    "domain."),
        Field("patterns", "Patterns", "textarea", value=data.get("patterns", ""), error=errors.get("pattern", ""),
              help="Regular expressions, one a line, searched in the From address. For example no-?reply"),
    ]


def table(rows: list[IgnoreRule]) -> Table:
    out = [{"value": row.value, "kind": KINDS[row.kind],
            "actions": Actions([Action("Delete", "la-trash", post=f"{PATH}/{row.uuid}/delete", target="body",
                                       confirm=f"Stop ignoring {row.value}? Deleted mail is not restored.")])}
           for row in reversed(rows)]
    return Table("ignore-list", [Column("value", "Ignored"), Column("kind", "Matches"), Column("actions", "")], out,
                 "Nothing is ignored yet.")


def token(rules: Rules) -> str:
    """Names what was previewed, so that a confirmation never deletes for rules changed since."""
    return hashlib.sha256(json.dumps(sorted(rules)).encode()).hexdigest()


class IgnoreController(Controller):
    path = PATH
    guards = [require("use_loops", "clients")]

    @get()
    async def index(self, request: Request, entry: str = "") -> Template:
        actor = await current_actor(request)
        return app_page(request, "ignored.html", PATH, title="Ignore list", fields=fields({"entries": entry}),
                        action=PATH, found=None, confirmed="", rules=table(await service(request).all(actor.name)))

    @post(status_code=200)
    async def add(self, request: Request, data: FormData) -> Response | Template:
        actor = await current_actor(request)
        ignoring = request.app.state.ignoring
        try:
            rules = service(request).parse(data.get("entries", ""), data.get("patterns", ""))
            if data.get("confirmed", "") != token(rules):
                found = await ignoring.find(actor.name, rules)
                if found.emails:
                    return page(request, "ignore_form.html", fields=fields(data), action=PATH, found=found,
                                confirmed=token(rules))
            await ignoring.add(actor.name, rules)
        except Rejected as refusal:
            if refusal.errors:
                return page(request, "ignore_form.html", fields=fields(data, refusal.errors), action=PATH, found=None,
                            confirmed="")
            return refused(request, refusal.code)
        return redirect(PATH)

    @post("/{rule_id:str}/delete", status_code=200)
    async def remove(self, request: Request, rule_id: str) -> Response:
        try:
            await service(request).remove((await current_actor(request)).name, rule_id)
        except LookupError:
            raise NotFoundException() from None
        return redirect(PATH)
