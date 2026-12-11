# Client Management Implementation Plan

> **For agentic workers:** use superpowers:executing-plans, task by task.

**Goal:** Staff manage a list of clients whose addresses override mailbox rules, with deactivate, remove with a
per-client retention period, restore and permanent delete.

**Architecture:** A pure `Book` of one owner's addresses answers every "may this be read, and whose is it". The
`clients` package holds the list; `rekey.py` and `retention.py` at app level touch the other features' tables.

**Tech Stack:** Litestar, SQLAlchemy, Alembic, Celery beat, Jinja + htmx.

**Spec:** [design](../../phases/12-client-management/design.md)

## Global Constraints
- Retention: unit `minutes` | `hours` | `days`, default 20 days, from 1 minute to 365 days.
- Times shown `DD/MM/YYYY HH:MM` plus the zone, in the Settings time zone.
- With no clients, behaviour and the companion `rules_version` are unchanged.
- Feature packages import only themselves and the shared app modules.

## Review Focus
- A name used twice, or an address already on another client: refused with the other client's name.
- An address typed with capitals or as `Ann <ann@x.com>`: stored and matched as `ann@x.com`.
- Remove or restore while a run is going: refused, nothing changes.
- Restore after `purge_at` but before the beat task ran: refused.
- Another Staff user with the same address: their data and reading are untouched.

---

### Task 1: Client list
**Files:** create `app/clientbook.py`, `app/clients/{__init__,models,repository,service}.py`,
`migrations/versions/0033_clients.py`; test `tests/clients/test_book.py`, `test_service.py`; modify
`tests/test_independence.py`, `tests/test_migrations.py`.

**Produces:**
- `Book(names: dict[str, str], active: frozenset[str], blocked: frozenset[str])`, `Book()` empty;
  `.verdict(mail, sent=False) -> "client" | "blocked" | None`; `.reads(mail, matched, sent=False) -> bool`;
  `.client_of(address) -> str`; `.listed() -> list` (empty when there are no clients).
- `Client`, `ClientEmail`, `ClientTrash` models; statuses `active, inactive, removed, purged`.
- `ClientService(repository, audit, rekey)`: `add(owner, name, emails: str, amount: str, unit: str)`,
  `edit(owner, client_id, name, emails, amount, unit)`, `all(owner)`, `get(owner, client_id)`, `book(owner)`.
  `rekey(owner, renamed: dict[str, str], addresses: set[str])` is awaited after add and edit.

- [ ] Tests, fail, implement, pass, commit.

### Task 2: Gate
**Files:** modify `pipeline/service.py`, `ledger/service.py`, `companion/intake.py`, `wiring.py`, `worker.py`,
`main.py`, test fakes; test `tests/clients/test_gate.py`.

**Consumes:** `Book`. **Produces:** `MailboxSources.book(row) -> Book`; `Mailboxes.book(owner) -> Book`;
`LedgerService.sync(..., book=Book())`.

- [ ] Tests: active client read with no rules; blocked client not analyzed, recorded or stored (run, sent run,
  Analyze again, Look back, companion batch); empty book keeps `rules_version`.

### Task 3: History under the name
**Files:** create `app/rekey.py`; test `tests/clients/test_rekey.py`.
**Produces:** `Rekey(sessions)`, awaitable as `rekey(owner, renamed, addresses)`.
- [ ] Tests: add moves ledger, loops, observations, actions, decisions and contacts to the name; taking an address
  off moves it back.

### Task 4: Retention
**Files:** create `app/retention.py`; modify `clearing.py`, `offboarding.py`, `celery_app.py`, `worker.py`,
`pipeline/jobs.py`, `actions/service.py`; test `tests/clients/test_retention.py`.
**Produces:** `Retention(sessions, runs, audit, clock)`: `deactivate, reactivate, remove, restore, purge,
add_again (owner, client_id)`, `purge_due() -> int`; raises `Busy`, `Gone` (restore too late), `LookupError`.
- [ ] Tests: remove then restore gives identical rows and usage; purge keeps name and addresses; due purge in
  minutes, hours and days; restore refused after `purge_at`; bookmarks go back; other user untouched.

### Task 5: Clients page
**Files:** create `clients/controller.py`, templates `client_form.html`, `client_edit_panel.html`; modify
`templates/clients.html`, `ledger/controller.py`, `main.py`, `narratives/controller.py`; test
`tests/clients/test_web.py`.
- [ ] Routes under `/client-list`; each destructive action has a confirm naming the client and deletion time.

### Task 6: Docs and end-to-end
- [ ] README, phase docs marked done, `scripts/e2e/check.py` steps, full test run.
