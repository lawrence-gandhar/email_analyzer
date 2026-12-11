"""Which role reaches which page."""

import pytest
from service_kit.permissions import Actor

from app.auth import STAFF_ALLOWED, RoleChecker
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in

ADMIN = Actor("admin", is_admin=True)
STAFF = Actor("sam", staff=True, role="staff")
MANAGEMENT = Actor("mia", staff=True, role="management")

ADMIN_PAGES = ("/audit", "/companion-log", "/staff", "/settings", "/system-prompts")
OWN_WORK_PAGES = ("/mailboxes", "/mailboxes/form", "/companion-download", "/results", "/loops", "/delivery", "/opportunities", "/actions", "/team", "/briefing", "/clients", "/ignored", "/prepare", "/prompts", "/notifications", "/notifications/count")
SHARED_PAGES = ("/",)
MANAGEMENT_PAGES = ("/insights/clients", "/insights/prepare", "/insights/delivery", "/insights/opportunities", "/insights/actions", "/insights/team", "/insights/briefing", "/insights/dashboard", "/insights/kpis")
OPEN_PAGES = ("/login", "/health")


@pytest.mark.parametrize("actor, allowed", [(ADMIN, False), (STAFF, False), (MANAGEMENT, True), (None, False)])
def test_only_management_uses_insights(actor, allowed):
    assert RoleChecker(STAFF_ALLOWED).allows(actor, "use_insights", "insights") is allowed


def test_every_page_is_in_the_table(web):
    pages = {route.path for route in web.app.routes
             if "GET" in getattr(route, "methods", ()) and "{" not in route.path
             and not route.path.startswith("/api/")}  # the APIs have token sign-in and tests of their own
    assert pages == set(ADMIN_PAGES + OWN_WORK_PAGES + SHARED_PAGES + OPEN_PAGES + MANAGEMENT_PAGES)


@pytest.mark.parametrize("who", ["admin", "staff", "management"])
def test_pages_by_role(web, who):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    if who != "admin":
        post(web, "/staff", {"username": "sam", "display_name": "Sam", "password": STAFF_PASSWORD, "role": who})
        web.post("/logout", data={"_csrf_token": web.cookies.get("app_csrftoken")}, follow_redirects=False)
        sign_in(web, "sam", STAFF_PASSWORD)
    refused = OWN_WORK_PAGES if who == "admin" else ADMIN_PAGES
    allowed = SHARED_PAGES + (ADMIN_PAGES if who == "admin" else OWN_WORK_PAGES)
    if who == "management":
        allowed += MANAGEMENT_PAGES
    else:
        refused += MANAGEMENT_PAGES
    assert {path: get(web, path).status_code for path in allowed} == dict.fromkeys(allowed, 200)
    assert {path: get(web, path).status_code for path in refused} == dict.fromkeys(refused, 403)
