# 04 Commitments and delivery: plan

Branch `feature/commitments`.

## Done
- `[x]` Promise detection, due dates, overdue, queue, closing rules, reply times

## To do
- `[ ]` **0. Ask the open questions.**
- `[ ]` **1. Fulfilment state** (pure, in `loops/`). Tests: every row of the design table.
- `[ ]` **2. Owner:** migration, `LoopService.assign`, queue control, audit. Test: only visible mailboxes.
- `[ ]` **3. Delivery lists** (pure, beside `silence.py`, sharing the reply pairing). Tests: each list, empty folders,
  POP3 with no Sent folder reads "not enough". Commit `feat: unanswered and delayed mail`.
- `[ ]` **4. Resolution state.** Test: a repeat escalation reads "came back".
- `[ ]` **5. Expectation gaps** in `wiring.py`. Tests: your three example rows.
- `[ ]` **6. Delivery pages** for Staff (own) and Management (all), with evidence.
- `[ ]` **7. Plug fulfilment and resolution into the health score** (phase 03).
- `[ ]` **8. Docs** and end-to-end check.
