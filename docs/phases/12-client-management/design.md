# 12 Client management: design

Status: `[ ]` to do.

## Why

Today a "client" is only a string worked out from the sender (domain, or the whole address at free-mail
providers). Staff cannot add one, group several addresses under it, stop reading it, or erase it. This adds a client
list each Staff user manages, which overrides the mailbox's filter rules, plus remove / restore / permanent delete.

## Decided with you

- A client belongs to one Staff user and applies to all their mailboxes.
- An active client's mail is always read, even if no rule matches. A deactivated, removed or deleted client's mail is
  never read, even if a rule matches. Everyone else follows the rules as now.
- **Deactivate** keeps data visible and stops reading. **Remove** hides the data and deletes it when the client's
  retention period ends.
- The retention period is one of each client's rules, set in minutes, hours or days.
- After permanent delete only the name and addresses stay, as a blocked list, until the client is added again.
- Removed data moves to a holding table and moves back on restore.
- Restore and reactivate catch up on mail from the off period (up to 12 months, normal AI cost).

## My calls (change any)

- A new client starts at 20 days. The period can be from 1 minute to 365 days.
- The deletion time is fixed when the client is removed. To change it, restore, edit the period and remove again.
- The Remove warning shows the period and the exact deletion time, so a short period is not a surprise.

- The screen is on the existing **Clients** page: Add client (name + one or more emails), edit, Deactivate,
  Reactivate, Remove, Restore, Delete permanently.
- Matching is by exact address only. A colleague at the same company who is not listed is not part of the client.
  An address belongs to one client per user.
- Received mail is judged by its sender. Sent mail is the client's if any To/Cc is theirs; a blocked address wins.
- A registered client appears under its name everywhere, and its existing history is moved under that name.
  Two users who give one company different names see two clients in Management views.
- Times show as `DD/MM/YYYY HH:MM` with the zone, using the time zone on **Settings**. Example:
  "Removed 11/12/2026 14:30 · Permanent delete 31/12/2026 14:30".
- **Delete permanently** is offered on active, deactivated and removed clients, always behind a warning.
- Briefings, AI narratives and saved run logs that mention the client are deleted at once and not restored.
- Cost figures stay unchanged; the audit log keeps who did what, with the client name.
- Removing or restoring waits while one of the user's mailboxes is being analyzed.
- A newly added client is read from now on. Local mailboxes also re-send the last 12 months, as a rule change does
  today, which can bring back results you had deleted by hand there.
- The companion app (Rust) does not change: the server drops blocked mail and stores nothing of it.

## Design

### Data (migration 0033, additions only)
| Table | Holds |
|---|---|
| `client` | owner, name, status `active/inactive/removed/purged`, retention amount and unit, removed_at, purge_at, mailbox bookmarks at the moment it went off |
| `client_email` | client, owner, address; unique per (owner, address) |
| `client_trash` | client, mailbox, table name, the row as JSON |
| `pipeline_result.recipients` | for mail we sent: who it went to, so it can be found when that client is removed |

Sent mail analyzed before this has no recipients. It is found through the mail history; in a mailbox with tracking
off it cannot be, and stays until its results are deleted by hand.

### New package `application/app/clients/`
- `book.py` (pure): for one owner, `name_of(address)` and `verdict(mail)` → `client` / `blocked` / `None`.
- `service.py`, `repository.py`, `models.py`: add, edit (name, emails, retention), deactivate, reactivate; moves history under the client's
  name, and back when an address is taken off.
- `retention.py`: remove, restore, purge, purge_due.
- `controller.py`: pages and actions (Staff, `use_loops` guard), `hx-confirm` warnings as on Results and Staff.

### Gate: every place mail is read
| Place | Change |
|---|---|
| `pipeline/service.py` `_run`, `run_mailbox` | `matches` takes the book into account; no rules is allowed when there is an active client |
| `pipeline/service.py` `analyze_one`, `backfill` | skip blocked mail |
| `ledger/service.py` `_record` | no ledger line for blocked mail; client name from the book (also in `_people`) |
| `wiring.py` `PipelineSources._placed`, `matches` | same book |
| `companion/intake.py` `config`, `receive`, `rules_version` | blocked mail is dropped; client mail counts as matched; the list is part of the version |
| `actions/service.py` refresh, `narratives/service.py` | nothing new for blocked clients |

The gate reaches `intake` and `pipeline` through the protocols they already use (`Mailboxes`, `MailboxSources`).

### Remove, restore, purge
- **Which rows:** ledger lines under the client; analyses of those emails or from those senders (all versions, plus
  our replies in their conversations); open loops; observations; opportunity decisions; actions; uploaded companion
  mail; contacts no remaining message names.
- **Remove:** `purge_at` = now + the client's retention; copy to `client_trash`, delete from live tables, add `cleared_usage` rows (their ids go in the trash).
  Reuse `Clearing`'s `_usage`, `_narratives`, `_briefings`, `_saved_runs`, `_checkpoints` and `RunStore.purge`.
  One transaction.
- **Restore:** only before `purge_at`. Re-insert rows (new ids, same uuids; `companion_message` keeps its id, which
  is its mail number), delete the matching `cleared_usage` rows, then catch up.
- **Catch up** (restore and reactivate): set each mailbox's `last_uid` back to the saved bookmark and reset its
  ledger cursors, as `Clearing._rewind` does. Stored mail is not analyzed twice. Local mailboxes re-send because the
  version changed.
- **Purge:** delete the trash rows, status `purged`. A beat task (`celery_app.py`, `worker.py`, every minute) purges those
  past `purge_at`; restore is refused from that moment even if the task has not run.
- `clearing.py` (Clear all) and `offboarding.py` also delete the matching trash; offboarding deletes the client list.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **Move removed rows to a holding table (chosen)** | No page changes; restore needs care |
| Hide rows with a flag | Easy restore, but every query must skip them |

## Open questions

None.
