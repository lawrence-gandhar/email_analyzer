# 04 Commitments and delivery: plan

Branch `feature/commitments`.

## Done
- `[x]` Promise detection, due dates, overdue, queue, closing rules, reply times

## To do
- `[x]` **0. Ask the open questions.**
- `[x]` **1. Fulfilment state** (pure, in `loops/`). Tests: every row of the design table.
- `[x]` **2. Owner:** migration, `LoopService.assign`, queue control, audit. Test: only visible mailboxes.
- `[x]` **3. Delivery lists** (pure, beside `silence.py`, sharing the reply pairing). Tests: each list, empty folders,
  POP3 with no Sent folder reads "not enough". Commit `feat: unanswered and delayed mail`.
- `[x]` **4. Resolution state.** Test: a repeat escalation reads "came back".
- `[x]` **5. Expectation gaps** in `wiring.py`. Tests: your three example rows.
- `[x]` **6. Delivery pages** for Staff (own) and Management (all), with evidence.
- `[x]` **7. Plug fulfilment and resolution into the health score** (phase 03).
- `[x]` **8. Docs** and end-to-end check.
