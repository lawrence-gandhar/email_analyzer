"""Getting the installers from the web: offered for Local mailboxes, by the browser's system, to Staff."""

import pytest

from tests.companion.test_intake import App
from tests.companion.test_releases import make
from tests.companion.test_web import as_user
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, sign_in
from tests.mailboxes.test_mailboxes_web import LOCAL_FORM

WINDOWS = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/130.0"}
LINUX = {"user-agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0 Safari/537.36"}
EXE, DEB, IMAGE = "Companion App_0.2.0_x64-setup.exe", "Companion App_0.2.0_amd64.deb", "Companion_0.2.0.AppImage"
PAGE = "/companion-download"


@pytest.fixture
def downloads(tmp_path):
    folder = tmp_path / "downloads"
    folder.mkdir()
    return folder


@pytest.fixture
def settings_values(settings_values, downloads):
    return settings_values | {"app_downloads_dir": str(downloads)}


@pytest.fixture
def app(web, queue, downloads):
    make(downloads, EXE, DEB, IMAGE)
    app = App(web, queue)
    as_user(app, "alice")
    return app


def offered(page):
    """The files offered up front, not those under Other versions."""
    return page.split("Other versions")[0]


def test_each_system_is_offered_its_own_installer(app):
    page = offered(app.web.get(PAGE, headers=WINDOWS).text)
    assert EXE in page and DEB not in page and IMAGE not in page
    page = offered(app.web.get(PAGE, headers=LINUX).text)
    assert DEB in page and IMAGE in page and EXE not in page
    for other in ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "Mozilla/5.0 (Linux; Android 14) Mobile"):
        page = app.web.get(PAGE, headers={"user-agent": other}).text
        assert "not available for this device" in page and all(name in page for name in (EXE, DEB, IMAGE))
    assert "0.2.0" in page and "SHA-256" in page


def test_a_file_is_sent_as_an_attachment_and_logged(app):
    reply = app.web.get(f"{PAGE}/{DEB.replace(' ', '%20')}")
    assert reply.status_code == 200 and reply.content == DEB.encode()
    assert reply.headers["content-disposition"].startswith("attachment")
    assert "download" in app.web.get(f"/mailboxes/{app.mailbox}/companion", headers={"HX-Request": "true"}).text
    assert app.web.get(f"{PAGE}/manifest.json").status_code == 404


def test_the_download_is_offered_only_for_a_local_mailbox(app):
    form = app.web.get("/mailboxes/form?provider_kind=local", headers=LINUX).text
    assert DEB in form
    assert DEB in app.web.get(f"/mailboxes/{app.mailbox}/companion", headers=LINUX | {"HX-Request": "true"}).text
    assert DEB not in app.web.get("/mailboxes/form?provider_kind=imap", headers=LINUX).text
    assert DEB not in app.web.get("/mailboxes", headers=LINUX).text
    refused = app.web.post("/mailboxes", headers=LINUX, data=LOCAL_FORM | {
        "name": "", "_csrf_token": app.web.cookies.get("app_csrftoken")})
    assert DEB in refused.text


def test_the_admin_and_the_signed_out_cannot_download(app):
    path = f"{PAGE}/{EXE.replace(' ', '%20')}"
    app.web.cookies.clear()
    reply = app.web.get(path, follow_redirects=False)
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")
    sign_in(app.web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert app.web.get(path).status_code == 403 and app.web.get(PAGE).status_code == 403


def test_signing_in_returns_to_the_download_page(app):
    app.web.cookies.clear()
    where = app.web.get(PAGE, follow_redirects=False).headers["location"]
    assert "next=%2Fcompanion-download" in where


def test_with_no_release_the_page_says_so(app, downloads):
    (downloads / "manifest.json").write_text("broken")
    assert "No installer is available yet" in app.web.get(PAGE, headers=LINUX).text
    assert app.web.get(f"{PAGE}/{DEB.replace(' ', '%20')}").status_code == 404
