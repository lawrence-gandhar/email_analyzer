# Email Analyzer Portal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A portal where an Admin adds Staff, Staff connect IMAP mailboxes and set subject/from filters, and a LangGraph pipeline reads, sentiment-scores and classifies each matching email in parallel.

**Architecture:** Port REF's `service_kit`, `ui_kit` and a subset of `ai_kit` into `shared/`. One flat Litestar app (`application/app`) with feature packages `accounts`, `mailboxes`, `filters`, `mail_providers`, `pipeline`. The parent graph fans out one `Send` per email into a compiled subgraph (`read_email` then `analyze_sentiment` and `classify_email` in parallel).

**Tech Stack:** Python 3.12, Litestar, HTMX, Bootstrap, SQLAlchemy, Alembic, Postgres, Redis, Celery, LangGraph, Docker Compose, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-email-analyzer-portal-design.md`

**REF** = `/home/lawrence/Desktop/py_projects/my_project/resume_builder_interview_screener`. "Port" means copy the file or directory from REF into the same relative place here, then remove resume-specific names (`resume_screener`, `resume-screener`, `Resume`) and fix imports. REF's `shared/*/tests` come with their code; delete tests for code that is not ported.

## Global Constraints

- Python 3.12 in Docker (system `python3` is 3.10; local runs use a 3.12 venv or Docker).
- `shared/*` never imports `application`. Feature packages never import each other's tables; only `mail_providers` and `shared/*` are importable across packages (test enforced).
- No app "module" contract (`module.py`, `installed.py`, registry).
- Do not port REF's `ai_kit` `pdf`, `vectors`, `chunking`, `quotes`, `files`.
- Admin seeded from `ADMIN_USERNAME` / `ADMIN_PASSWORD` in `.env`; seeder is idempotent.
- Mailbox passwords sealed with `service_kit.crypto` (`ENCRYPTION_KEY`, `ENCRYPTION_KEY_ID`); never stored plain, logged, or rendered back.
- IMAP is read-only: `select(readonly=True)`, never set flags, never delete.
- One failing email never fails the batch.
- Default categories: `support, sales, billing, spam, other`. Sentiment labels: `positive, neutral, negative`.
- Git: one branch per task group, commits per the git-workflow skill (Task 1), no `.env`, keys or passwords committed. Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Email with no text part, HTML only, or a huge body: `read_email` returns clean capped text, no crash.
2. Non-UTF-8 or malformed headers (encoded-word subjects, missing `Message-ID`, missing From): parsed without error; missing Message-ID falls back to a hash.
3. Re-running the same mailbox: already-stored `(mailbox, message-id)` emails are skipped, not duplicated.
4. LLM returns invalid JSON or an out-of-set label/category: that email gets a failure outcome, the batch continues.
5. A Staff user requesting another Staff's mailbox, filters or results by id: 404, not data.

---

## File Structure

```
shared/{service_kit,ui_kit,ai_kit}/        ported
scripts/init_env.py                         ported
application/pyproject.toml, alembic.ini, migrations/
application/app/
  main.py config.py auth.py seed.py celery_app.py worker.py checkpoints.py dashboard.py
  accounts/    models.py repository.py service.py controller.py
  mail_providers/ base.py imap.py
  mailboxes/   models.py repository.py service.py controller.py
  filters/     models.py rules.py repository.py controller.py
  pipeline/    models.py state.py nodes.py subgraph.py graph.py service.py jobs.py controller.py
  templates/
application/tests/
.claude/skills/git-workflow/SKILL.md
Dockerfile compose.yaml .env.example README.md docs/architecture.md
```

---

### Task 1: Scaffold and git-workflow skill

**Files:**
- Create: `.claude/skills/git-workflow/SKILL.md`, `Dockerfile`, `compose.yaml`, `.env.example`, `.dockerignore`, `scripts/init_env.py`, `application/pyproject.toml`, `application/tests/test_compose.py`
- Modify: `README.md`, `.gitignore` (ensure `.env`, `.venv`, `backups/`)

**Interfaces:**
- Produces: compose services `postgres, redis, migrate, seeder, web, worker, beat`; env keys `ADMIN_USERNAME, ADMIN_PASSWORD, SECRET_KEY, ENCRYPTION_KEY, ENCRYPTION_KEY_ID, POSTGRES_PASSWORD, REDIS_PASSWORD, COOKIE_SECURE, ENVIRONMENT, WEB_BIND, WEB_PORT, ALLOWED_MAIL_HOSTS, LLM_URL, LLM_KEY, LLM_MODEL`.

- [ ] **Step 1: Branch.** `git switch -c chore/scaffold`.
- [ ] **Step 2: Write `test_compose.py`**: parses `compose.yaml` and asserts the service names above exist, `web` and `worker` use the same image, and `.env.example` contains every env key listed in Interfaces.
- [ ] **Step 3: Run it** (`pytest application/tests/test_compose.py`), expect FAIL (no compose file).
- [ ] **Step 4: Port** `Dockerfile` (drop the weasyprint/Pango apt packages and editorjs assets), `compose.yaml` (rename DB to `email_analyzer`, drop `portal` service and network and the resume/interview/academy volumes, add `beat` running `celery -A app.worker:celery_app beat`), `.env.example`, `.dockerignore`, `scripts/init_env.py` (generate the keys above).
- [ ] **Step 5: Write `application/pyproject.toml`** (name `email-analyzer`, deps `ai-kit, service-kit, nh3, imap-tools`; `test` extra `pytest, aiosqlite`).
- [ ] **Step 6: Port the git-workflow skill** from `REF/.claude/skills/git-workflow/SKILL.md`: keep flow, table, commit types, ff-only rules; replace the example branch chain with `main → chore/scaffold → feature/shared-kits`, point "Test" to this README's Test section, remove REF names.
- [ ] **Step 7: Run test**, expect PASS. Write a README stub with Setup (`python3 scripts/init_env.py`, `docker compose up --build`) and Test sections.
- [ ] **Step 8: Commit** `chore: scaffold project, compose and git-workflow skill`.

---

### Task 2: Port the shared kits

**Files:**
- Create: `shared/service_kit/**`, `shared/ui_kit/**`, `shared/ai_kit/{ai_kit/graph/*,ai_kit/llm/*,ai_kit/{settings,jobs,errors,__init__}.py,tests/*}`, `application/tests/test_independence.py`

**Interfaces:**
- Produces: the importable packages `service_kit`, `ui_kit`, `ai_kit`. `ai_kit.graph.fanout.dispatch(worker: str, items: Sequence[dict]) -> list[Send]` and `run_config(thread_id: str, max_concurrency: int) -> dict` (already in REF).

- [ ] **Step 1: Branch** `feature/shared-kits` from the merged scaffold.
- [ ] **Step 2: Write `test_independence.py`**: walks `shared/**/*.py` and asserts none contains `import app` / `from app`; walks `application/app/<pkg>` and asserts feature packages (`accounts, mailboxes, filters, pipeline`) import only `shared`, stdlib, third-party, themselves and `mail_providers` (use `ast`). Mirrors REF `shared/ai_kit/tests/test_independence.py`.
- [ ] **Step 3: Copy** the directories listed (no `*.egg-info`, `.pytest_cache`, `__pycache__`). In `ai_kit/__init__.py` remove exports of dropped modules; in `ai_kit/settings.py` replace the resume/embedding fields with `llm_url, llm_key, llm_model, max_concurrency, categories` (keep the REF sealing pattern for the key).
- [ ] **Step 4: Install editable** (`pip install -e shared/ui_kit -e shared/service_kit -e shared/ai_kit`) and run `pytest shared` and `pytest application/tests/test_independence.py`. Expect all PASS; fix leftover imports of dropped modules until green. Delete tests that only cover dropped code (`test_files, test_chunking, test_quotes`, any vector or PDF tests).
- [ ] **Step 5: Commit** `feat: port service, ui and ai kits from the resume screener`.

---

### Task 3: App skeleton, Admin seed, login, Staff management

**Files:**
- Create: `application/app/{main,config,auth,seed,dashboard}.py`, `application/app/accounts/{models,repository,service,controller}.py`, `application/app/templates/{dashboard,staff_list,staff_form}.html`, `application/alembic.ini`, `application/migrations/**`, `application/tests/{conftest.py,test_seed.py,test_staff_auth.py,test_accounts.py}`
- Adapt from REF: `application/app/{main,config,auth,seed}.py`, `conftest.py`, `test_staff_auth.py`, `test_web_app.py`

**Interfaces:**
- Produces:
  - `accounts.models.Staff(id, username, display_name, password_hash, is_active, created_at)`.
  - `accounts.service.add_staff(session, *, actor: Actor, username: str, display_name: str, password: str) -> Staff`; raises `PermissionError` unless `actor.is_admin`, `ValueError` on duplicate or weak username/password (min length 12).
  - `accounts.service.set_active(session, *, actor, staff_id: int, active: bool) -> None`.
  - `auth.current_actor(request) -> Actor`; `auth.require_staff` and `auth.require_admin` FastAPI dependencies. Staff `Actor` has `staff=True`, `name=username`.
  - Routes: `GET/POST /staff` (Admin), `GET /` dashboard.

- [ ] **Step 1: Branch** `feature/accounts`.
- [ ] **Step 2: Write tests.**
  - `test_seed.py::test_seed_creates_admin_once`: run seeder twice with env admin; exactly one admin, password verifies, plain password not in DB.
  - `test_accounts.py::test_admin_adds_staff`: staff row exists with hashed password.
  - `test_accounts.py::test_staff_cannot_add_staff`: `PermissionError`.
  - `test_accounts.py::test_duplicate_username_rejected`.
  - `test_staff_auth.py::test_staff_cannot_open_staff_admin_page`: Staff session `GET /staff` → 403.
  - `test_staff_auth.py::test_disabled_staff_cannot_login`.
  - `test_staff_auth.py::test_login_rate_limited`: 6 bad attempts → 429 (use the ported limiter's REF threshold).
- [ ] **Step 3: Run**, expect FAIL.
- [ ] **Step 4: Implement** with the ported `service_kit.auth`, `permissions.Actor`, `audit`, `seed.run_seeders`. Alembic revision `0001_accounts` creating `staff`, plus the audit and session tables the kits need (copy REF's migration for those). Audit events: `staff.added`, `staff.disabled`, `staff.enabled`. UI uses `ui_kit` layout, topbar, `Table`, `form_section`, toast; menu: Admin sees *Staff, Audit*; Staff sees *Mailboxes, Results* (links added in later tasks).
- [ ] **Step 5: Run** `pytest application/tests`, expect PASS. Then `docker compose up --build`, sign in as the seeded Admin, add a Staff account, sign in as Staff.
- [ ] **Step 6: Commit** `feat: admin login and staff management`.

---

### Task 4: IMAP provider adapter

**Files:**
- Create: `application/app/mail_providers/{__init__,base,imap}.py`, `application/tests/mail_providers/{test_imap.py,fake_imap.py}`

**Interfaces:**
- Produces (`base.py`):
  ```python
  @dataclass(frozen=True)
  class Connection: host: str; port: int; security: Literal["ssl","starttls","none"]; username: str; secret: str
  @dataclass(frozen=True)
  class RawEmail: uid: int; message_id: str; subject: str; sender: str; date: datetime | None; text: str | None; html: str | None
  class MailProvider(Protocol):
      def test_connection(self) -> None: ...                      # raises ProviderError
      def fetch(self, since_uid: int | None, limit: int) -> list[RawEmail]: ...
  class ProviderError(Exception): ...
  def build_provider(kind: str, conn: Connection) -> MailProvider   # kind "imap" only; others raise ProviderError
  ```
  `imap.ImapProvider(conn)`. `fetch` returns the newest-first-limited, oldest-first-ordered emails with UID greater than `since_uid`. Rule filtering is not done here (Task 6).

- [ ] **Step 1: Branch** `feature/mailboxes-filters` (Tasks 4–6 share it, one commit each).
- [ ] **Step 2: Write tests** against `fake_imap.py` (an in-process fake of the `imap_tools` `MailBox` used via monkeypatch, with canned messages):
  - `test_test_connection_ok` and `test_test_connection_bad_login_raises_provider_error`.
  - `test_fetch_returns_only_uids_above_since`.
  - `test_fetch_is_read_only`: the fake records `select(readonly=...)` and any flag or delete call; asserts readonly and no mutations.
  - `test_encoded_subject_decoded` (`=?utf-8?b?...?=` → text).
  - `test_missing_message_id_uses_hash` (stable across two fetches).
  - `test_html_only_message_has_html_and_no_text`.
  - `test_unknown_kind_raises` for `build_provider("gmail", ...)`.
- [ ] **Step 3: Run**, expect FAIL.
- [ ] **Step 4: Implement `ImapProvider`** with `imap_tools`; `mark_seen=False`, `bulk=False`, 10 s timeout (`DB_CONNECT_TIMEOUT` pattern). Wrap every library error in `ProviderError` without including the secret in the message.
- [ ] **Step 5: Run** `pytest application/tests/mail_providers`, expect PASS.
- [ ] **Step 6: Commit** `feat: add IMAP mail provider adapter`.

---

### Task 5: Mailboxes (encrypted, Staff-owned)

**Files:**
- Create: `application/app/mailboxes/{models,repository,service,controller}.py`, `application/app/templates/{mailbox_list,mailbox_form}.html`, migration `0002_mailboxes`, `application/tests/mailboxes/test_mailboxes.py`

**Interfaces:**
- Consumes: `build_provider`, `Connection`, `ProviderError` (Task 4); `service_kit.crypto` seal/open; `auth.require_staff`.
- Produces:
  - `Mailbox(id, owner_staff_id, name, provider_kind, host, port, security, username, secret_sealed, interval_minutes, is_active, last_uid, last_status, last_run_at)`.
  - `service.add_mailbox(session, *, actor, name, host, port, security, username, secret, interval_minutes=15) -> Mailbox` (tests the connection first; raises `ProviderError` on failure and saves nothing).
  - `service.get_for_staff(session, actor, mailbox_id) -> Mailbox` (raises `LookupError` if not owned).
  - `service.open_secret(mailbox) -> str` (used only by the pipeline job).
  - Routes `GET/POST /mailboxes`, `POST /mailboxes/{id}/test`, `POST /mailboxes/{id}/disable`.

- [ ] **Step 2: Write tests** (provider monkeypatched):
  - `test_secret_is_sealed_in_db` (raw column ≠ plain, `open_secret` round-trips).
  - `test_secret_never_rendered`: GET edit page and list page bodies do not contain the secret.
  - `test_secret_not_in_logs` (caplog).
  - `test_failed_connection_saves_nothing`.
  - `test_host_not_in_allowlist_rejected` (`ALLOWED_MAIL_HOSTS`; empty means any public host; private/loopback addresses rejected unless listed).
  - `test_staff_cannot_read_other_staffs_mailbox`: route returns 404.
  - `test_admin_cannot_open_mailbox_pages`: 403.
  - Audit: `mailbox.added`, `mailbox.disabled` recorded.
- [ ] **Step 3: Run**, expect FAIL. **Step 4: Implement**; editing with an empty secret field keeps the stored secret.
- [ ] **Step 5: Run** `pytest application/tests/mailboxes`, expect PASS.
- [ ] **Step 6: Commit** `feat: staff-owned encrypted mailboxes`.

---

### Task 6: Filters

**Files:**
- Create: `application/app/filters/{models,rules,repository,controller}.py`, `application/app/templates/filter_rules.html`, migration `0003_filters`, `application/tests/filters/{test_rules.py,test_filters_web.py}`

**Interfaces:**
- Consumes: `get_for_staff` (Task 5), `RawEmail` (Task 4).
- Produces:
  - `FilterRule(id, mailbox_id, field: Literal["subject","from"], match: Literal["contains","equals","domain"], value: str, is_enabled: bool)`.
  - `rules.matches(email: RawEmail, rules: Sequence[FilterRule]) -> bool`: true if any enabled rule matches; no enabled rules → false. Case-insensitive; `domain` compares the part after `@` of the parsed address (display-name form `"A <a@b.com>"` handled); `domain` is only valid for `from`.
  - `repository.enabled_rules(session, mailbox_id) -> list[FilterRule]`.
  - Routes `GET/POST /mailboxes/{id}/filters`, `POST /mailboxes/{id}/filters/{rule_id}/delete`.

- [ ] **Step 2: Write tests** in `test_rules.py`: contains on subject (case-insensitive), equals, domain on `"Bob <bob@Acme.com>"` with `acme.com`, `domain` with field `subject` rejected at creation, no rules → False, disabled rule ignored, any-of semantics. `test_filters_web.py`: Staff adds and deletes a rule; another Staff's mailbox id → 404.
- [ ] **Step 3: Run**, expect FAIL. **Step 4: Implement** (pure function for `matches`; empty `value` rejected).
- [ ] **Step 5: Run** `pytest application/tests/filters`, expect PASS.
- [ ] **Step 6: Commit** `feat: per-mailbox subject and sender filters`.

---

### Task 7: Pipeline nodes and email subgraph

**Files:**
- Create: `application/app/pipeline/{state,nodes,subgraph}.py`, `application/tests/pipeline/{test_nodes.py,test_subgraph.py,fakes.py}`

**Interfaces:**
- Consumes: `ai_kit.llm` chat client (Protocol in `ai_kit/llm/base.py`; read it first and call its JSON-reply helper from `replies.py`), `ai_kit.graph.isolated` step wrapper (read its signature in the port), `RawEmail`.
- Produces (`state.py`):
  ```python
  class EmailState(TypedDict, total=False):
      raw: dict            # RawEmail as dict
      subject: str; body: str          # set by read_email
      sentiment: dict      # {"label": str, "score": float}
      category: dict       # {"category": str, "confidence": float}
      failure: str | None
  ```
  `nodes.py`: `read_email(state) -> dict` (returns `{"subject","body"}`), `make_analyze_sentiment(llm) -> Callable[[EmailState], dict]`, `make_classify_email(llm, categories: Sequence[str]) -> Callable[[EmailState], dict]`. Each does exactly one task. `subgraph.build_email_subgraph(llm, categories) -> CompiledStateGraph` with edges `START→read_email`, `read_email→analyze_sentiment`, `read_email→classify_email`, both `→END`.

- [ ] **Step 2: Write tests** (a `FakeLLM` returning canned JSON, configurable to fail):
  - `test_read_email_prefers_plain_text`; `test_read_email_strips_html_when_no_text`; `test_read_email_caps_body_at_8000_chars`; `test_read_email_empty_body_ok` (Review Focus 1).
  - `test_sentiment_parses_label_and_score`; `test_sentiment_rejects_unknown_label` raises the kit's failure type (Review Focus 4).
  - `test_classify_rejects_category_outside_set`.
  - `test_subgraph_runs_both_branches`: invoke with a raw email, assert `sentiment` and `category` both set and the fake LLM was called exactly twice.
  - `test_nodes_have_single_responsibility`: `read_email` never calls the LLM (fake asserts zero calls).
  - `test_subgraph_edges`: `subgraph.get_graph()` has the edges above.
- [ ] **Step 3: Run**, expect FAIL. **Step 4: Implement.** Plain text preferred, else `nh3.clean(html, tags=set())` plus whitespace collapse. Prompts ask for JSON only; the validators raise on label/category outside the sets.
- [ ] **Step 5: Run** `pytest application/tests/pipeline`, expect PASS.
- [ ] **Step 6: Commit** (on `feature/pipeline`) `feat: email read, sentiment and classify subgraph`.

---

### Task 8: Parent graph, run service, job, results

**Files:**
- Create: `application/app/pipeline/{models,graph,service,jobs,controller}.py`, `application/app/{celery_app,worker,checkpoints}.py`, `application/app/templates/{results,run_status}.html`, migration `0004_pipeline_results`, `application/tests/pipeline/{test_graph.py,test_service.py,test_results_web.py}`
- Adapt from REF: `celery_app.py`, `worker.py`, `checkpoints.py`

**Interfaces:**
- Consumes: Tasks 4–7; `ai_kit.graph.{fanout.dispatch, runner.BatchRunner, checkpoint, outcome, retry}`; `ai_kit.jobs`.
- Produces:
  - `PipelineResult(id, mailbox_id, message_id, subject, sender, received_at, sentiment_label, sentiment_score, category, confidence, status: "done"|"failed", failure_code, created_at)`, unique `(mailbox_id, message_id)`.
  - `graph.build_parent_graph(email_subgraph, fetch: Callable[[], list[dict]]) -> CompiledStateGraph`: node `fetch_emails` → conditional edge returning `dispatch("email_worker", items)` → `email_worker` (wrapper node mapping `{"raw": item}` in and `{"results": [outcome]}` out, using a reducer that concatenates) → `collect`.
  - `service.run_mailbox(session, mailbox_id: int, *, llm, provider_factory=build_provider) -> RunSummary(fetched: int, matched: int, done: int, failed: int, skipped: int)`: fetch after `last_uid`, filter with `matches`, drop already-stored message ids, run the graph, store results, advance `last_uid` to the highest fetched UID, set `last_status`.
  - Job kind `pipeline.run_mailbox` (payload `{"mailbox_id": int}`); beat task `pipeline.schedule_due` enqueues mailboxes where `now - last_run_at >= interval_minutes` and `is_active`.
  - Routes `POST /mailboxes/{id}/run` (Run now → enqueue, toast), `GET /results` (own mailboxes only, paginated, sentiment and category badges), `GET /mailboxes/{id}/run-status`.

- [ ] **Step 1: Write tests.**
  - `test_graph.py::test_fanout_one_worker_per_email`: 5 raw emails → 5 subgraph invocations, 5 outcomes (count via fake LLM calls = 10).
  - `test_graph.py::test_zero_emails_ok`: no workers, empty results.
  - `test_graph.py::test_one_failing_email_does_not_fail_batch`: FakeLLM raises for one subject → 4 done, 1 failed with a failure code.
  - `test_graph.py::test_max_concurrency_applied`: `run_config` value reaches the invocation.
  - `test_service.py::test_only_matching_emails_processed`; `test_rerun_skips_existing_message_ids` (second run `skipped == matched`, row count unchanged — Review Focus 3); `test_last_uid_advances`; `test_provider_error_sets_last_status_and_raises_nothing_into_job`; `test_no_rules_reads_nothing`.
  - `test_results_web.py::test_results_scoped_to_owner` (Staff A never sees Staff B's rows; direct id access → 404 — Review Focus 5); `test_run_now_enqueues_job`.
- [ ] **Step 2: Run**, expect FAIL. **Step 3: Implement** with `BatchRunner` and the Postgres checkpointer (`thread_id = f"mailbox-{id}-{run_uuid}"`); each email node wrapped with the kit's isolating wrapper so exceptions become per-email outcomes; `max_concurrency` from settings. Port the Celery app/worker wiring and `checkpoints.py`; register the job and the beat schedule (every minute `schedule_due`).
- [ ] **Step 4: Run** `pytest application/tests`, expect all PASS.
- [ ] **Step 5: End-to-end check.** Add a GreenMail service to a `compose.test.yaml` (not the main compose), seed 3 emails (one matching a rule, one failing LLM via a stub gateway) and confirm via Run now that results rows appear with sentiment and category. Record the commands in the README Test section.
- [ ] **Step 6: Commit** `feat: parallel email pipeline with results page`.

---

### Task 9: Settings page and docs

**Files:**
- Create: `application/app/settings.py` (page and loader), `application/app/templates/settings.html`, `application/tests/test_settings.py`, `docs/architecture.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: `ai_kit.settings` (Task 2). Produces: Admin-only page `GET/POST /settings` for `llm_url, llm_key (sealed, write-only), llm_model, max_concurrency, categories`; `settings.load_live(session) -> AiSettings` used by the job, falling back to `.env` values when no saved settings exist.

- [ ] **Step 1: Write tests**: key sealed and never rendered; Staff → 403; saved categories reach `build_email_subgraph`; empty categories rejected.
- [ ] **Step 2: Run** (FAIL), **implement**, **run** (PASS).
- [ ] **Step 3: Docs.** `docs/architecture.md` (diagram, rules, provider seam, how to add `gmail.py` / `m365.py`); README (setup, roles, tests, git workflow pointer).
- [ ] **Step 4: Full check**: `pytest shared application/tests` all PASS; `git diff --cached --stat` shows no `.env` or keys.
- [ ] **Step 5: Commit** `docs: settings page, architecture and README`.

---

## Self-Review

- **Spec coverage:** Admin seed and add Staff (T3); Staff mailboxes (T5) and filters (T6); IMAP seam (T4); read, sentiment, classify as single-task nodes (T7); parallel `Send` into subgraphs (T7, T8); LangGraph state and checkpointing (T8); UI kit reuse (T3, T5, T8); git-workflow skill (T1); ported kits and independence rule (T2); settings and LLM config (T9); security anti-goals (T4 read-only, T5 secret tests, T8 batch isolation).
- **Open verification for the executor:** the exact names of `ai_kit.graph.isolated` and `BatchRunner` signatures and the `service_kit.auth` login and limiter thresholds come from REF and are read at port time (Tasks 2, 7, 8); tests above pin behaviour, not those names.
- **Proportion:** the plan lists signatures, tests and values; bodies are left to the implementer.
