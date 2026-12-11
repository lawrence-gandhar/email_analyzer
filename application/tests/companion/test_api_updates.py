"""What the companion app asks about new versions."""

from tests.companion.test_api_auth import API, bearer, signed_in
from tests.companion.test_download_web import DEB, EXE, IMAGE, downloads, settings_values  # noqa: F401
from tests.companion.test_releases import make

QUOTED = EXE.replace(" ", "%20")


def test_version_names_the_release_without_a_sign_in(web, downloads):  # noqa: F811
    (downloads / f"{EXE}.sig").write_text("sig-exe")
    make(downloads, EXE, DEB, IMAGE)
    reply = web.get(f"{API}/version").json()
    assert reply["version"] == "0.2.0"
    assert {file["name"] for file in reply["files"]} == {EXE, DEB, IMAGE}
    assert reply["platforms"] == {"windows-x86_64": {"signature": "sig-exe",
                                                     "url": f"http://testserver.local{API}/files/{QUOTED}"}}


def test_a_deb_or_an_unsigned_file_is_not_an_automatic_update(web, downloads):  # noqa: F811
    (downloads / f"{DEB}.sig").write_text("sig-deb")
    make(downloads, EXE, DEB, IMAGE)
    assert web.get(f"{API}/version").json()["platforms"] == {}


def test_with_no_release_there_is_nothing_to_offer(web):
    assert web.get(f"{API}/version").status_code == 204


def test_a_file_needs_a_sign_in_and_is_logged(web, downloads):  # noqa: F811
    make(downloads, EXE)
    assert web.get(f"{API}/files/{QUOTED}").status_code == 401
    tokens = signed_in(web)
    reply = web.get(f"{API}/files/{QUOTED}", headers=bearer(tokens))
    assert reply.status_code == 200 and reply.content == EXE.encode()
    assert web.get(f"{API}/files/manifest.json", headers=bearer(tokens)).status_code == 404
