"""The Staff page for a mailbox's rules."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, app_page, page, redirect
from ui_kit import Action, Actions, Badge, Column, Field, Table

from app.auth import current_actor
from app.filters.models import FilterRule
from app.filters.service import FilterService

PATH = "/mailboxes/{mailbox_id:str}/filters"
FIELD_OPTIONS = (("subject", "Subject"), ("from", "From"))
MATCH_OPTIONS = (("contains", "contains"), ("equals", "equals"), ("domain", "is from the domain (From only)"))


def service(request: Request) -> FilterService:
    return request.app.state.filter_service


def address(mailbox_id: str) -> str:
    return f"/mailboxes/{mailbox_id}/filters"


def form_fields(data: dict[str, str] | None = None, errors: dict[str, str] | None = None) -> list[Field]:
    data, errors = data or {}, errors or {}
    return [
        Field("field", "Look at", "select", value=data.get("field", "subject"), options=FIELD_OPTIONS,
              error=errors.get("field", "")),
        Field("match", "When it", "select", value=data.get("match", "contains"), options=MATCH_OPTIONS,
              error=errors.get("match", "")),
        Field("value", "Value", value=data.get("value", ""), required=True, error=errors.get("value", ""),
              help="Ignores upper and lower case. A domain looks like example.com."),
    ]


def table(mailbox_id: str, rules: list[FilterRule]) -> Table:
    rows = []
    for rule in rules:
        base = f"{address(mailbox_id)}/{rule.uuid}"
        rows.append({"field": rule.field.title(), "match": rule.match, "value": rule.value,
                     "status": Badge("On", "success") if rule.is_enabled else Badge("Off", "neutral"),
                     "actions": Actions([
                         Action("Turn off" if rule.is_enabled else "Turn on", "la-toggle-on" if rule.is_enabled
                                else "la-toggle-off", post=f"{base}/toggle", target="body"),
                         Action("Delete", "la-trash", post=f"{base}/delete", target="body",
                                confirm="Delete this rule?")])})
    return Table("rules", [Column("field", "Look at"), Column("match", "When it"), Column("value", "Value"),
                           Column("status", "Status"), Column("actions", "")], rows,
                 "No rules yet. A mailbox with no rules reads only mail of your active clients.")


async def owned(request: Request, mailbox_id: str):
    try:
        return await service(request).mailbox(await current_actor(request), mailbox_id)
    except LookupError:
        raise NotFoundException() from None


class FilterController(Controller):
    path = PATH
    guards = [require("use_mailboxes", "filters")]

    @get()
    async def index(self, request: Request, mailbox_id: str) -> Template:
        box = await owned(request, mailbox_id)
        rules = await service(request).rules(await current_actor(request), mailbox_id)
        return app_page(request, "filters.html", "/mailboxes", title=f"Rules for {box.name}", mailbox=box,
                        fields=form_fields(), rule_table=table(mailbox_id, rules), action=address(mailbox_id))

    @post(status_code=200)
    async def add(self, request: Request, mailbox_id: str, data: FormData) -> Response | Template:
        await owned(request, mailbox_id)
        try:
            await service(request).add(await current_actor(request), mailbox_id, data.get("field", ""),
                                       data.get("match", ""), data.get("value", ""))
        except Rejected as refusal:
            return page(request, "filter_form.html", fields=form_fields(data, refusal.errors),
                        action=address(mailbox_id))
        return redirect(address(mailbox_id))

    @post("/{rule_id:str}/toggle", status_code=200)
    async def toggle(self, request: Request, mailbox_id: str, rule_id: str) -> Response:
        await self._change(request, mailbox_id, rule_id, service(request).toggle)
        return redirect(address(mailbox_id))

    @post("/{rule_id:str}/delete", status_code=200)
    async def delete(self, request: Request, mailbox_id: str, rule_id: str) -> Response:
        await self._change(request, mailbox_id, rule_id, service(request).remove)
        return redirect(address(mailbox_id))

    @staticmethod
    async def _change(request: Request, mailbox_id: str, rule_id: str, action) -> None:
        try:
            await action(await current_actor(request), mailbox_id, rule_id)
        except LookupError:
            raise NotFoundException() from None
