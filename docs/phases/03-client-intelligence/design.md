# 03 Client intelligence: design

## Goal
One page per client: how the relationship stands, which way it is moving, and why.

## Already built
- `[x]` Clients list: last heard from, usual gap, both reply times, **Gone quiet**, **Replies slowing**.
  `ledger/silence.py`, `ledger/controller.py`

## To build

### `[x]` Sentiment over time
Weekly and monthly mean score per client from stored results. **Deteriorating** when the last 28 days average at least
0.3 below the 28 before, with 3 or more emails in each, **or** the last 14 days average at least 0.3 below the 14 before, with 2 or more in each
(so a slide over four weeks shows). The date bucketing in `analytics/service.py` moves to a shared
module and is used by both.

### `[x]` Health score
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

### `[x]` Client page
`/insights/clients/{client}` for Management, `/clients/{client}` for Staff (own mailboxes): score with each dimension
and its evidence, trend chart (`ColumnChart`), timeline (`ui_kit` `timeline`) of emails, escalations, promises and
observations, **What we do well** (appreciation) and **Where we fall short** (escalations, unmet needs, concerns),
and leadership feedback.

Management opens them from a **Client insights** list (`/insights/clients`) with its own menu entry.

## What could break, and the guard
The existing Clients list keeps its columns and flags; a score column is added after them.

## Decided with the owner (2026-12-10)
1. Growth potential stays out of the score. The client page shows the number of open opportunities beside it; a rating
   comes with phase 05.
2. One client is one domain, or one address at a free-mail provider. Grouping domains can come later.
3. Commitment fulfilment and issue resolution are left out until phase 04 (added since). The score uses sentiment, responsiveness and
   engagement rescaled to 100, and the page says the other two are not measured yet.
4. Every view of a client page by Management is written to the audit log, as well as each email opened.
5. Management gets a list of clients across all mailboxes that are not private, with a menu entry.

## How the measured dimensions work
- A score needs 15 or more messages and at least two dimensions with enough data.
- **Sentiment:** 3 or more analyzed emails in the last 90 days.
- **Responsiveness:** 5 or more replies of ours in the last 90 days. Times are calendar time, as on the Clients list.
- **Engagement:** messages in the last 30 days against the monthly average of the 90 days before, at most 100. Needs
  mail that goes back 60 days or more.

6. The 14-day check was added beside the 28-day rule, which alone could not see the four-week example.
