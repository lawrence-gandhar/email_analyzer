# 03 Client intelligence: plan

Branch `feature/client-health`.

## Done
- `[x]` Silence, reply times and their flags

## To do
- `[x]` **0. Ask the open questions** (answered 2026-12-10).
- `[ ]` **1. Share date bucketing** from `analytics/service.py`. Existing analytics tests stay green.
- `[ ]` **2. Client facts reader** in `wiring.py`: results, ledger, loops, observations for a client over a list of
  mailboxes, each Message-ID once. Test: scope and de-duplication.
- `[ ]` **3. Sentiment trend** (pure). Tests: your four-week deployment example reads as deteriorating; thin data does not.
- `[ ]` **4. Health score** (pure). Tests: each dimension, rescaling, thresholds, too little data.
  Commit `feat: client health score`.
- `[ ]` **5. Settings:** reply target and thresholds, following `settings/service.py` `FIELDS`.
- `[ ]` **6. Client page and timeline** for both roles, using the phase 01 insight template. Tests: another Staff
  member's client is 404; evidence links obey the role. Commit `feat: client page`.
- `[ ]` **7. Score column** on the Clients list, and **Management's client list** with its menu entry; each client page
  view is audited.
- `[ ]` **8. Docs** and end-to-end check.
