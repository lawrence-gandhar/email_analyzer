"""The Staff pages for mailboxes. Someone else's mailbox is a 404, never a 403, so its existence is not revealed."""

import json
from dataclasses import replace

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import FormData, app_page, page, redirect, refused
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.auth import current_actor
from app.mailboxes.models import Mailbox
from app.mailboxes.service import CONNECTION_WORKS, LOCAL, MailboxService
from app.runstate import in_progress

PATH = "/mailboxes"
USE = "use_mailboxes"
PROTOCOL_OPTIONS = (("imap", "IMAP (recommended: keeps your mail on the server)"), ("pop3", "POP3"),
                    (LOCAL, "Local (mail kept on your computer, sent by the companion app)"))
LOCAL_FIELDS = ("provider_kind", "name", "username", "track_loops")
TRACK_OPTIONS = (("yes", "Yes: also read the Sent folder, and who wrote to whom and when"),
                 ("no", "No: only analyze the emails my rules match"))
SECURITY_OPTIONS = (("ssl", "SSL/TLS (usually port 993)"), ("starttls", "STARTTLS (usually port 143)"),
                    ("none", "None (not encrypted)"))


def service(request: Request) -> MailboxService:
    return request.app.state.mailbox_service


def to_int(value: str, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except ValueError:
        return default


def values(data: dict[str, str]) -> dict:
    return dict(provider_kind=data.get("provider_kind", "imap"), name=data.get("name", ""),
                host=data.get("host", ""), port=to_int(data.get("port", "")),
                security=data.get("security", ""), username=data.get("username", ""),
                secret=data.get("secret", ""), interval_minutes=to_int(data.get("interval_minutes", "15")),
                track_loops=data.get("track_loops", "yes") == "yes")


def form_fields(data: dict[str, str] | None = None, errors: dict[str, str] | None = None, *,
                editing: bool = False) -> list[Field]:
    data = data or {"provider_kind": "imap", "port": "993", "security": "ssl", "interval_minutes": "15"}
    errors = errors or {}
    fields = [
        Field("provider_kind", "Protocol", "select", value=data.get("provider_kind", "imap"),
              options=PROTOCOL_OPTIONS, error=errors.get("provider_kind", "")),
        Field("name", "Name", value=data.get("name", ""), required=True, error=errors.get("name", "")),
        Field("host", "Mail server", value=data.get("host", ""), required=True, placeholder="mail.example.com",
              error=errors.get("host", "")),
        Field("port", "Port", "number", value=data.get("port", ""), required=True, error=errors.get("port", ""),
              help="With SSL/TLS: 993 for IMAP, 995 for POP3."),
        Field("security", "Security", "select", value=data.get("security", "ssl"), options=SECURITY_OPTIONS,
              error=errors.get("security", "")),
        Field("username", "Username", value=data.get("username", ""), required=True, autocomplete="off",
              error=errors.get("username", "")),
        Field("secret", "Password", "password", required=not editing, autocomplete="new-password",
              error=errors.get("secret", ""),
              help="Leave empty to keep the current password." if editing else "Stored encrypted; never shown again."),
        Field("interval_minutes", "Check every (minutes)", "number", value=data.get("interval_minutes", "15"),
              error=errors.get("interval_minutes", "")),
        Field("track_loops", "Track open loops and clients", "select", value=data.get("track_loops", "yes"),
              options=TRACK_OPTIONS),
    ]
    if data.get("provider_kind") != LOCAL:
        return fields
    shown = {field.name: field for field in fields if field.name in LOCAL_FIELDS}
    shown["username"] = replace(shown["username"], label="Your email address", placeholder="me@company.com",
                                help="Tells the mail you sent from the mail you received.")
    return list(shown.values())


def form_data(row: Mailbox) -> dict[str, str]:
    return {"provider_kind": row.provider_kind, "name": row.name, "host": row.host, "port": str(row.port),
            "security": row.security,
            "username": row.username, "interval_minutes": str(row.interval_minutes),
            "track_loops": "yes" if row.track_loops else "no"}


def busy(row: Mailbox) -> bool:
    return in_progress(row.last_status, row.last_run_at)


def run_action(row: Mailbox) -> Action:
    if busy(row):
        return Action("Running…", "la-pause", disabled=True)
    return Action("Run now", "la-play", post=f"/mailboxes/{row.uuid}/run", panel=True)


def look_back_action(row: Mailbox) -> list[Action]:
    """Analyze recent mail again for what it tells about clients; only where that is kept."""
    if not (row.is_active and row.track_loops):
        return []
    return [Action("Look back", "la-history", get=f"{PATH}/{row.uuid}/backfill", disabled=busy(row))]


def last_check(row: Mailbox):
    status = row.last_status or ("Waiting for the companion app" if row.provider_kind == LOCAL else "Not tested")
    try:
        missing = json.loads(row.ledger_state or "{}").get("sent", {}).get("missing")
    except (ValueError, AttributeError):
        missing = False
    return Stacked(status, "No Sent folder found: replies are not seen.") if missing and row.track_loops else status


def table(rows: list[Mailbox]) -> Table:
    out = []
    for row in rows:
        toggle = Action("Disable" if row.is_active else "Enable", "la-toggle-on" if row.is_active else "la-toggle-off",
                        post=f"{PATH}/{row.uuid}/{'disable' if row.is_active else 'enable'}", target="body")
        private = Action("Make visible" if row.private else "Make private",
                         "la-eye" if row.private else "la-eye-slash",
                         post=f"{PATH}/{row.uuid}/{'visible' if row.private else 'private'}", target="body")
        out.append({
            "name": Stacked(row.name, "Local · mail sent by the companion app" if row.provider_kind == LOCAL
                            else f"{row.provider_kind.upper()} · {row.host}:{row.port}"),
            "username": row.username,
            "status": Badge("Active", "success") if row.is_active else Badge("Disabled", "danger"),
            "seen": Badge("Private", "warning") if row.private else Badge("Management", "neutral"),
            "check": last_check(row),
            "actions": Actions([Action("Edit", "la-edit", get=f"{PATH}/{row.uuid}"),
                                Action("Rules", "la-filter", href=f"{PATH}/{row.uuid}/filters"),
                                *([Action("View pipeline run", "la-eye", get=f"/runs/{row.last_run_id}")]
                                  if row.last_run_id else []),
                                run_action(row),
                                *look_back_action(row),
                                *([Action("Test connection", "la-plug", post=f"{PATH}/{row.uuid}/test",
                                          target="body")] if row.provider_kind != LOCAL
                                  else [Action("Companion app", "la-laptop", get=f"{PATH}/{row.uuid}/companion")]),
                                private, toggle])})
    return Table("mailboxes", [Column("name", "Mailbox"), Column("username", "Username"), Column("status", "Status"),
                               Column("seen", "Seen by"),
                               Column("check", "Last check"), Column("actions", "")], out,
                 "No mailboxes yet. Use Add a mailbox to connect your first one.")


def download_for(request: Request, provider_kind: str) -> dict | None:
    """The companion app's installers, only beside a Local mailbox."""
    if provider_kind != LOCAL:
        return None
    return request.app.state.download_offer(request.headers.get("user-agent", ""))


def redirect_to_list() -> Redirect:
    """The edit form only exists inside the side panel; opened as a page it goes back to the list."""
    return Redirect(PATH, status_code=303)


async def owned(request: Request, mailbox_id: str) -> Mailbox:
    try:
        return await service(request).get_for_staff(await current_actor(request), mailbox_id)
    except LookupError:
        raise NotFoundException() from None


class MailboxController(Controller):
    path = PATH
    guards = [require(USE, "mailboxes")]

    @get()
    async def index(self, request: Request) -> Template:
        rows = await service(request).list_for_staff(await current_actor(request))
        return app_page(request, "mailboxes.html", PATH, title="Mailboxes", fields=form_fields(),
                        mailbox_table=table(rows), action=PATH,
                        running=any(busy(row) for row in rows))

    @post(status_code=200)
    async def add(self, request: Request, data: FormData) -> Response | Template:
        try:
            await service(request).add(await current_actor(request), **values(data))
        except Rejected as refusal:
            return page(request, "mailbox_form.html", fields=form_fields(data, refusal.errors), action=PATH,
                        download=download_for(request, data.get("provider_kind", "")),
                        problem=refusal.errors.get("connection", ""))
        return redirect(PATH)

    @get("/form")
    async def form(self, request: Request, provider_kind: str = "imap", name: str = "", username: str = "",
                   mailbox: str = "") -> Template:
        """The fields for the chosen protocol, keeping what was typed. A password is never sent here."""
        if mailbox:
            await owned(request, mailbox)
        port = "995" if provider_kind == "pop3" else "993"
        data = {"provider_kind": provider_kind, "name": name, "username": username, "port": port,
                "security": "ssl", "interval_minutes": "15"}
        return page(request, "mailbox_form.html", fields=form_fields(data, editing=bool(mailbox)),
                    action=f"{PATH}/{mailbox}" if mailbox else PATH, editing=mailbox, problem="",
                    download=download_for(request, provider_kind))

    @get("/{mailbox_id:str}")
    async def edit(self, request: Request, mailbox_id: str) -> Template | Redirect:
        row = await owned(request, mailbox_id)
        if not request.headers.get("HX-Request"):
            return redirect_to_list()
        return page(request, "mailbox_edit_panel.html", title="Edit mailbox", fields=form_fields(form_data(row),
                    editing=True), action=f"{PATH}/{row.uuid}", editing=row.uuid, problem="")

    @post("/{mailbox_id:str}", status_code=200)
    async def update(self, request: Request, mailbox_id: str, data: FormData) -> Response | Template:
        await owned(request, mailbox_id)
        try:
            await service(request).update(await current_actor(request), mailbox_id, **values(data))
        except Rejected as refusal:
            return page(request, "mailbox_form.html", fields=form_fields(data, refusal.errors, editing=True),
                        action=f"{PATH}/{mailbox_id}", editing=mailbox_id,
                        problem=refusal.errors.get("connection", ""))
        return redirect(PATH)

    @post("/{mailbox_id:str}/test", status_code=200)
    async def check(self, request: Request, mailbox_id: str) -> Response | Template:
        await owned(request, mailbox_id)
        try:
            await service(request).test(await current_actor(request), mailbox_id)
        except Rejected as refusal:
            return refused(request, refusal.errors["connection"])
        response = page(request, "messages.html", messages=[(CONNECTION_WORKS, "success")])
        response.headers["HX-Reswap"] = "none"
        return response

    @post("/{mailbox_id:str}/disable", status_code=200)
    async def disable(self, request: Request, mailbox_id: str) -> Response:
        await owned(request, mailbox_id)
        await service(request).set_active(await current_actor(request), mailbox_id, False)
        return redirect(PATH)

    @post("/{mailbox_id:str}/enable", status_code=200)
    async def enable(self, request: Request, mailbox_id: str) -> Response:
        await owned(request, mailbox_id)
        await service(request).set_active(await current_actor(request), mailbox_id, True)
        return redirect(PATH)

    @post("/{mailbox_id:str}/private", status_code=200)
    async def make_private(self, request: Request, mailbox_id: str) -> Response:
        await owned(request, mailbox_id)
        await service(request).set_private(await current_actor(request), mailbox_id, True)
        return redirect(PATH)

    @post("/{mailbox_id:str}/visible", status_code=200)
    async def make_visible(self, request: Request, mailbox_id: str) -> Response:
        await owned(request, mailbox_id)
        await service(request).set_private(await current_actor(request), mailbox_id, False)
        return redirect(PATH)
