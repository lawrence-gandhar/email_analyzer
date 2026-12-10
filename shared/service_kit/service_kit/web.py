"""Helpers shared by page handlers."""

from datetime import UTC, datetime
from typing import Annotated

from litestar import Request, Response
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Template
from litestar.utils.scope.state import ScopeState
from ui_kit import NavItem

FormData = Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]


def actor(request: Request) -> str:
    return request.session["user"]


def redirect(url: str) -> Response:
    """Send an HTMX request to another page."""
    return Response(None, status_code=204, headers={"HX-Redirect": url})


def refused(request: Request, text: str) -> Template:
    """A message only; the page stays as it is."""
    response = page(request, "messages.html", messages=[(text, "danger")])
    response.headers["HX-Reswap"] = "none"
    return response

def page(request: Request, template_name: str, status_code: int = 200, **context) -> Template:
    context["csrf_token"] = ScopeState.from_scope(request.scope).csrf_token
    context["brand"] = request.app.state.product.brand
    if request.session.get("staff"):
        context.setdefault("notifications_url", request.app.state.product.notifications_url)
    return Template(template_name=template_name, context=context, status_code=status_code)


def shown_name(request: Request, staff: bool) -> str:
    """The person's name for the top bar. The session's own key is a stamp for Staff, never shown."""
    if name := request.session.get("name"):
        return name
    return "Staff" if staff else request.session.get("user")  # a Staff session from before names were kept


def app_page(request: Request, template_name: str, active: str, **context) -> Template:
    """A full page inside the signed-in frame."""
    product = request.app.state.product
    staff = bool(request.session.get("staff"))
    items = product.staff_navigation if staff else product.navigation
    if staff:
        items = items + product.role_navigation.get(getattr(request.state, "actor_role", ""), ())
    menus = product.staff_menus if staff else product.menus
    nav = [NavItem(label, href, icon, href == active, group, menus.get(group, ""))
           for label, href, icon, group in items]
    return page(request, template_name, nav=nav, actor_name=shown_name(request, staff), **context)


def pdf_response(filename: str, data: bytes) -> Response:
    """A PDF download; the filename is stripped of anything that could break the header."""
    safe = "".join(c for c in filename if c.isprintable() and c not in '"\\/;') or "document.pdf"
    return Response(data, media_type="application/pdf", headers={"content-disposition": f'attachment; filename="{safe}"'})


def when(moment: datetime | None) -> str:
    if moment is None:
        return "Never"
    if moment.tzinfo:
        moment = moment.astimezone(UTC)
    return moment.strftime("%d %b %Y, %H:%M UTC")
