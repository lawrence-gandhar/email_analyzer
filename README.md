# email_analyzer
AI powered Email Analyzer: an Admin adds Staff; Staff connect mailboxes (IMAP or POP3), choose which
subjects and senders to read, and a LangGraph pipeline reads, sentiment-scores and classifies each
matching email in parallel.

Design: [docs/superpowers/specs/2026-12-09-email-analyzer-portal-design.md](docs/superpowers/specs/2026-12-09-email-analyzer-portal-design.md)
Plan: [docs/superpowers/plans/2026-12-09-email-analyzer-portal.md](docs/superpowers/plans/2026-12-09-email-analyzer-portal.md)

## Setup

```bash
python3 scripts/init_env.py      # creates .env with random secrets; the admin login is inside it
docker compose up --build
```

## Roles

- **Admin**: the login in `.env` (`ADMIN_USERNAME`, `ADMIN_PASSWORD`). Adds Staff, reads the audit log, sets the
  AI gateway, concurrency and categories on **Settings**.
- **Staff**: added by the Admin. Adds mailboxes, chooses which subjects and senders are read (**Rules**), presses
  **Run now** and reads **Results**. Sees only their own data. While a mailbox runs its button shows a disabled
  pause icon; when any run ends (also a scheduled one) it adds a notification to the bell in the top bar.

**Analyze Now** on Results (and **Run now** on Mailboxes) opens a side panel that follows the run live: the pipeline
drawn as boxes (Connect, Fetch, Filter, Skip known, Read, Sentiment, Category, Store), what each is doing, and the
full log. While a run goes its log is in Redis (`run:<id>*`) and is streamed to the panel with server-sent events;
when it ends it is saved in the `pipeline_run` table and deleted from Redis, and the panel then reads the database.
**View pipeline run** on a Results or Mailboxes row reopens it; **Analyze again** on a Results row runs just that
email again (it is fetched from the mail server by its Message-ID).

Upgrading from an earlier version needs `alembic upgrade head` (the `migrate` service does it on `docker compose up`):
migration 0008 adds the `notification` table and 0009 the `pipeline_run` table.

How it works: [docs/architecture.md](docs/architecture.md).

## Test

```bash
uv venv --python 3.12 .venv
.venv/bin/pip install -e shared/ui_kit -e shared/service_kit -e shared/ai_kit -e "application[test]"
.venv/bin/pytest shared application/tests
```

### End-to-end check

Starts the whole stack with a throwaway mail server (GreenMail) and a stub AI gateway, sends three emails, and
checks that Run now produces results (one analyzed, one failed, one skipped by the rule):

```bash
docker compose -f compose.yaml -f compose.test.yaml up -d --build
.venv/bin/python scripts/e2e/check.py
docker compose -f compose.yaml -f compose.test.yaml down -v   # also deletes this project's database volume
```

## Git workflow

See [.claude/skills/git-workflow/SKILL.md](.claude/skills/git-workflow/SKILL.md): linear history, a branch per change, fast-forward merges only.
