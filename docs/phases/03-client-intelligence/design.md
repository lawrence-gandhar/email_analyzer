# 03 Client intelligence: design

## Goal
One page per client: how the relationship stands, which way it is moving, and why.

## Already built
- `[x]` Clients list: last heard from, usual gap, both reply times, **Gone quiet**, **Replies slowing**.
  `ledger/silence.py`, `ledger/controller.py`

## To build

### `[ ]` Sentiment over time
Weekly and monthly mean score per client from stored results. **Deteriorating** when the last 28 days average at least
0.3 below the 28 before, with 3 or more emails in each. The date bucketing in `analytics/service.py` moves to a shared
module and is used by both.

### `[ ]` Health score
Pure function `score(facts, as_of)` in `app/health/`, counted on read, no model, so any past date can be scored.

| Dimension | Weight | From |
|---|---|---|
| Sentiment | 25 | mean score of the last 90 days, mapped from -1..1 to 0..100 |
| Responsiveness | 15 | share of our replies within the target time (Settings, default 24 h) |
| Commitment fulfilment | 20 | confirmed against overdue (phase 04) |
| Engagement | 15 | recent message rate against the client's own past |
| Issue resolution | 15 | escalations and questions resolved (phase 04) |

Healthy 80 and over, Needs attention 60 to 79, At risk below 60; thresholds in Settings. A dimension without enough
data is left out and the rest rescaled, and the page says which. Under 15 messages: no score.
**Growth potential** is shown beside the score, not in it.

### `[ ]` Client page
`/insights/clients/{client}` for Management, `/clients/{client}` for Staff (own mailboxes): score with each dimension
and its evidence, trend chart (`ColumnChart`), timeline (`ui_kit` `timeline`) of emails, escalations, promises and
observations, **What we do well** (appreciation) and **Where we fall short** (escalations, unmet needs, concerns),
and leadership feedback.

## What could break, and the guard
The existing Clients list keeps its columns and flags; a score column is added after them.

## Open questions
1. Your table gives growth potential 10% of the score, and the plan also says not to mix it with satisfaction.
   Keep it separate (recommended) or include it?
2. Are "same client" and "same domain" always equal for you, or are there clients with several domains?
