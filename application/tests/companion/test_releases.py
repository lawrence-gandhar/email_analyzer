"""The installers in app_downloads/: what the script writes and what the application will serve."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from app.companion.releases import Releases, detect

SCRIPT = Path(__file__).parents[3] / "scripts" / "companion_manifest.py"


def make(folder, *names, version="0.2.0"):
    for name in names:
        (folder / name).write_bytes(name.encode())
    subprocess.run([sys.executable, str(SCRIPT), str(folder), "--version", version], check=True, capture_output=True)


def test_the_script_lists_each_installer_with_its_checksum_and_signature(tmp_path):
    (tmp_path / "App_0.2.0_x64-setup.exe.sig").write_text("signed\n")
    make(tmp_path, "App_0.2.0_x64-setup.exe", "App_0.2.0_amd64.deb", "App_0.2.0_amd64.AppImage")
    release = Releases(tmp_path).current()
    assert release.version == "0.2.0"
    assert {(f.platform, f.kind, f.signature) for f in release.files} == {
        ("windows", "nsis", "signed"), ("linux", "deb", ""), ("linux", "appimage", "")}
    first = next(f for f in release.files if f.kind == "deb")
    assert first.sha256 == hashlib.sha256(b"App_0.2.0_amd64.deb").hexdigest() and first.size == 19


def test_no_folder_or_a_broken_manifest_is_no_release(tmp_path):
    assert Releases(tmp_path / "missing").current() is None
    assert Releases(tmp_path).current() is None
    for broken in ("not json", "[]", '{"version": "1.0.0"}', '{"version": "1.0.0", "files": [{"name": "x"}]}',
                   json.dumps({"version": "1.0.0", "files": []})):
        (tmp_path / "manifest.json").write_text(broken)
        assert Releases(tmp_path).current() is None, broken


def test_a_name_outside_the_manifest_has_no_path(tmp_path):
    make(tmp_path, "App.deb", "App.AppImage")
    (tmp_path / ".env").write_text("secret")
    releases = Releases(tmp_path)
    assert releases.path("App.deb") == tmp_path / "App.deb"
    for name in ("../.env", ".env", "manifest.json", "nothing.exe"):
        assert releases.path(name) is None, name
    (tmp_path / "App.AppImage").unlink()  # listed but not there
    assert releases.path("App.AppImage") is None
    assert [f.name for f in releases.current().files] == ["App.deb"]


def test_the_system_is_read_from_the_browser():
    windows = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Gecko/20100101 Firefox/130.0"
    linux = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"
    others = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15",
              "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/130.0 Mobile Safari/537.36",
              "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148", "")
    assert detect(windows) == "windows" and detect(linux) == "linux"
    assert [detect(agent) for agent in others] == [""] * 4
