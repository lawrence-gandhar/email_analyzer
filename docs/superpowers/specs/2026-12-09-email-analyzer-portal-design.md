# Email Analyzer Portal: Design

Reference project (call it REF): `/home/lawrence/Desktop/py_projects/my_project/resume_builder_interview_screener`.
Target repo: `/home/lawrence/Desktop/py_projects/my_project/email_analyzer` (empty apart from `.gitignore` and `README.md`).
Approved 2026-12-09. Implementation plan: `docs/superpowers/plans/2026-12-09-email-analyzer-portal.md`.

## Context and intent
Build an enterprise-grade portal where an Admin creates Staff, Staff connect mailboxes and say which emails to read, and a LangGraph pipeline reads, sentiment-scores and classifies each matching email. The user wants the reuse, the structure and the look of REF, not a new architecture.

## Goals
- Admin and Staff roles. Admin signs in with a seeded username and password and can add Staff.
- Staff add mailbox details and configure subject and from-address filters.
- LangGraph orchestration: a parent graph fans out one parallel branch per email (`Send`), and each branch is a subgraph.
- Single-task nodes only: **read** (subject and body), **sentiment**, **classify**. Sentiment and classify both depend only on the read output, so the subgraph runs them side by side after read.
- IMAP first. Gmail and Microsoft 365 later, with no change outside the provider adapter.
- A `git-workflow` skill modelled on REF's.

## Non-goals
- No app "modules" and no module contract (`module.py`, `installed.py`, registry). Chosen approach A.
- No Gmail or Microsoft 365 adapter, no OAuth in this phase.
- No resume, PDF, vector, chunking, quote or file-storage code from REF's `ai_kit`.
- No test portal or participant sign-in, no academy, learning or interview features.

## Anti-goals
- Mailbox passwords must never be stored in plain text, logged or shown again after saving.
- The reader node must not mark emails as read or delete them (fetch read-only).
- A single failed email must not fail the batch.

## Approaches considered
- **A (chosen):** port the three kits to `shared/`, one flat app with feature packages, provider adapters behind one interface.
- B: A plus REF's module machinery. Rejected: you asked for no modules, and it adds ceremony this app doesn't need.
- C: copy code into one app with no `shared/`. Rejected: loses reuse and the ability to diff against REF.

## Architecture

```
email_analyzer/
  shared/
    service_kit/   ported from REF as-is (auth, audit, crypto, db, migrations, seed, worker, web, health, config, logs, paging, errors)
    ui_kit/        ported from REF as-is (tokens, layout, topbar, card, tile, badge, button, form_section, pagination, toast, ...)
    ai_kit/        ported partially: graph/ (fanout, retry, outcome, failures, isolated, gate, checkpoint, runner),
                   llm/ (gateway, base, replies, live), settings, jobs, errors. Left behind: pdf, vectors, chunking, quotes, files.
  application/
    app/
      main.py, config.py, auth.py, seed.py, celery_app.py, worker.py, checkpoints.py, dashboard.py, templates/
      accounts/        Admin: add/list/disable Staff
      mailboxes/       Staff: add/edit/test/disable mailbox (encrypted secret)
      filters/         Staff: subject and from-address rules per mailbox
      mail_providers/  base.py (MailProvider protocol), imap.py   [gmail.py, m365.py later]
      pipeline/        LangGraph: parent graph, email subgraph, node functions, run service
    migrations/ (alembic), tests/, pyproject.toml, alembic.ini
  scripts/init_env.py   ported from REF (generates .env)
  docs/ (architecture.md, spec)
  .claude/skills/git-workflow/SKILL.md
  Dockerfile, compose.yaml, .env.example, README.md
```

Stack (my call, same as REF): Python 3.12, Litestar, HTMX, Bootstrap, SQLAlchemy and Alembic, Postgres, Redis, Celery, Docker Compose. The system `python3` is 3.10, so development runs in Docker or a 3.12 venv.

### Rules
- `shared/*` never imports `application`. Feature packages may import `shared/*` and `mail_providers`; a test enforces both (mirrors REF's `test_independence.py`).
- Each feature package owns its tables. Cross-package data goes through a small interface, not direct table access.

### Roles
- Admin: seeded from `ADMIN_USERNAME` and `ADMIN_PASSWORD` (`.env`, idempotent seeder, same as REF). Admin can create, list and disable Staff. Admin cannot see Staff mailbox secrets.
- Staff: created by Admin, signs in with their own credentials, sees only their own mailboxes, filters and results.
- Ported pieces to reuse: `service_kit.auth` (service, session, guards, limiter), `permissions.py` (`Actor`, `PermissionChecker`), `audit`. The staff table and staff-login wiring in REF's `application/app/auth.py` and `seed.py` are adapted, not rewritten.

### Mail provider seam
```python
class MailProvider(Protocol):
    def test_connection(self) -> None: ...
    def fetch(self, rules: list[Rule], since: UID | None) -> Iterable[RawEmail]: ...
```
`imap.py` uses `imaplib`/`imap-tools` over SSL, read-only select, server-side SEARCH on subject and from where possible, then local match. Mailbox row: provider kind (`imap`), host, port, security, username, encrypted secret (`service_kit.crypto`, `ENCRYPTION_KEY`), last-seen UID. "Test connection" runs before save. `ALLOWED_DB_HOSTS`-style host allowlist applies to mail hosts to limit SSRF.

### Filters
Per mailbox: a list of rules, each `{field: subject|from, match: contains|equals|domain, value}`. An email is processed if it matches any enabled rule (a mailbox with no rules reads nothing).

### Pipeline (LangGraph)
```
Parent graph (ai_kit.graph, Postgres checkpointer, BatchRunner):
  fetch_emails ──(Send per email, max_concurrency from settings)──▶ email_worker (subgraph) ──▶ collect

Email subgraph (compiled and called from a parent node, own state schema):
  read_email ──▶ ┬─ analyze_sentiment ─┐
                 └─ classify_email  ───┴▶ finish
```
- `read_email`: reads subject and body from the raw message and returns clean text (plain-text preferred, HTML stripped with `nh3`/html-to-text, length capped). One task only.
- `analyze_sentiment`: one LLM call, structured output `{label: positive|neutral|negative, score}`.
- `classify_email`: one LLM call, structured output `{category, confidence}`. The category set is configurable in Settings; the default is `support, sales, billing, spam, other`.
- Each node is wrapped by `ai_kit.graph.isolated` so a failure becomes a per-email outcome with a failure code and retry policy, not a batch failure.
- Results are stored per email (`pipeline_results`: mailbox, message-id, subject, from, sentiment, category, status, failure code). Duplicates are skipped by (mailbox, message-id).
- Triggers: a Staff "Run now" button and a Celery beat schedule per mailbox (interval is a mailbox setting). Runs are Celery jobs (`ai_kit.jobs`).
- Subgraph state is separate from parent state and the interface between them is explicit. Per the LangGraph docs this is the "different state schemas" case: a wrapper parent node maps parent fields to the subgraph input and back.

### UI (reused ui_kit components)
- Sign-in page (service_kit `login.html`).
- Admin: Staff list and "Add staff" form; audit log.
- Staff: Mailboxes (table, add/edit form, connection test, status badge), Filters (rules editor inside a mailbox), Results (table with sentiment and category badges, pagination), Run status (toast and progress card).
- Settings page (ported pattern): LLM gateway URL, key (sealed), model, concurrency, category list.

### Security
Secrets sealed with the cipher; session cookies and login rate limiting from `service_kit`; CSRF on forms as in REF; audit entries for staff creation, mailbox changes and runs; `.env` is git-ignored with `.env.example` committed.

### git-workflow skill
Copy REF's `.claude/skills/git-workflow/SKILL.md` and adapt: keep the linear, fast-forward-only flow, branch naming, commit types and the "act only when asked" table. Change the example branch chain, the repo name, and the "Test" README link to this project's commands. Remove REF-specific wording (`people-profiles`, `interview-management`).

## Delivery order (each is a branch and a commit that works on its own)
1. `chore/scaffold`: repo layout, `pyproject`s, Docker and compose, `.env.example`, `init_env.py`, git-workflow skill.
2. `feature/shared-kits`: port service_kit, ui_kit and the ai_kit subset with their tests; independence test.
3. `feature/accounts`: seeded Admin, login, Admin adds Staff, Staff login, audit.
4. `feature/mailboxes-filters`: IMAP adapter, encrypted mailbox CRUD, connection test, filters.
5. `feature/pipeline`: parent graph, email subgraph, nodes, run service, Celery job and schedule, results page.
6. `docs`: README and architecture doc.

## Left to the builder
Exact table and column names, the IMAP library choice (`imaplib` vs `imap-tools`), prompt wording, the default schedule interval, and the html-to-text approach.

## Open items (my calls, correctable)
- LLM: OpenAI-compatible gateway via the ported client; no specific provider chosen yet.
- Python 3.12 in Docker, as in REF.
- Staff cannot see other Staff's mailboxes or results.

## Verification
- `docker compose up --build`, then sign in with the seeded Admin, add a Staff account, sign in as Staff.
- Add an IMAP mailbox (a local test server such as GreenMail in compose for tests, or a real test account), run the connection test, add a rule, press Run now, and confirm results rows with sentiment and category.
- `pytest` for: ported kit tests, accounts (Admin-only staff creation, Staff cannot reach admin pages), mailbox secret never returned or logged, filter matching, the IMAP adapter against a fake server, the pipeline graph with a fake LLM (fan-out count equals email count, one failing email does not fail the batch, sentiment and classify both run after read), kit independence.
- Confirm no `.env`, keys or passwords are committed (`git diff --cached --stat`).
