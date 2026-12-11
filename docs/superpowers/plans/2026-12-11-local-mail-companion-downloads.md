# Local Mail Companion, Part 4: Downloads, Updates and Windows Installers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Offer the companion app's installers on the web for Local mailboxes, build them for Windows and Linux, and let the app update itself.

**Architecture:** Built installers sit in `app_downloads/` with a `manifest.json` made by a script; the web container reads it. The web app offers files by the browser's operating system; the companion API serves the same files to a signed-in app. GitHub Actions builds the installers. The app uses Tauri's updater where the package can replace itself, and otherwise opens the web download.

**Tech Stack:** Litestar, Jinja, Tauri 2 (`tauri-plugin-updater`), Rust, GitHub Actions, Docker Compose.

**Spec:** [phase 11 design](../../phases/11-local-mail-companion/design.md), [app design](../../../companion_app/docs/design.md), [API](../../../companion_app/docs/api.md)

## Global Constraints

- Installers: `.exe` for Windows; `.deb` and AppImage for Linux. The built files are never committed.
- Offered only when **Local** is chosen on the mailbox form, and on a Local mailbox's **Companion app** panel. Staff only.
- The app checks for a new version at start and once a day, and installs only when the user clicks **Update**.
- An update is installed only after its signature is verified.
- The private signing key never enters the repository, a log or this session's output.
- Downloads, update checks and installs are logged, without secrets.
- `app_downloads/` is mounted read-only. No new database migration.
- Update `README.md` in every commit. No reviewer agent.

## Review Focus

- `app_downloads/` empty or missing, or a manifest that is broken or names a missing file: the panel says no installer is available; nothing fails with a 500.
- A file name with `..`, `/` or one not in the manifest: 404.
- A manifest version equal to or older than the app's: no update offered.
- An update is available while a sync is running: the sync finishes before the app restarts.
- No signing key configured: installers still build, and the app offers the manual download.

---

### Task 1: Manifest and release files (server)

**Files:** Create `application/app/companion/releases.py`, `scripts/companion_manifest.py`, `app_downloads/.gitkeep`; Modify `application/app/config.py`, `compose.yaml`, `.gitignore`, `.dockerignore`; Test `application/tests/companion/test_releases.py`.

**Interfaces (produces):**
- `Release(version: str, files: list[ReleaseFile])`; `ReleaseFile(platform: "windows"|"linux", kind: "nsis"|"deb"|"appimage", name: str, sha256: str, signature: str, size: int)`
- `Releases(folder: Path).current() -> Release | None` (re-reads the manifest each call); `.path(name: str) -> Path | None` (only names in the manifest that exist)
- `python scripts/companion_manifest.py app_downloads --version 0.2.0` writes `manifest.json`; kind from the suffix (`.exe`, `.deb`, `.AppImage`), `signature` from `<name>.sig` when present
- Setting `app_downloads_dir: str`, default `app_downloads`; compose mounts `./app_downloads:/srv/app_downloads:ro` on `web`

- [x] Failing tests: `test_the_script_lists_each_installer_with_its_checksum_and_signature`, `test_no_folder_or_a_broken_manifest_is_no_release`, `test_a_name_outside_the_manifest_has_no_path` (`../.env`, `manifest.json`, a listed but missing file → `None`)
- [x] Implement; run `pytest application/tests/companion -q` → pass
- [x] Commit `feat: read the companion app's released installers`

### Task 2: Download on the web

**Files:** Modify `application/app/companion/page.py`, `mailboxes/controller.py`, `templates/mailbox_form.html`, `templates/companion_panel.html`, `main.py`; Create `templates/companion_download.html`; Test `application/tests/companion/test_download_web.py`.

**Interfaces:** consumes Task 1.
- `detect(user_agent: str) -> "windows" | "linux" | ""` in `releases.py`: phones and macOS give `""`
- `GET /companion-download` — page (the app opens it); `GET /companion-download/{name}` — the file as an attachment; both `require("use_mailboxes", ...)`
- The same panel is included on the Local form and the Companion app panel: Windows → the `.exe`; Linux → `.deb` and AppImage; **Other versions** lists all; macOS or phone → "The app is not available for this device."; each with size and SHA-256

- [x] Failing tests: `test_each_system_is_offered_its_own_installer` (Windows, Linux, macOS, Android agents), `test_the_download_is_offered_only_for_a_local_mailbox`, `test_the_admin_and_the_signed_out_cannot_download`, `test_a_download_is_logged`, `test_with_no_release_the_panel_says_so`
- [x] Implement; run companion and mailbox tests → pass
- [x] Commit `feat: download the companion app from a Local mailbox`

### Task 3: Version check and files for the app

**Files:** Modify `application/app/companion/controller.py`, `companion_app/docs/api.md`; Test `application/tests/companion/test_api_updates.py`.

**Interfaces:**
- `GET /api/companion/v1/version` (no sign-in): `{"version", "files": [{platform, kind, name, sha256, signature}], "platforms": {"windows-x86_64": {url, signature}, "linux-x86_64": {url, signature}}}`; 204 with no release. `platforms` holds only signed `nsis` and `appimage` files; `url` is absolute, from the request.
- `GET /api/companion/v1/files/{name}` (bearer token): the file; 404 as in Task 1.

- [x] Failing tests: `test_version_names_the_release`, `test_an_unsigned_file_is_not_an_automatic_update`, `test_a_file_needs_a_sign_in`, `test_an_unknown_file_is_404`
- [x] Implement; run → pass. Commit `feat: tell the companion app about new versions`

### Task 4: Updates in the app

**Files:** Create `companion_app/core/src/update.rs`, `core/tests/update.rs`; Modify `core/src/{api,lib}.rs`, `src-tauri/{Cargo.toml,tauri.conf.json}`, `src-tauri/src/{main,engine}.rs`, `ui/{index.html,app.js,app.css}`.

**Interfaces:**
- `update::available(current: &str, offered: &str) -> bool` (semver; unreadable → false)
- `update::Method { Install, Download }`; `update::method(os: &str, appimage: bool, key: bool, signed: bool) -> Method`: `Install` only when `key && signed && (os == "windows" || appimage)`
- `Client::version() -> Result<Option<Release>, ApiError>`
- Engine: checks at start and every 24 hours; `Status.update: Option<{version, method}>`; commands `check_updates`, `install_update`
- `Install`: Tauri updater with the signed-in token; the download URL's origin is replaced with the server the user signed in to, which must pass the existing `secure()` check (so the updater's insecure-transport option is safe for localhost only). Waits for a running sync, then installs and restarts.
- `Download`: opens `<server>/companion-download` in the browser.
- UI: a line on Home "Version X is available" with **Update**; **Check for updates** on Settings, with "You have the newest version." when there is none.
- `plugins.updater.pubkey` in `tauri.conf.json` is empty until Task 6; empty means `key == false`.

- [x] Failing tests: `only_a_newer_version_is_offered`, `a_package_that_cannot_replace_itself_is_downloaded` (all of `method`'s cases), `the_version_is_read_from_the_server` (including 204)
- [x] Implement; `companion_app/dev.sh cargo test` and `dev.sh cargo build` → pass
- [x] Commit `feat: check for and install companion app updates`

### Task 5: Build installers in GitHub Actions

**Files:** Create `.github/workflows/companion.yml`, `companion_app/src-tauri/updater.conf.json` (`{"bundle": {"createUpdaterArtifacts": true}}`); Modify `src-tauri/tauri.conf.json` (add `nsis` to targets); Test `application/tests/companion/test_versions.py`.

- Runs on `workflow_dispatch`, tags `companion-v*`, and pull requests touching `companion_app/**`.
- `windows-latest`: `cargo test`, then `cargo tauri build --bundles nsis`. `ubuntu-22.04`: the same with `--bundles deb,appimage`.
- Adds `--config updater.conf.json` only when the secrets `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` are set; uploads installers and `.sig` files as artifacts.
- `permissions: contents: read`.

- [x] Failing test `test_the_app_has_one_version` (`tauri.conf.json`, both `Cargo.toml` files)
- [x] Add the workflow; commit `chore: build the companion installers in GitHub Actions`
- [x] The Windows build is first run when the branch is pushed with a pull request. That needs the owner's word. If Windows fails to build or test, stop and report.

### Task 6: Signing key, documents, end to end

- [ ] The owner creates the key (command given in `README.md`), puts the public half in `tauri.conf.json` and the private half and password in the repository's Actions secrets. Not done by Claude.
- [x] `scripts/e2e/check.py`: with a made-up installer and manifest in `app_downloads/` (removed afterwards, never overwriting a real manifest), a Local mailbox offers the Linux download, the file's SHA-256 matches, and `/version` names it
- [x] Docs: `README.md` (releasing: build, `gh run download`, manifest script), both design docs, API contract, phase plan and index
- [x] Full `pytest`, `dev.sh cargo test`, end to end in the `ea-e2e` project
- [x] Commit `docs: describe companion app downloads and updates`
