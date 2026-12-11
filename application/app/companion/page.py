"""The web pages: a mailbox owner's signed-in computers and their log, and the Admin's log of everyone."""

from litestar import Controller, Request, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.columns import now
from service_kit.web import app_page, page, when
from ui_kit import Action, Actions, Badge, Column, Stacked, Table

from app.auth import current_actor
from app.companion.models import CompanionDevice, CompanionLog

TONES = {"info": "neutral", "warning": "warning", "error": "danger"}
LOG_PATH = "/companion-log"
ADMIN_ENTRIES = 200


def log_table(rows: list[CompanionLog], *, owners: bool) -> Table:
    columns = [Column("when", "When"), Column("event", "Event"), Column("detail", "Detail")]
    if owners:
        columns.insert(1, Column("owner", "Who"))
    listed = [{"when": when(row.happened_at), "owner": row.owner_username or "Not signed in",
               "event": Badge(row.event, TONES.get(row.level, "neutral")),
               "detail": row.detail.strip("{}").replace('"', "")} for row in rows]
    return Table("companion-log", columns, listed, "Nothing has been logged yet.")


def computers(mailbox_id: str, devices: list[CompanionDevice]) -> Table:
    rows = [{"name": Stacked(device.name or "Unnamed computer", f"{device.platform} {device.app_version}".strip()),
             "seen": when(device.last_seen_at), "synced": when(device.last_sync_at),
             "actions": Actions([Action(
                 "Revoke", "la-unlink", post=f"/mailboxes/{mailbox_id}/companion/{device.uuid}/revoke", panel=True,
                 confirm="Sign this computer out? It has to sign in again to send mail.")])}
            for device in devices]
    return Table("companion-computers", [Column("name", "Computer"), Column("seen", "Last seen"),
                                         Column("synced", "Last mail"), Column("actions", "")], rows,
                 "No computer is signed in.")


async def _panel(request: Request, mailbox_id: str) -> Template:
    actor = await current_actor(request)
    if await request.app.state.companion_mailboxes.get(actor.name, mailbox_id) is None:
        raise NotFoundException()
    devices = await request.app.state.companion_repository.signed_in(actor.name, now())
    entries = await request.app.state.companion_log.recent(actor.name)
    return page(request, "companion_panel.html", computers=computers(mailbox_id, devices),
                log=log_table(entries, owners=False))


class CompanionPanelController(Controller):
    path = "/mailboxes/{mailbox_id:str}/companion"
    guards = [require("use_mailboxes", "mailboxes")]

    @get()
    async def panel(self, request: Request, mailbox_id: str) -> Template:
        return await _panel(request, mailbox_id)

    @post("/{device_id:str}/revoke", status_code=200)
    async def revoke(self, request: Request, mailbox_id: str, device_id: str) -> Template:
        actor = await current_actor(request)
        device = await request.app.state.companion_repository.get(CompanionDevice, device_id)
        if device is None or device.owner_username != actor.name or \
                await request.app.state.companion_mailboxes.get(actor.name, mailbox_id) is None:
            raise NotFoundException()
        await request.app.state.companion_sessions.revoke(actor.name, device_id)
        await request.app.state.audit.record(actor.name, "companion.revoked", device.name, "success")
        await request.app.state.companion_log.record(actor.name, device_id, "info", "revoked")
        return await _panel(request, mailbox_id)


class CompanionLogController(Controller):
    path = LOG_PATH
    guards = [require("view_companion_log", "companion log")]  # no Staff list holds it: the Admin only

    @get()
    async def index(self, request: Request) -> Template:
        rows = await request.app.state.companion_log.recent(None, ADMIN_ENTRIES)
        return app_page(request, "companion_log.html", LOG_PATH, title="Companion log",
                        log=log_table(rows, owners=True), limit=ADMIN_ENTRIES)
