"""The companion app's installers: the files in app_downloads/ that its manifest names.

The manifest is written by scripts/companion_manifest.py and read on every request, so a new release needs no
restart. A manifest that cannot be read, or that names no file which is there, is no release.
"""

import json
from dataclasses import dataclass
from pathlib import Path

MANIFEST = "manifest.json"
KINDS = {"nsis": "windows", "deb": "linux", "appimage": "linux"}  # what is built, and what it runs on


@dataclass(frozen=True)
class ReleaseFile:
    platform: str
    kind: str
    name: str
    sha256: str
    signature: str
    size: int


@dataclass(frozen=True)
class Release:
    version: str
    files: list[ReleaseFile]


def detect(user_agent: str) -> str:
    """windows or linux; empty for a phone, a Mac or anything else the app does not run on."""
    if "Mobile" in user_agent or "Android" in user_agent:
        return ""
    if "Windows NT" in user_agent:
        return "windows"
    return "linux" if "Linux" in user_agent else ""


class Releases:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def _listed(self, entry: dict) -> ReleaseFile:
        row = ReleaseFile(**{key: entry[key] for key in ReleaseFile.__annotations__})
        if row.name != Path(row.name).name or row.name == MANIFEST or KINDS.get(row.kind) != row.platform:
            raise ValueError(row.name)
        return row

    def current(self) -> Release | None:
        try:
            data = json.loads((self.folder / MANIFEST).read_text(encoding="utf-8"))
            files = [self._listed(entry) for entry in data["files"]]
            files = [row for row in files if (self.folder / row.name).is_file()]
            return Release(str(data["version"]), files) if files else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def path(self, name: str) -> Path | None:
        """Only a file the manifest names, so nothing else in the folder or outside it can be asked for."""
        release = self.current()
        if release is None or all(row.name != name for row in release.files):
            return None
        return self.folder / name


LABELS = {"nsis": "Windows installer (.exe)", "deb": "Ubuntu or Debian (.deb)", "appimage": "Other Linux (AppImage)"}


def offer(releases: Releases, user_agent: str) -> dict:
    """What the download panel shows: this system's installers first, the others under Other versions."""
    release = releases.current()
    system = detect(user_agent)
    rows = [{"label": LABELS[file.kind], "name": file.name, "size": f"{file.size / 1_048_576:.1f} MB",
             "sha256": file.sha256, "platform": file.platform} for file in (release.files if release else [])]
    return {"version": release.version if release else "", "system": system,
            "mine": [row for row in rows if row["platform"] == system],
            "others": [row for row in rows if row["platform"] != system]}
