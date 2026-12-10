# 06 Risk and next best action: plan

Branch `feature/next-best-action`.

## To do
- `[x]` **0. Ask the open questions.**
- `[x]` **1. Risk flags** (pure). Tests: each flag, and none on thin data.
- `[x]` **2. Rules** (pure data plus one function). Tests: one per rule.
- `[x]` **3. Action table**, migration, deletion, assign/done/dismiss with audit. Commit `feat: next best action`.
- `[x]` **4. Create actions** after a run and daily (existing Celery beat), reusing `notifications`.
- `[ ]` **5. Actions page** and **What are we missing** tab on the client page.
- `[ ]` **6. Docs** and end-to-end check.
