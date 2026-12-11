"""Signing in over the API: no browser session, no CSRF token, the same limits as the web sign-in."""

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, sign_in
from tests.test_accounts import set_active_directly
from tests.test_staff_auth import add_staff

API = "/api/companion/v1"


def login(web, username="sam", password=STAFF_PASSWORD):
    return web.post(f"{API}/login", json={"username": username, "password": password, "device_name": "Laptop",
                                          "platform": "linux", "app_version": "1.0.0"})


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def signed_in(web):
    add_staff(web)
    web.cookies.clear()
    return login(web).json()


def test_staff_sign_in_without_a_csrf_token(web):
    add_staff(web)
    web.cookies.clear()
    reply = login(web)
    assert reply.status_code == 200, reply.text
    assert set(reply.json()) == {"access_token", "expires_in", "refresh_token"}
    assert not web.cookies  # no browser session is made


def test_the_web_pages_still_need_a_csrf_token(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    assert web.post("/mailboxes", data={"name": "x"}).status_code == 403


def test_the_admin_and_a_wrong_password_are_refused(web):
    add_staff(web)
    assert login(web, ADMIN_USERNAME, ADMIN_PASSWORD).status_code == 401
    assert login(web, "sam", "wrong-password").status_code == 401


def test_too_many_attempts_are_blocked(web):
    add_staff(web)
    replies = [login(web, "sam", "wrong-password").status_code for _ in range(6)]
    assert replies == [401] * 5 + [429]


def test_refresh_and_logout(web):
    tokens = signed_in(web)
    renewed = web.post(f"{API}/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert renewed.status_code == 200
    assert web.post(f"{API}/logout", headers=bearer(renewed.json())).status_code == 204
    assert web.post(f"{API}/logout", headers=bearer(renewed.json())).status_code == 401


def test_no_or_a_bad_token_is_401(web):
    assert web.post(f"{API}/logout").status_code == 401
    assert web.post(f"{API}/logout", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_disabling_the_account_ends_the_session(web):
    tokens = signed_in(web)
    set_active_directly(web, "sam", False)
    assert web.post(f"{API}/logout", headers=bearer(tokens)).status_code == 401


def test_sign_ins_are_audited_without_the_password(web):
    signed_in(web)
    login(web, "sam", "wrong-password")
    web.cookies.clear()
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    page = web.get("/audit").text
    assert "companion" in page and STAFF_PASSWORD not in page and "wrong-password" not in page
