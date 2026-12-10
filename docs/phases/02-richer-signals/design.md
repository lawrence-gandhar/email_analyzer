# 02 Richer signals: design

## Goal
Capture, once per email, everything later phases count.

## Already built
- `[x]` Sentiment (positive, neutral, negative), score, reason and quotes. `pipeline/nodes.py`
- `[x]` Frustration none, mild or strong, with its quote.
- `[x]` Asks for a manager, threatens to cancel, formal complaint, question, opportunity, and promises in sent replies.
- `[x]` A claim whose quote is not in the email is dropped (`_proven`).

## To build

### `[ ]` Mixed sentiment
A fourth label for mail that clearly praises and complains. A long email with both strong positive and strong negative
parts is also `mixed`. The label column is text, so no migration; badges and charts learn the new label.

### `[ ]` Observations
The existing `signals` call also returns `observations`, each with `kind`, `topic`, `value`, `note`, `quote`,
`confidence`:

| Kind | `value` |
|---|---|
| appreciation, confidence_up, confidence_down, trust_concern, leadership_feedback | |
| competitor | competitor name; `topic` is the service, `note` the reason (price, quality) |
| service_interest | the service or capability wanted |
| budget, timeline, renewal | the amount, period or date as written |
| expectation | what the client expects |
| unmet_requirement, expansion, future_initiative | |

- No extra model call, only a longer reply.
- The kinds are defined in the **locked rules** (`promptspec.rules`), so mailbox prompts already saved still get them.
  `RULES_VERSION` goes up, so the same text is analyzed again rather than reusing an old answer.
- Stored under `signals["observations"]`, **never** in `signals["items"]`: every item becomes an open loop.

### `[ ]` `observation` table
New package `app/observations/`: `mailbox_id`, `result_id`, `message_id`, `client`, `kind`, `topic`, `value`, `note`,
`quote`, `confidence`, `observed_at`, `fingerprint`, `verdict`, `verdict_by`. Same pattern as `open_loop`: a rerun
points the row at the new analysis and keeps a "not real" verdict. Filled from `wiring.PipelineSources.found`; the
client and date lookup now inside `_queue` becomes one helper used by both. Added to `clearing.py`.

Only mailboxes with **Track open loops and clients** on get observations, as the client comes from the ledger.

### `[ ]` Older results
They have no observations and screens say "not analyzed for this". **Analyze again** fills one email.

## What could break, and the guard
- Open loops filling with praise: test that observations create no loop.
- A model that omits the new field: it defaults to empty.
- Cost: more output tokens per email, visible on the usage pages.

## Open questions
1. Back-fill old mail? It means fetching and paying for each again. Recommended: a button for the last 90 days.
2. Is the service list free text (recommended to start) or a list the Admin keeps in Settings?
