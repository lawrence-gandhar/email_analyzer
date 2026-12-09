"""One sign-in for the Admin and for Staff; Staff reach nothing of the Admin's."""

import pytest

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in


def add_staff(web, username="sam", password=STAFF_PASSWORD):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    reply = post(web, "/staff", {"username": username, "display_name": username.title(), "password": password})
    assert reply.status_code in (200, 204, 303), reply.text
    web.post("/logout", data={"_csrf_token": web.cookies.get("app_csrftoken")}, follow_redirects=False)


def test_admin_signs_in_with_the_login_from_the_environment_and_sees_the_admin_menu(web):
    assert sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD).headers["location"] == "/"
    page = web.get("/").text
    assert 'href="/staff"' in page and 'href="/audit"' in page


def test_admin_adds_staff_who_then_signs_in(web):
    add_staff(web)
    assert sign_in(web, "sam", STAFF_PASSWORD).status_code == 303


def test_staff_menu_has_no_admin_entries(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    hrefs = {href for _, href, _, _ in web.app.state.product.staff_navigation}
    assert not hrefs & {"/staff", "/audit"}
    page = web.get("/").text
    assert 'href="/staff"' not in page and 'href="/audit"' not in page


def test_the_top_bar_shows_the_staff_members_name_not_the_session_key(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    page = web.get("/").text
    assert "<span>Sam</span>" in page and 'ui-topbar__avatar" aria-hidden="true">S<' in page


@pytest.mark.parametrize("path", ["/staff", "/audit"])
def test_staff_gets_403_on_admin_pages(web, path):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    assert get(web, path).status_code == 403


def test_staff_cannot_add_staff(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    assert post(web, "/staff", {"username": "eve", "display_name": "Eve", "password": STAFF_PASSWORD}).status_code == 403
    assert sign_in(web, "eve", STAFF_PASSWORD).status_code == 401


def test_anonymous_is_sent_to_login(web):
    reply = get(web, "/staff")
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_unknown_user_and_wrong_password_look_the_same(web):
    add_staff(web)
    unknown, wrong = sign_in(web, "nobody", "whatever-password"), sign_in(web, "sam", "not-the-password")
    assert unknown.status_code == wrong.status_code == 401
    assert "Incorrect username or password" in unknown.text and "Incorrect username or password" in wrong.text


def test_disabled_staff_cannot_sign_in_and_is_refused_on_the_next_request(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    assert get(web, "/").status_code == 200
    from tests.test_accounts import set_active_directly

    set_active_directly(web, "sam", False)
    assert get(web, "/").headers["location"].startswith("/login")
    assert sign_in(web, "sam", STAFF_PASSWORD).status_code == 401


def test_login_is_rate_limited(web):
    statuses = [sign_in(web, "admin", "wrong-password").status_code for _ in range(6)]
    assert statuses[:5] == [401] * 5 and statuses[5] == 429
