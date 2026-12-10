# 01 Foundations: plan

Branch `feature/management-role`. Use the database-migrations and git-workflow skills.

## Done
- `[x]` Platform: sign-in, Staff, mailboxes, rules, pipeline, prompts, usage, deletion (see [design](design.md))

## To do
- `[x]` **0. Ask the open questions** in the design (answered 2026-12-10).

- `[x]` **1. One mailbox lookup.** Create `app/scope.py`; add `scope` to `ALLOWED_APP_IMPORTS` in
  `tests/test_independence.py`; use `own_mailboxes` in `pipeline/controller.py`, `loops/controller.py`,
  `ledger/controller.py`, `dashboard.py`, `prompts/controller.py`.
  Test first: Staff see only their own. Done when all tests pass. Commit `refactor: one lookup for own mailboxes`.

- `[x]` **2. Move evidence highlighting** to `app/evidence.py`; update imports and `tests/pipeline/test_evidence.py`.
  Commit `refactor: share email highlighting`.

- `[x]` **3. Role.** Migration (next revision, `0017` today) adding `staff.role` default `staff`; `Staff.role`;
  `Actor.role`; set it in `accounts/authenticator.py`; role field on the Staff form and table;
  `StaffService.add(..., role)` and `set_role`; audit `staff.role_changed` in `product.py`.
  Tests first: default role, Admin changes it, a changed role ends the old session (new `session_stamp`).
  Commit `feat: Management role`.

- `[x]` **4. Permissions and menu.** `use_insights` and a management-only set in `auth.py`; management navigation in
  `product.py` and `service_kit/web.py`. Tests first: a table of role by route (200 or refused) covering every
  existing page. Commit `feat: only Management sees insights`.
  The menu entry moved to the first phase that adds an insights page (decided 2026-12-10): there is nothing to link to yet.

- `[x]` **5. Visible mailboxes** in `scope.py`, with each Message-ID counted once.
  Migration adding `mailbox.private` (default off); the owner switches it on the Mailboxes page, audited, beside the
  notice that Management can read analyzed mail.
  Tests first: Management sees two owners' mail; a private mailbox of another owner is left out; only the owner can
  switch it; a shared Message-ID counts once. Commit `feat: cross-mailbox scope`.

- `[x]` **6. Insight shape and evidence view.** `app/insight.py`, one template, `app/insights/` package with
  `/insights/email/{result_id}`; reader for the email in `wiring.py`; audit on open.
  Tests first: audit row written; Staff and Admin refused; unknown id is 404; no action buttons.
  Commit `feat: audited evidence view`.

- `[x]` **7. Docs.** Mark this phase, update `docs/architecture.md`, both READMEs; run the end-to-end check.
