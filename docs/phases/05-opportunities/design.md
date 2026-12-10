# 05 Opportunities: design

## Goal
Turn detected interest into a pipeline that cannot be forgotten silently.

## Already built
- `[x]` Requests for price, quote, more work or wider scope become opportunity loops. `promptspec.py`, `wiring.py`
- `[x]` They close when a quote or proposal is sent to that client. `mailrules.carries_quote`

## To build

### `[ ]` `opportunity` table
Package `app/opportunities/`: client, type (new project, upsell, cross-sell, renewal), service, timeline, budget note,
interest, stage (identified, followed up, proposal sent, won, lost), owner, outcome reason, last discussed, and the
loops and observations behind it. Built from opportunity loops and the `service_interest`, `budget`, `timeline`,
`renewal`, `expansion` and `future_initiative` observations. One per client and service.

Stages advance from the ledger (a reply, then a quote); **won** and **lost** are set by hand. Closing an open loop does
not close the opportunity.

### `[ ]` Views
Pipeline with filters; **No owner**; **Leakage** (no follow-up in 14 days, or a proposal unanswered 14 days);
**Renewals** coming up; **Dormant** (gone quiet, with past interest); **Competitors** (who, how often, why);
**Won and lost** with reasons; forecast as counts by stage and expected quarter. No probability is invented.

## What could break, and the guard
The opportunity loop and its closing rule are untouched.

## Open questions
1. What services do you offer? Cross-selling needs the list (recommended: kept in Settings).
2. Days before an untouched opportunity counts as leaked? Recommended 14.
