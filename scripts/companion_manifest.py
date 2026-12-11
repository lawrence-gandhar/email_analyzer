#!/usr/bin/env python3
"""Write app_downloads/manifest.json for the installers in a folder.

    python scripts/companion_manifest.py app_downloads --version 0.2.0

A file's update signature is read from <name>.sig beside it, when there is one.
"""

import argparse
import hashlib
import json
from pathlib import Path

KINDS = {".exe": ("windows", "nsis"), ".deb": ("linux", "deb"), ".AppImage": ("linux", "appimage")}


def describe(path: Path) -> dict:
    platform, kind = KINDS[path.suffix]
    signature = path.with_name(path.name + ".sig")
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(1024 * 1024):  # hashlib.file_digest needs Python 3.11
            digest.update(block)
    return {"platform": platform, "kind": kind, "name": path.name, "sha256": digest.hexdigest(), "size": path.stat().st_size,
            "signature": signature.read_text(encoding="utf-8").strip() if signature.is_file() else ""}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--version", required=True, help="the version these installers are, such as 0.2.0")
    asked = parser.parse_args()
    files = [describe(path) for path in sorted(asked.folder.iterdir()) if path.is_file() and path.suffix in KINDS]
    if not files:
        parser.error(f"no installer (.exe, .deb, .AppImage) in {asked.folder}")
    kinds = [file["kind"] for file in files]
    if len(set(kinds)) != len(kinds):
        parser.error("keep one installer of each kind: remove the old ones first")
    manifest = asked.folder / "manifest.json"
    manifest.write_text(json.dumps({"version": asked.version, "files": files}, indent=2) + "\n", encoding="utf-8")
    print(f"{manifest}: version {asked.version}, {len(files)} files")


if __name__ == "__main__":
    main()
