"""Dark and light: the server renders the chosen theme, so a page never flashes the other one."""

from pathlib import Path

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, get, sign_in

DARK, LIGHT = 'data-theme="dark" data-bs-theme="dark"', 'data-theme="light" data-bs-theme="light"'


def test_the_theme_follows_the_cookie_signed_out_and_in(web):
    assert DARK in get(web, "/login").text
    web.cookies.set("theme", "light")
    assert LIGHT in get(web, "/login").text
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    page = get(web, "/").text
    assert LIGHT in page and "data-theme-switch" in page


def test_no_template_relies_on_inline_styles_or_scripts():
    # The content security policy is default-src 'self', so a browser drops both.
    roots = (Path("application/app"), Path("shared/service_kit"), Path("shared/ui_kit/ui_kit"))
    templates = [path for root in roots for path in root.rglob("*.html")]
    assert templates
    assert [str(path) for path in templates if ' style="' in path.read_text() or "<script>" in path.read_text()] == []


def test_the_menu_starts_as_icons_and_stays_as_left(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "ui-layout ui-layout--rail" in get(web, "/").text
    web.cookies.set("rail", "0")
    assert "ui-layout--rail" not in get(web, "/").text
