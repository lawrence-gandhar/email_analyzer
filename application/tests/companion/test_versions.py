"""A release has one version: the installer's name, the app's own report and the updater must agree."""

import json
import tomllib
from pathlib import Path

APP = Path(__file__).parents[3] / "companion_app"


def test_the_app_has_one_version():
    shown = json.loads((APP / "src-tauri" / "tauri.conf.json").read_text())["version"]
    for crate in ("core", "src-tauri"):
        assert tomllib.loads((APP / crate / "Cargo.toml").read_text())["package"]["version"] == shown, crate


def test_installers_are_built_for_windows_and_linux():
    targets = json.loads((APP / "src-tauri" / "tauri.conf.json").read_text())["bundle"]["targets"]
    assert {"nsis", "deb", "appimage"} <= set(targets)
