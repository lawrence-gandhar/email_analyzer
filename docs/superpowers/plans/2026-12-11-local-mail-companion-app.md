# Local Mail Companion App (Part 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A desktop app that signs in to the web app, reads the Thunderbird folders the person allows, and sends new mail in batches of at most 10 while it is open.

**Architecture:** `companion_app/core` is a Rust library with no window code (mbox, Thunderbird, state, log, API, sync), tested with `cargo test`. `companion_app/src-tauri` is a thin Tauri 2 shell over it, with plain HTML, CSS and JavaScript in `companion_app/ui`. Everything is built and tested in a Docker image, so nothing is installed on the computer to build it.

**Tech Stack:** Rust (stable), Tauri 2, `mail-parser`, `reqwest` (rustls), `serde`, `sha2`, `keyring`, `tauri-plugin-single-instance`; Docker on Ubuntu 22.04.

**Spec:** [companion_app/docs/design.md](../../../companion_app/docs/design.md), [companion_app/docs/api.md](../../../companion_app/docs/api.md), [phase design](../../phases/11-local-mail-companion/design.md)

## Global Constraints

- At most 10 messages and 10 MiB per batch; `text` and `html` cut to 1,000,000 characters each.
- Inbox folders are sent before Sent folders, oldest first; a position is saved only after its batch is accepted.
- No enabled rule (`accepting` false): send nothing and move no position.
- The first sync, and a changed `rules_version`, go back `history_days` (365) days.
- Mail files are opened read-only. Nothing is read before the person ticks the folder. Drafts, Trash, Junk, Spam, Templates and Unsent Messages are never offered.
- HTTPS only, except `localhost`, `127.0.0.1` and `::1`. The app listens on no port.
- The password is used once and not kept; the refresh token is only in the system keychain; the access token only in memory.
- The local log and the entries sent to the server never hold subjects, senders, text, passwords or tokens.
- Interval 1 to 1440 minutes, default 15. Closing the window quits. One copy runs.
- No background service, no tray icon. Update checks, downloads and the Windows build are Part 4.
- `README.md` is updated in every commit.

All `cargo` commands below run as `companion_app/dev.sh cargo ...` from the project root.

## Review Focus

- A message larger than a batch allows (big HTML): it is sent without its HTML, and the sync does not get stuck. (Task 2)
- Thunderbird is writing or compacting a file during a sync: no half message is sent and nothing is lost. (Task 1, Task 6)
- The server stops part way through a first sync: the next sync resumes after the last accepted batch. (Task 6)
- No keychain on the computer: the app says so and does not write the token to a file. (Task 5)
- A selected folder is renamed or removed: the other folders still sync and the person is told. (Task 6)

---

### Task 1: Build image, core crate and mbox reader

**Files:** Create `companion_app/{Dockerfile.dev, dev.sh, Cargo.toml, .gitignore}`, `companion_app/core/{Cargo.toml, src/lib.rs, src/mbox.rs, tests/mbox.rs}`; modify `README.md`.

**Interfaces — produces:**
- `dev.sh <command...>`: runs the command in the image, project mounted, as the current user, with a cached cargo volume.
- `mbox::Position { offset: u64, size: u64, tail: [u8; 32] }` (serde), `Default` is the start.
- `mbox::open(path: &Path, from: &Position, now: SystemTime) -> io::Result<Reader>`; `Reader: Iterator<Item = io::Result<(Vec<u8>, Position)>>` yields each whole message's bytes and the position after it.

- [ ] **Step 1: Write failing tests** in `core/tests/mbox.rs`, on files made in a temporary folder:
  - `reads_messages_in_order`: three messages, three items, in order.
  - `resumes_after_a_position`: open from the second item's position gives only the third.
  - `skips_deleted`: `X-Mozilla-Status: 0009` is not yielded; `0001` is.
  - `from_line_inside_a_body_is_not_a_boundary`: a body line `From here on` stays in its message.
  - `holds_back_the_last_message_while_the_file_is_fresh`: modified under 60 s before `now`, or not ending in a newline: not yielded, and the position stays before it.
  - `rereads_a_compacted_file`: file rewritten shorter, or with different bytes before `offset`: reading starts at 0.
- [ ] **Step 2:** Run `cargo test -p companion-core --test mbox`. Expected: FAIL, `mbox` not found.
- [ ] **Step 3:** Implement. A boundary is a line starting `From ` followed by a header line. `tail` is the SHA-256 of up to 4096 bytes before `offset`. Read line by line; never load the file.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: read thunderbird mail files in the companion app`.

### Task 2: Messages and batches

**Files:** Create `core/src/message.rs`, `core/tests/message.rs`; modify `lib.rs`.

**Interfaces — produces:**
- `message::Message`: serde fields exactly as the JSON in `api.md` (`folder`, `message_id`, `subject`, `sender`, `to`, `cc`, `date`, `in_reply_to`, `references`, `attachments`, `automated`, `text`, `html`).
- `message::parse(raw: &[u8], folder: Folder) -> Option<Message>`; `enum Folder { Inbox, Sent }`.
- `message::batches(messages) -> Vec<Vec<Message>>`; `message::BATCH_LIMIT = 10`, `MAX_BATCH_BYTES = 10 * 1024 * 1024`, `MAX_TEXT = 1_000_000`.

- [ ] **Step 1: Failing tests:** `parses_headers_and_both_bodies` (encoded-word subject, `quoted-printable` text, date with offset); `names_attachments_without_content`; `makes_an_id_when_missing` (`<sha256 of date, sender and subject@local>`, same input same id); `marks_automated` (`Auto-Submitted` other than `no`, or `Precedence: bulk|list|junk`, or `List-Id`; check against what `application/app/mail_providers` treats as automated and match it); `cuts_long_text`; `batches_hold_ten`; `batches_stay_under_the_size_limit` (serialized body ≤ `MAX_BATCH_BYTES`); `an_oversized_message_loses_its_html`.
- [ ] **Step 2:** `cargo test -p companion-core --test message`. Expected: FAIL.
- [ ] **Step 3:** Implement with `mail-parser`. A message that cannot be parsed returns `None` and is counted as failed by sync.
- [ ] **Step 4:** Same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: turn mail into upload batches`.

### Task 3: Finding Thunderbird accounts and folders

**Files:** Create `core/src/thunderbird.rs`, `core/tests/thunderbird.rs`.

**Interfaces — produces:**
- `thunderbird::Account { name: String, path: PathBuf, folders: Vec<MailFolder> }`, `MailFolder { name: String, path: PathBuf, suggested: Folder }`.
- `thunderbird::roots(home: &Path, appdata: Option<&Path>) -> Vec<PathBuf>`: `%APPDATA%\Thunderbird`, `~/.thunderbird`, `~/snap/thunderbird/common/.thunderbird`, `~/.var/app/org.mozilla.Thunderbird/.thunderbird`.
- `thunderbird::accounts(roots: &[PathBuf]) -> Vec<Account>`.

- [ ] **Step 1: Failing tests:** `finds_accounts_from_prefs` (`directory-rel` with `[ProfD]`, and absolute `directory`); `lists_subfolders` (`Inbox.sbd/Work` is named `Inbox/Work`); `never_offers_drafts_trash_junk` (nor anything under them, any case); `suggests_sent_for_sent_folders`; `ignores_index_files` (`.msf`, `.dat`); `finds_a_snap_profile`.
- [ ] **Step 2:** `cargo test -p companion-core --test thunderbird`. Expected: FAIL.
- [ ] **Step 3:** Implement; only `prefs.js` and folder names are read.
- [ ] **Step 4:** Same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: find thunderbird folders`.

### Task 4: Local state and log

**Files:** Create `core/src/state.rs`, `core/src/applog.rs`, `core/tests/state.rs`.

**Interfaces — produces:**
- `state::State { server: String, mailbox_id: String, mailbox_name: String, folders: Vec<Selected>, interval_minutes: u32, rules_version: String, last_sync: Option<LastSync>, pending: Vec<LogEntry> }`; `Selected { path, kind: Folder, position: Position, seen: BTreeSet<u64> }` (`seen`: 64-bit hashes of sent Message-IDs).
- `state::load(dir: &Path) -> State`, `state::save(dir, &State) -> io::Result<()>` (temporary file, then rename).
- `applog::LogEntry { level, event, detail: BTreeMap<String, Value>, at }`; `applog::record(dir, state: &mut State, entry)`: appends to `companion.log` (1 MiB, 3 files) and to `state.pending` (newest 500 kept).

- [ ] **Step 1: Failing tests:** `state_round_trips`; `a_broken_state_file_starts_fresh_and_is_kept_aside`; `interval_is_clamped_to_1_and_1440`; `log_rotates`; `detail_keeps_numbers_and_codes_only` (same rule as `application/app/companion/log.py` `safe`).
- [ ] **Step 2:** `cargo test -p companion-core --test state`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: keep the companion app's settings and log`.

### Task 5: API client and session

**Files:** Create `core/src/api.rs`, `core/tests/api.rs`; the test server is a small `TcpListener` helper in `core/tests/common/mod.rs`.

**Interfaces — produces:**
- `api::TokenStore { fn load(&self) -> Option<String>; fn save(&self, token: &str) -> Result<(), String>; fn clear(&self); }`
- `api::Client::new(server: &str, store: Box<dyn TokenStore>) -> Result<Client, ApiError>`
- `Client::{login(username, password, device_name), logout(), mailboxes() -> Vec<Mailbox>, config(id) -> Config, send(id, &[Message]) -> Received, finish(id, SyncDone), logs(&[LogEntry])}`
- `enum ApiError { Insecure, Network, SignedOut, Refused { status: u16, message: String }, NoKeychain }`

- [ ] **Step 1: Failing tests:** `refuses_plain_http_except_localhost`; `login_stores_the_refresh_token_and_not_the_password`; `renews_once_on_401_and_saves_the_new_token_before_retrying`; `a_refused_renewal_is_signed_out_and_clears_the_token`; `a_network_failure_keeps_the_token`; `a_failing_store_is_reported_and_keeps_the_session_in_memory`; `reads_the_server_error_shape`.
- [ ] **Step 2:** `cargo test -p companion-core --test api`. Expected: FAIL.
- [ ] **Step 3:** Implement with blocking `reqwest`; sync runs on its own thread.
- [ ] **Step 4:** Same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: sign the companion app in to the server`.

### Task 6: Sync

**Files:** Create `core/src/sync.rs`, `core/tests/sync.rs`.

**Interfaces — consumes** Tasks 1 to 5. **Produces:** `sync::run(client: &Client, state: &mut State, dir: &Path, now: SystemTime) -> Result<Summary, ApiError>`; `Summary { sent, matched, failed, missing_folders: Vec<String> }`.

- [ ] **Step 1: Failing tests:** `sends_inbox_before_sent_in_tens`; `no_rules_sends_nothing_and_keeps_positions`; `second_run_sends_only_new_mail`; `resumes_after_the_last_accepted_batch`; `a_changed_rules_version_sends_the_year_again`; `older_than_history_days_is_not_sent`; `a_compacted_folder_does_not_resend_known_ids`; `a_missing_folder_does_not_stop_the_others`; `finish_and_waiting_logs_are_sent` (logs in groups of 100, removed once accepted).
- [ ] **Step 2:** `cargo test -p companion-core --test sync`. Expected: FAIL.
- [ ] **Step 3:** Implement. Save state after each accepted batch. A changed `rules_version` clears positions and `seen`.
- [ ] **Step 4:** `cargo test -p companion-core`. Expected: all PASS.
- [ ] **Step 5:** Commit `feat: send new mail to the server`.

### Task 7: The window

**Files:** Create `companion_app/src-tauri/{Cargo.toml, build.rs, tauri.conf.json, capabilities/default.json, icons/, src/main.rs}`, `companion_app/ui/{index.html, app.css, app.js}`.

**Interfaces — consumes** `core`. Tauri commands: `status`, `sign_in`, `mailboxes`, `accounts`, `choose` (mailbox and ticked folders), `rules`, `sync_now`, `pause`, `set_interval`, `activity`, `disconnect`.

- Screens as in the design: First run (server, sign-in, mailbox, account, folders with Inbox or Sent), Home, Rules (with **Edit in web app** opening `{server}/mailboxes/{id}/filters` in the browser), Activity, Settings (change folders, disconnect, version).
- Keychain: a `TokenStore` over `keyring`.
- One timer thread; never two syncs at once; Pause stops the timer. Closing the window asks "Syncing will stop. Quit?".
- Use the frontend-design skill for the look. All text from the server or from folder names is set with `textContent`.

- [ ] **Step 1: Failing tests** in `src-tauri` for the logic that is not drawing: `next_sync_is_the_interval_after_the_last`, `paused_has_no_next_sync`, `a_second_sync_now_is_ignored_while_one_runs`.
- [ ] **Step 2:** `cargo test -p companion-app`. Expected: FAIL.
- [ ] **Step 3:** Implement the shell and screens.
- [ ] **Step 4:** `cargo test` then `cargo build -p companion-app`. Expected: PASS, build succeeds.
- [ ] **Step 5:** Commit `feat: add the companion app window`.

### Task 8: Packages, a real run, and documents

**Files:** Modify `companion_app/docs/{design.md, api.md}`, `docs/phases/11-local-mail-companion/plan.md`, `docs/phases/README.md`, `docs/architecture.md`, `README.md`; create `scripts/e2e/make_profile.py`, `companion_app/core/examples/sync_once.rs`.

- [ ] **Step 1:** `companion_app/dev.sh cargo tauri build --bundles deb,appimage`. Expected: one `.deb` and one AppImage under `companion_app/target/release/bundle/`.
- [ ] **Step 2:** `make_profile.py <dir>` writes a made-up profile (prefs.js, Inbox, Sent). `sync_once` signs in with the e2e account and syncs that profile once, with the token held in memory.
- [ ] **Step 3:** In a throwaway Compose project (`COMPOSE_PROJECT_NAME=ea-e2e WEB_PORT=8010`), create a Local mailbox with a rule and run `sync_once`. Expected: the matching mail appears on Results; unmatched mail has no stored text. Remove only that project.
- [ ] **Step 4:** Update the documents: how to build, install and use; Windows and updates still to come; mark Part 2.
- [ ] **Step 5:** Commit `docs: describe the companion app`.
- [ ] **Step 6:** The person installs the `.deb` and tries it on their own profile. Not done by the assistant.
