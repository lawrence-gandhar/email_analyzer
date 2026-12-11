# Local mail companion: server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Staff member can add a Local mailbox, and mail pushed to the API for it is analyzed automatically.

**Architecture:** A new `application/app/companion/` package holds sessions, batch intake, logging and a `MailProvider` over uploaded rows. It meets other features only in `wiring.py` and `main.py`.

**Tech Stack:** Python 3.12, Litestar, SQLAlchemy, Alembic, Celery, PyJWT (new dependency, `PyJWT>=2.10,<3`).

**Spec:** [design](../../phases/11-local-mail-companion/design.md), [API contract](../../../companion_app/docs/api.md).

## Global Constraints

- Batch of at most 10 messages, body at most 10 MiB.
- Access token 900 seconds; refresh token 30 days, rotated on each use.
- Migrations only add. `.venv/bin/pytest shared application/tests` passes after each task.
- Unmatched mail: no subject, text, HTML or file names stored; nothing stored when `track_loops` is off.
- Logs and audit never hold passwords, tokens, subjects, senders or text.
- Update `README.md` in every commit; mark the phase plan in the same commit.

## Review Focus

- The same batch sent twice (reply lost on the network): second reply counts duplicates, nothing analyzed twice.
- Mail arriving while a run is going: analyzed by a follow-up run, not left until the next sync.
- A message with no date or an unreadable one: stored and analyzed, left out of the client history.
- A rule added after mail was uploaded unmatched: the resent message is accepted and analyzed.
- A Local mailbox deleted or disabled while the app is signed in: 404 or `accepting: false`, nothing stored.

---

### Task 1: Local mailbox type

**Files:**
- Modify: `application/app/mailboxes/service.py`, `mailboxes/controller.py`, `application/app/wiring.py` (`due`), `application/app/mail_providers/base.py` (docstring only)
- Test: `application/tests/mailboxes/test_mailboxes.py`, `test_mailboxes_web.py`

**Interfaces:**
- Produces: `PROTOCOLS = ("imap", "pop3", "local")`, `LOCAL = "local"` in `mailboxes/service.py`. A Local row has `host=""`, `port=0`, `security="none"`, `username=<email address>`.

- [ ] **Step 1: Failing tests.** Adding with `provider_kind="local"`, `name`, `username="me@company.com"` and no host or secret succeeds and never calls the provider; `username="me"` is rejected on `username`; `MailboxSources.due` leaves out Local rows; the list shows "Local" and no Test button; the form hides host, port, security, password and interval for Local.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/mailboxes -v` — new tests FAIL.
- [ ] **Step 3: Implement.** `_validated` branches on `LOCAL`; `add`, `update` and `test` skip the connection check; protocol option label "Local (mail kept on your computer, sent by the companion app)".
- [ ] **Step 4:** Same command — PASS.
- [ ] **Step 5: Commit** `feat: add a local mailbox type`.

### Task 2: Tables

**Files:**
- Create: `application/app/companion/{__init__,models,repository}.py`, `application/migrations/versions/0032_companion.py`
- Modify: `application/app/mailboxes/models.py` (`last_sent_uid`), `application/migrations/env.py`
- Test: `application/tests/test_migrations.py`

**Interfaces:**
- Produces: `CompanionDevice(uuid, owner_username, name, platform, app_version, refresh_hash, session_stamp, expires_at, revoked_at, last_seen_at, last_sync_at)`; `CompanionMessage(id, uuid, mailbox_id, folder, message_id, subject, sender, recipients_to, recipients_cc, in_reply_to, references, attachments, automated, carries_quote, sent_at, text, html, matched)` unique on `(mailbox_id, folder, message_id)`; `CompanionLog(owner_username, device_id, level, event, detail, happened_at, created_at)`; `CompanionRepository(Repository)`. Column helpers as in `mailboxes/models.py`. Lists are stored as JSON text.

- [ ] **Step 1: Failing test:** upgrading to head creates the three tables and the column, and the models match.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/test_migrations.py -v` — FAIL.
- [ ] **Step 3:** Write models and migration (`revision = "0032"`, `down_revision = "0031"`).
- [ ] **Step 4:** PASS. Apply with the `database-migrations` skill.
- [ ] **Step 5: Commit** `feat: add companion app tables`.

### Task 3: Sign-in and sessions

**Files:**
- Create: `application/app/companion/{tokens,sessions,controller}.py`
- Modify: `shared/service_kit/service_kit/app.py` (a `csrf_exclude: list[str]` parameter on `create_web_app`, passed to `CSRFConfig(exclude=...)`; API handlers use `opt={"skip_session": True}`), `application/app/main.py`, `application/pyproject.toml`
- Test: `application/tests/companion/{__init__,test_sessions,test_api_auth}.py`, a test in `shared/service_kit` for `csrf_exclude`

**Interfaces:**
- Produces:
  - `tokens.issue(device_id: str, key: bytes, now: datetime) -> str`; `tokens.read(token: str, key: bytes, now: datetime) -> str | None` (HS256, key = HMAC-SHA256 of `SECRET_KEY` with `b"companion-jwt"`).
  - `CompanionSessions.login(username, password, device_name, platform, app_version) -> Tokens`; `.refresh(refresh_token) -> Tokens`; `.actor(access_token) -> tuple[Actor, CompanionDevice]` (raises `NotSignedIn`); `.revoke(owner: str, device_id: str) -> None`.
  - `Tokens(access_token: str, expires_in: int, refresh_token: str)`. Refresh token is `<device uuid>.<32 random bytes>`; only its SHA-256 is stored.

- [ ] **Step 1: Failing tests:** staff can log in; Admin and a disabled Staff member get 401; the sixth wrong password gets 429; an access token fails after 901 s; `refresh` returns a different refresh token; reusing the old one gets 401 and the new one then fails too; revoke, disabling and a role change each give 401 on the next request; POST without a CSRF token works on `/api/companion/v1/login` and still fails on `/mailboxes`.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/companion -v` — FAIL.
- [ ] **Step 3: Implement.** Login uses `StaffAuthenticator.verify` and the `LoginLimiter` keyed by username as web sign-in does; `actor` uses `authenticator.actor_for(device.session_stamp)`.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: let the companion app sign in`.

### Task 4: Receiving batches

Open question 1 of the design is answered before this task starts.

**Files:**
- Create: `application/app/companion/{intake,schemas}.py`
- Modify: `companion/controller.py`, `application/app/wiring.py` (rules, owned mailbox, enqueue are handed in)
- Test: `application/tests/companion/test_intake.py`

**Interfaces:**
- Consumes: `CompanionSessions.actor`; `filters.rules.matches(email: RawEmail, rules)` handed in by `wiring.py`.
- Produces: `Incoming` (fields of the contract's message); `Intake.receive(mailbox, messages: list[Incoming]) -> Received(accepted: int, matched: int, duplicates: int)`; `Intake.config(mailbox) -> dict`; `rules_version(rules) -> str` (SHA-256 of the enabled rules, sorted).

- [ ] **Step 1: Failing tests:** 11 messages → 413 and nothing stored; same batch twice → `duplicates == 10`; an unmatched message is stored with empty subject, text, HTML and attachments but keeps `carries_quote`; with `track_loops` off it is not stored; no enabled rule → `accepting` false and nothing stored; resending a previously unmatched message that now matches replaces the row with a higher id; another Staff member's mailbox → 404; a batch with a match enqueues one run, a batch without enqueues none; a disabled mailbox gives `accepting` false and stores nothing, and a deleted one gives 404.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/companion/test_intake.py -v` — FAIL.
- [ ] **Step 3: Implement.** Enqueue `jobs.KIND` through the existing `JobQueue`.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: receive mail from the companion app`.

### Task 5: Provider and automatic analysis

**Files:**
- Create: `application/app/companion/provider.py`
- Modify: `application/app/pipeline/service.py` (open the provider through `MailboxSources`; queue a follow-up run; one notification per sync), `application/app/wiring.py`, `application/app/mail_providers/base.py` (`RawEmail.quote: bool | None = None`), `application/app/ledger/service.py` (use `mail.quote` when not `None`), `application/app/clearing.py`, `application/app/offboarding.py`
- Test: `application/tests/companion/test_provider.py`, `test_pipeline.py`

**Interfaces:**
- Produces: `LocalProvider(rows: list[CompanionMessage])` implementing `MailProvider`: `fetch` returns matched inbox rows with `id > (since_uid or 0)`, oldest first, up to `limit`; `list_uids` and `fetch_uids` cover all rows of a folder, with validity `"local"`; `MailboxSources.provider(row) -> MailProvider` (async), used wherever `self._provider(...)` was.

- [ ] **Step 1: Failing tests:** 120 uploaded matched emails are all analyzed over three runs, oldest first; rows added during a run are analyzed by a follow-up run; one notification after `sync/finish`; `sync/finish` queues a run when rows are not yet in the ledger; deleting results rewinds and the next run analyzes them again; deleting the mailbox or the account removes its rows; a message with `date: null` is analyzed.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/companion application/tests/pipeline -v` — new tests FAIL.
- [ ] **Step 3: Implement.** The follow-up run is queued by a hook the pipeline calls after a run, wired in `wiring.py`.
- [ ] **Step 4:** PASS, existing pipeline tests unchanged in what they assert.
- [ ] **Step 5: Commit** `feat: analyze uploaded mail automatically`.

### Task 6: Logging and linked computers

**Files:**
- Create: `application/app/companion/{log,page}.py`, `application/app/templates/companion_panel.html`
- Modify: `companion/controller.py` (`/logs`, `sync/finish`), `mailboxes` templates through `wiring.py`, `main.py`
- Test: `application/tests/companion/{test_log,test_web}.py`

**Interfaces:**
- Produces: `CompanionLogger.record(owner: str, device_id: str, level: str, event: str, detail: dict, at: datetime | None = None)`; `detail` keeps only numbers, booleans and the keys `error`, `version`, `platform`.

- [ ] **Step 1: Failing tests:** login, failed login, each batch, rejected request, server error and uploaded app entries are recorded; a `detail` with `subject` or `password` is stored without them; Staff see only their own entries and the Admin sees all; the Local mailbox page lists linked computers and **Revoke** ends that session; revoking is audited.
- [ ] **Step 2:** `.venv/bin/pytest application/tests/companion -v` — FAIL.
- [ ] **Step 3: Implement.** Server logs go through the existing `configure_logging` logger as well as the table.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: log companion connections and allow revoking them`.

### Task 7: Docs and end-to-end

**Files:** Modify `README.md`, `docs/architecture.md`, `docs/phases/11-local-mail-companion/{design,plan}.md`, `docs/phases/README.md`, `scripts/e2e/check.py`, `application/tests/test_independence.py`.

- [ ] **Step 1:** Extend `check.py`: add a Local mailbox and rule, log in to the API, post one received and one sent message, wait for the result.
- [ ] **Step 2:** Run the end-to-end check as in `README.md` under a separate project name — PASS.
- [ ] **Step 3:** Update the documents and marks; add `companion` to the independence test.
- [ ] **Step 4: Commit** `docs: describe the companion server`.
