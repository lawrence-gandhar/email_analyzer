"""The client list on the Clients page: add, change, turn off, remove, restore and delete for good."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import FormData, page, redirect, refused
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.auth import current_actor
from app.clients.models import (ACTIVE, DEFAULT_AMOUNT, DEFAULT_UNIT, INACTIVE, PURGED, REMOVED, UNITS, Client)
from app.clients.service import ClientService

PATH, SHOWN_ON = "/client-list", "/clients"
STATUS = {ACTIVE: ("Active", "success"), INACTIVE: ("Deactivated", "warning"), REMOVED: ("Removed", "danger"),
          PURGED: ("Deleted, blocked", "neutral")}


def service(request: Request) -> ClientService:
    return request.app.state.client_service


def stamp(moment: datetime, zone: ZoneInfo) -> str:
    """DD/MM/YYYY HH:MM in the Settings time zone."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(zone).strftime("%d/%m/%Y %H:%M")


def period(row: Client) -> str:
    unit = row.retention_unit.removesuffix("s") if row.retention_amount == 1 else row.retention_unit
    return f"{row.retention_amount} {unit}"


def fields(data: dict[str, str] | None = None, errors: dict[str, str] | None = None, prefix: str = "add") -> list[Field]:
    data, errors = data or {}, errors or {}
    return [
        Field("name", "Client name", value=data.get("name", ""), required=True, error=errors.get("name", ""),
              id=f"{prefix}-name"),
        Field("emails", "Email addresses", "textarea", value=data.get("emails", ""), error=errors.get("emails", ""),
              id=f"{prefix}-emails", help="One a line, or separated by commas. Only these exact addresses."),
        Field("amount", "Keep removed data for", "number", value=data.get("amount", str(DEFAULT_AMOUNT)),
              required=True, error=errors.get("amount", ""), id=f"{prefix}-amount",
              help="From 1 minute to 365 days. Then it is deleted for good."),
        Field("unit", "Unit", "select", value=data.get("unit", DEFAULT_UNIT),
              options=tuple((unit, unit.title()) for unit in UNITS), error=errors.get("unit", ""),
              id=f"{prefix}-unit"),
    ]


def _actions(row: Client, zone: ZoneInfo, moment: datetime) -> Actions:
    def act(label: str, icon: str, what: str, confirm: str = "") -> Action:
        return Action(label, icon, post=f"{PATH}/{row.uuid}/{what}", target="body", confirm=confirm)

    if row.status == PURGED:
        return Actions([act("Add again", "la-undo", "add-again",
                            f"Read mail from {row.name} again, from now on?")])
    delete = act("Delete permanently", "la-trash", "delete",
                 f"Permanently delete all analysis, classifications, categories and summaries of {row.name}? "
                 "This cannot be undone.")
    if row.status == REMOVED:
        return Actions([act("Restore", "la-undo", "restore"), delete])
    edit = Action("Edit", "la-pen", get=f"{PATH}/{row.uuid}")
    toggle = act("Deactivate", "la-pause", "deactivate", f"Stop reading mail from {row.name}? The data stays.") \
        if row.status == ACTIVE else act("Reactivate", "la-play", "reactivate")
    remove = act("Remove", "la-user-minus", "remove",
                 f"Remove {row.name}? Its data is hidden now and, unless restored, permanently deleted after "
                 f"{period(row)}, on {stamp(moment + row.retention, zone)} {zone.key}.")
    return Actions([edit, toggle, remove, delete])


def table(found: list[tuple[Client, list[str]]], zone: ZoneInfo, moment: datetime) -> Table:
    rows = []
    for row, emails in found:
        label, tone = STATUS[row.status]
        when = ""
        if row.status == REMOVED:
            when = f"Removed {stamp(row.removed_at, zone)} · Permanent delete {stamp(row.purge_at, zone)}"
        rows.append({"name": row.name, "emails": ", ".join(emails), "status": Badge(label, tone),
                     "kept": Stacked(period(row), when), "actions": _actions(row, zone, moment)})
    return Table("client-list", [Column("name", "Client"), Column("emails", "Email addresses"),
                                 Column("status", "Status"), Column("kept", "Kept after removal"),
                                 Column("actions", "")], rows,
                 "No clients added yet. Mail is read by each mailbox's rules.")


async def panel(request: Request) -> dict:
    """What the Clients page shows of the list."""
    actor = await current_actor(request)
    zone = ZoneInfo((await request.app.state.settings_service.live()).briefing_timezone)
    return {"listed": table(await service(request).all(actor.name), zone, datetime.now(UTC)),
            "zone": zone.key, "fields": fields(), "action": PATH, "form_id": "client-add-form"}


class ClientListController(Controller):
    path = PATH
    guards = [require("use_loops", "clients")]

    @post(status_code=200)
    async def add(self, request: Request, data: FormData) -> Response | Template:
        actor = await current_actor(request)
        try:
            await service(request).add(actor.name, *_form(data))
        except Rejected as refusal:
            return page(request, "client_form.html", fields=fields(data, refusal.errors), action=PATH,
                        form_id="client-add-form")
        return redirect(SHOWN_ON)

    @get("/{client_id:str}")
    async def edit(self, request: Request, client_id: str) -> Template | Redirect:
        if not request.headers.get("HX-Request"):
            return Redirect(SHOWN_ON)
        row, emails = await _owned(request, client_id)
        data = {"name": row.name, "emails": "\n".join(emails), "amount": str(row.retention_amount),
                "unit": row.retention_unit}
        return page(request, "client_edit_panel.html", title="Edit client", fields=fields(data, prefix="edit"),
                    action=f"{PATH}/{row.uuid}", form_id="client-edit-form")

    @post("/{client_id:str}", status_code=200)
    async def update(self, request: Request, client_id: str, data: FormData) -> Response | Template:
        row, _ = await _owned(request, client_id)
        actor = await current_actor(request)
        try:
            await service(request).edit(actor.name, row.uuid, *_form(data))
        except Rejected as refusal:
            return page(request, "client_form.html", fields=fields(data, refusal.errors, prefix="edit"),
                        action=f"{PATH}/{row.uuid}", form_id="client-edit-form")
        return redirect(SHOWN_ON)

    @post("/{client_id:str}/{what:str}", status_code=200)
    async def change(self, request: Request, client_id: str, what: str) -> Response | Template:
        retention = request.app.state.retention
        action = {"deactivate": retention.deactivate, "reactivate": retention.reactivate, "remove": retention.remove,
                  "restore": retention.restore, "delete": retention.purge, "add-again": retention.add_again}.get(what)
        if action is None:
            raise NotFoundException()
        actor = await current_actor(request)
        try:
            await action(actor.name, client_id)
        except LookupError:
            raise NotFoundException() from None
        except Rejected as refusal:
            return refused(request, refusal.code)
        return redirect(SHOWN_ON)


def _form(data: dict[str, str]) -> tuple[str, str, str, str]:
    return data.get("name", ""), data.get("emails", ""), data.get("amount", ""), data.get("unit", "")


async def _owned(request: Request, client_id: str) -> tuple[Client, list[str]]:
    try:
        return await service(request).get((await current_actor(request)).name, client_id)
    except LookupError:
        raise NotFoundException() from None
