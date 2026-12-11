# 13 Pipeline status: design

Status: `[x]` done.

## Context

Asked after a 32-minute run: how are the box counts worked out, why does a failed step raise no alert, and can each
email show whether it is in progress, done, stuck or failed.

### How the counts work now, and what is wrong
Boxes count **emails per step**. `RunTracker` (`runs/tracker.py`) adds one to done or failed each time a step ends;
the "of N" is whatever total the last batch sent.

- **"78 of 28 done"** is a bug. Received mail (50) and sent mail (28) are analyzed as separate batches
  (`pipeline/service.py` `_run`, `_sent`). The second batch overwrites the total with 28 while done keeps
  accumulating: 50 + 28 = 78. Category: 75 done + 3 failed = 78.
- A box whose total is never reached (the email failed at Read, or is gone in a look-back) stays "running" in the
  saved run.

### Why no alert
- A failed step only colours its box. The run still ends as "done"; the panel says "Finished".
- The bell notification is titled "Run finished" and does not name the step. Its text counts received mail only, so
  failed sent mail is not mentioned (a category outside your list gives `model_bad_reply`).

### Why there is no per-email progress
Result rows are written only when a batch has finished, so an email being analyzed has no row.

## Decided with you
- Live rows appear in the Results table, kept in Redis until the result is saved.
- Alerts: banner in the run panel, bell notification, pop-up toast; clicking the notification opens that run's
  pipeline.
- Stuck after 5 minutes without progress.

## Design

### 1. Counts
- Each step event carries a `batch` name (direction + tasks). `Counts` keeps a total per batch and shows the sum:
  "78 of 78 done". Look-back chunks share one batch, so their total is not added twice.
- `finish()` settles boxes still running to done or failed.
- The run's status text also says how many sent emails failed.

### 2. Alerts
- **Banner** (`pipeline_graph.js/.css/.html`): a red strip above the picture, filled as failed events arrive, one line
  per step with the count, the email subjects and the reason in words ("the model gave an unusable answer"). The
  panel's end status reads "Finished with a problem" when any step failed. Works for saved runs too.
- **Bell**: `RunTracker.finish` returns the failed steps; the notification becomes
  "Run finished with problems: <mailbox>" and its text names them ("Category failed for 3 emails").
- **Link**: new column `notification.link` (migration 0034, database-migrations skill), set to `/results?run=<id>`.
  The item in the bell is a link; Results opens that run's panel on load. Old notifications have no link.
- **Toast**: `/notifications/count` (already polled every 30s) also returns a toast, with the same link, for new
  failure notifications. A cookie remembers the last one shown, so each appears once; the first visit shows none.

### 3. Say exactly what failed (log lines and clicking a red box)
Today a failure keeps only a code, and the log says `Failed (model_bad_reply).`

**Capture the cause** (`shared/ai_kit`): `ModelError` gets an optional `detail`; `isolated()` puts the code, detail and
number of tries into the outcome; `_ask_each` adds which part of the email it was.

| Failure | What the log and the details say |
|---|---|
| Category not in your list | the model answered "billing", which is not one of: support, sales, … |
| Reply in the wrong shape | the fields that were missing or invalid (names only) |
| Server error | the HTTP status, for example 500 |
| Rejected key, unknown model | the status and what to check on Settings |
| Timeout, unreachable | after how many seconds; that the model server did not answer |
| Anything unexpected | the error's type name |
| Connect and fetch | the mail server message already given today |

**Log line**, for example:
`Failed: the model answered "billing", which is not one of your categories. Part 2 of 4, after 1 try (model_bad_reply) — Updated Document`.
Each retry also gets its own line with the reason, so a slow step explains itself.

**Click a red box** (also by keyboard): a details panel opens under the picture, one entry per failed email with the
subject, sender, time, reason, cause, part and tries, and a link to open that email. Its log lines are highlighted and
scrolled to. A banner line does the same. This works for saved runs; runs made before this change show the code in
words only.

The cause never contains email text or the server's reply body. The one value taken from the model, a wrong category
name, is cut to 40 characters.

### 4. Per-email status
- `RunStore` gets a third key, `run:{id}:items`: per email its message id, subject, sender, direction, state and time
  of last progress. `delete()` removes it, so clearing and client removal already cover it.
- `_analyze` registers the batch's emails before the graph runs (`pipeline/subgraph.py` passes the email's id with
  each event).
- Results page (`pipeline/controller.py`) gets a first column "Status". Emails of live runs not yet saved appear at
  the top of page 1; a saved email being re-analyzed shows the live icon on its own row. Live rows cannot be ticked
  or deleted; they have "View pipeline run". The page already refreshes every 4s while a run is going.

| State | Icon | Colour | When |
|---|---|---|---|
| Waiting | `la-clock` | grey | queued behind other emails |
| In progress | spinner | blue | a step is working, or steps are done and the result is not saved yet |
| Stuck | `la-snowflake` | light blue | no progress on it for 5 min, or nothing from its run for 5 min (worker died) |
| Done | `la-check-circle` | green | saved result |
| Error | `la-exclamation-circle` | red | a step failed; the tooltip gives the reason |

Each icon has a tooltip and an aria label. New `Status` value in `ui_kit/models.py`, drawn by
`components/table/table.html`. A dead run's rows disappear when its Redis keys expire (24 hours).
