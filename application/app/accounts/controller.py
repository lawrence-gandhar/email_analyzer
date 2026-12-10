"""The Admin's Staff page."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.permissions import Actor
from service_kit.web import FormData, app_page, page, redirect, refused
from ui_kit import Action, Actions, Badge, Column, Field, Table

from app.accounts.models import MANAGEMENT_ROLE, STAFF_ROLE
from app.accounts.service import StaffService

PATH = "/staff"
MANAGE = "manage_staff"
ROLE_OPTIONS = ((STAFF_ROLE, "Staff"), (MANAGEMENT_ROLE, "Management"))


def service(request: Request) -> StaffService:
    return request.app.state.staff_service


def admin(request: Request) -> Actor:
    return Actor(request.session["user"], is_admin=True)


def form_fields(data: dict[str, str] | None = None, errors: dict[str, str] | None = None) -> list[Field]:
    data, errors = data or {}, errors or {}
    return [
        Field("username", "Username", value=data.get("username", ""), required=True, error=errors.get("username", ""),
              help="Lower case letters, digits, dots, dashes, underscores.", autocomplete="off"),
        Field("display_name", "Name", value=data.get("display_name", ""), required=True,
              error=errors.get("display_name", "")),
        Field("password", "Password", "password", required=True, error=errors.get("password", ""),
              help="At least 12 characters.", autocomplete="new-password"),
        Field("role", "Role", "select", value=data.get("role", STAFF_ROLE), options=ROLE_OPTIONS,
              error=errors.get("role", ""),
              help="Management is also Staff, and may see insights across mailboxes that are not private."),
    ]


class StaffController(Controller):
    path = PATH
    guards = [require(MANAGE, "staff")]

    @get()
    async def index(self, request: Request) -> Template:
        rows = []
        found = await service(request).list(admin(request))
        for staff in found:
            action = Action("Disable" if staff.is_active else "Enable", "la-user-slash" if staff.is_active else "la-user-check",
                            post=f"{PATH}/{staff.uuid}/{'disable' if staff.is_active else 'enable'}", target="body")
            usage = Action("Usage", "la-chart-bar", href=f"{PATH}/{staff.uuid}/usage")
            if staff.role == MANAGEMENT_ROLE:
                change = Action("Make Staff", "la-user", post=f"{PATH}/{staff.uuid}/role/{STAFF_ROLE}", target="body")
            else:
                change = Action("Make Management", "la-user-tie", post=f"{PATH}/{staff.uuid}/role/{MANAGEMENT_ROLE}",
                                target="body", confirm=f"Let {staff.display_name} see other people's analyzed mail?")
            rows.append({"username": staff.username, "name": staff.display_name,
                         "role": dict(ROLE_OPTIONS)[staff.role], "team": staff.team or "—",
                         "status": Badge("Active", "success") if staff.is_active else Badge("Disabled", "danger"),
                         "actions": Actions([usage, change, action])})
        table = Table("staff", [Column("username", "Username"), Column("name", "Name"), Column("role", "Role"), Column("team", "Team"), Column("status", "Status"),
                                Column("actions", "")], rows, "No Staff yet. Use Add Staff to create the first one.")
        return app_page(request, "staff.html", PATH, title="Staff", staff_table=table, fields=form_fields(),
                        people=[(staff.uuid, staff.display_name) for staff in found],
                        teams=sorted({staff.team for staff in found if staff.team}))

    @post("/team", status_code=200)
    async def set_team(self, request: Request, data: FormData) -> Response:
        try:
            await service(request).set_team(admin(request), data.get("staff", ""), data.get("team", ""))
        except LookupError:
            raise NotFoundException() from None
        except Rejected as refusal:
            return refused(request, refusal.errors["team"])
        return redirect(PATH)

    @post(status_code=200)
    async def add(self, request: Request, data: FormData) -> Response | Template:
        settings = request.app.state.settings
        try:
            await service(request).add(admin(request), data.get("username", ""), data.get("display_name", ""),
                                       data.get("password", ""), reserved={settings.admin_username},
                                       role=data.get("role", STAFF_ROLE))
        except Rejected as refusal:
            return page(request, "staff_form.html", fields=form_fields(data, refusal.errors))
        return redirect(PATH)

    @post("/{staff_id:str}/role/{role:str}", status_code=200)
    async def change_role(self, request: Request, staff_id: str, role: str) -> Response:
        await service(request).set_role(admin(request), staff_id, role)
        return redirect(PATH)

    @post("/{staff_id:str}/disable", status_code=200)
    async def disable(self, request: Request, staff_id: str) -> Response:
        await service(request).set_active(admin(request), staff_id, False)
        return redirect(PATH)

    @post("/{staff_id:str}/enable", status_code=200)
    async def enable(self, request: Request, staff_id: str) -> Response:
        await service(request).set_active(admin(request), staff_id, True)
        return redirect(PATH)
