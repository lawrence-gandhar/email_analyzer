# Phases

The product in [the full project plan](../full_project_plan/project_plan.md), split into phases. Each folder has a
`design.md` (what and why) and a `plan.md` (tasks, in order). What the application already does is written into the
phase it belongs to and marked done.

## Standing rules

1. **Update after every implementation**, in the same commit: mark the finished sections and tasks in that phase's
   `design.md` and `plan.md`, update the tables below and the root `README.md`.
2. **Ask on any issue.** A conflict with existing behaviour, a gap or contradiction, a privacy or data question or a
   failing check: stop, explain it and ask what to do. Each design lists its **Open questions**; ask them before the
   phase starts.
3. **Nothing existing breaks.** Migrations only add. The full tests (`.venv/bin/pytest shared application/tests`) and
   the [end-to-end check](../../README.md#end-to-end-check) pass before a phase is done.
4. **Reuse first.** Move a helper to a shared place before using it a second time. Feature packages stay independent
   (`application/tests/test_independence.py`); they meet only in `wiring.py` and `main.py`.
5. **Honest output.** Too little data reads "not enough", never zero. Counted facts and AI suggestions are labelled apart.
6. **Deletion stays complete.** Every new table holding anything taken from mail is added to `application/app/clearing.py`.

Marks: `[x]` done, `[~]` partly done, `[ ]` to do.

## Status

| Phase | Status | Needs |
|---|---|---|
| [01 Foundations](01-foundations/design.md) | `[x]` done | |
| [02 Richer signals](02-richer-signals/design.md) | `[x]` done | 01 (for cross-mailbox reading) |
| [03 Client intelligence](03-client-intelligence/design.md) | `[x]` done; two score parts wait for 04 | 01, 02 |
| [04 Commitments and delivery](04-commitments-and-delivery/design.md) | `[~]` promises, escalations, reply times done | 01, 02 |
| [05 Opportunities](05-opportunities/design.md) | `[~]` opportunity detection done | 02, 04 (owner) |
| [06 Risk and next best action](06-risk-and-next-action/design.md) | `[ ]` | 03, 04, 05 |
| [07 People and relationships](07-people-and-relationships/design.md) | `[ ]` | 01, 02 |
| [08 Dashboards and briefings](08-dashboards-and-briefings/design.md) | `[~]` Staff tiles and Admin usage done | 03 to 07 |
| [09 AI narratives](09-ai-narratives/design.md) | `[~]` per-email summary done | 02 to 07 |
| [10 Ask your business intelligence](10-ask-business-intelligence/design.md) | `[ ]` | all of the above |

## Where each item of the project plan is built

| Project plan item | Phase | Today |
|---|---|---|
| 1 Sentiment: positive, neutral, negative | 02 | `[x]` |
| 1 Sentiment: mixed | 02 | `[x]` |
| 1 Frustration detection | 02 | `[x]` |
| 1 Appreciation, confidence, trust, executive satisfaction | 02, 03 | `[x]` per email and on the client page |
| 1 Sentiment trends | 03 | `[x]` |
| A Expectation vs delivery | 02, 04 | `[~]` expectations captured |
| B Client voice of business | 09, 10 | `[ ]` |
| C Competitor intelligence | 02, 05 | `[~]` mentions captured |
| D Business capability gaps | 09 | `[ ]` |
| E Relationship dependency risk | 07 | `[ ]` |
| F Knowledge and capability gaps | 09 | `[ ]` |
| G Relationship opportunity graph | 07 | `[ ]` |
| H Silence and engagement decay | 03 (client), 07 (stakeholder) | `[~]` per client done |
| I Management communication effectiveness | 09 | `[ ]` |
| J What-if intelligence | 10 | `[ ]` |
| 2 Upsell, cross-sell, new project, budget, expansion, future, renewal, dormant | 02, 05 | `[~]` |
| 2 Unfulfilled requirements | 02, 04 | `[~]` unanswered questions |
| 2 Opportunity leakage | 05 | `[ ]` |
| 3 Delayed and unanswered replies, repeated follow-ups | 04 | `[~]` reply times |
| 3 Commitment tracking, missed deadlines | 04 | `[~]` |
| 3 Ownership gaps, resolution effectiveness | 04 | `[ ]` |
| 3 Escalation detection | 04 | `[x]` |
| 3 Communication quality | 09 | `[ ]` |
| 4 Client health score | 03 | `[~]` three of five parts until 04 |
| 5 Recommendations, Next Best Action | 06 | `[ ]` |
| 6 Employee and team intelligence, proactive vs reactive | 07 | `[ ]` |
| 7 Communication gaps and root causes | 09 | `[ ]` |
| 8 Leadership, business development, delivery, employee dashboards | 08 | `[~]` |
| 9 Client briefing, meeting prep, follow-up assistant | 09 | `[ ]` |
| 9 Conversation timeline | 03 | `[x]` |
| 9 Win/loss analysis | 05, 09 | `[ ]` |
| 10 Client relationship mapping | 07 | `[ ]` |
| 11 Daily or weekly briefing | 08 | `[ ]` |
| 12A Cross-client intelligence | 09 | `[ ]` |
| 12B Historical relationship intelligence | 02, 03 | `[~]` history of analyses |
| 12C Evidence-based insights | 01 | `[x]` per email; `[ ]` for combined insights |
| 12D Confidence and explainability | 01 | `[~]` |
| 13 Eight modules | all | see Status |
| 14 "What are we missing?" | 06 | `[ ]` |
| 15 KPIs | 08 | `[ ]` |
| Predictive: attrition signals, engagement decay | 03, 06 | `[~]` |
| Predictive: opportunity forecasting | 05 | `[ ]` |
| Ask Your Business Intelligence | 10 | `[ ]` |
