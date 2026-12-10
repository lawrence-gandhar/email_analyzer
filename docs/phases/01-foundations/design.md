# 01 Foundations: design

## Goal
Keep the working platform, and add what every later phase needs: someone who may see across mailboxes, safely.

## Already built
- `[x]` Sign-in; Admin adds, enables and disables Staff; audit log. `app/accounts/`, `app/auth.py`, `shared/service_kit/`
- `[x]` Admin deletes accounts (one, ticked or all) with everything stored for them; tokens and cost stay counted. `app/offboarding.py`
- `[x]` IMAP and POP3 mailboxes, read-only, secrets sealed, connection test. `app/mailboxes/`, `app/mail_providers/`
- `[x]` Subject and sender rules. `app/filters/`
- `[x]` LangGraph pipeline: one branch per email, isolated failures, long mail in parts, quoted history set aside,
  run now and on a schedule, live run view, notifications. `app/pipeline/`, `app/runs/`, `app/notifications/`
- `[x]` Admin settings and versioned prompts. `app/settings/`, `app/prompts/`, `app/promptspec.py`
- `[x]` Quotes checked against the email and highlighted; model, prompt version, tokens, cost, history, compare.
  `app/pipeline/evidence.py`, `app/pipeline/versions.py`, `app/analytics/`
- `[x]` Deleting results removes everything taken from them. `app/clearing.py`

All paths are under `application/` unless they start with `shared/`.

## To build

### `[x]` Management role
Decided: a separate role sees insights and the supporting emails across all mailboxes; every email opened is audited;
Admin and Staff keep today's access. A Management account is also a Staff account: it keeps its own mailboxes.
- `staff.role`: `staff` (default) or `management`, chosen by the Admin on the Staff page.
- Permission `use_insights`, held by `management` only. The Admin is refused it, as the Admin is refused Staff work
  today, so `RoleChecker` gets a management-only set beside `STAFF_ONLY`.
- `Actor` (`shared/service_kit/service_kit/permissions.py`) gets a defaulted `role` field; other code is unaffected.
- A management account keeps everything Staff may do (`use_mailboxes`, `use_results`, `use_prompts`, `use_loops`).

### `[x]` One place that says which mailboxes a person sees
`app/scope.py`: `own_mailboxes(request)` replaces the same lookup now written in the results, loops, clients,
dashboard and prompts code. `visible_mailboxes(request)` gives Staff their own, and Management their own plus every mailbox not marked
private. Existing pages call `own_mailboxes`, so they behave as before.

**Private mailboxes:** `mailbox.private` (default off), set by the mailbox's owner on the Mailboxes page and audited.
A private mailbox's mail is neither counted nor opened across mailboxes, so combined figures say how many private
mailboxes they leave out. A copy of the same email in a mailbox that is not private is still visible.

**Telling Staff:** the Mailboxes page says that Management can read analyzed mail unless the mailbox is private.

**Counting across mailboxes:** the same email can sit in several mailboxes. Every cross-mailbox count takes each
Message-ID once.

### `[x]` Shared insight shape
`app/insight.py`: `Insight(statement, confidence, reason, observed_at, action, evidence)` and
`Evidence(result_id, message_id, quote, date)`. Every later score, risk and recommendation is shown through it, with one
template, so "why" and "show me the email" work the same everywhere. `confidence` is empty for counted facts.

### `[x]` Evidence view for Management
`/insights/email/{result_id}`: the email with the quotes highlighted, no run, delete or re-analyze buttons. Opening it
writes `insight.email_opened` to the audit log. `app/pipeline/evidence.py` moves to `app/evidence.py` so both pages use it.

## What could break, and the guard
- Staff or Admin gaining access: permission tests for all three roles against every route.
- Existing accounts: the new column defaults to `staff`.
- Moving the helpers: no behaviour change, proven by the existing tests passing unedited except for import paths.

## Decided with the owner (2026-12-10)
1. Staff are told by a notice on the Mailboxes page.
2. Staff may keep a mailbox out of Management's view by marking it private.
3. One account can be both Management and own mailboxes.
4. Management gets menu entries with the first insights page, not in this phase.
5. The evidence view hides the earlier messages an email quoted: it shows only what the sender newly wrote.

## Out of scope
Single sign-on, teams (phase 07), row-level database security.
