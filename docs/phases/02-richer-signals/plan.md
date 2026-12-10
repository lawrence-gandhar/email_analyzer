# 02 Richer signals: plan

Branch `feature/observations`.

## Done
- `[x]` Sentiment, frustration, escalations, questions, opportunities, promises, quote checking

## To do
- `[x]` **0. Ask the open questions** (answered 2026-12-10).
- `[x]` **1. Mixed label.** `SentimentReply`, `_label` combining parts, `promptspec.rules`, `TONES` (move the two
  copies in `pipeline/controller.py` and `analytics/view.py` to one shared module first).
  Tests: `tests/pipeline/test_nodes.py`. Commit `feat: mixed sentiment`.
- `[ ]` **2. Observation extraction.** `Observation` model in `nodes.py`, `_proven` reused, kinds in the locked rules,
  `RULES_VERSION`; teach `scripts/e2e/stub_gateway.py` the field.
  Tests: unproven quote dropped; missing field fine; old stored `signals` still renders. The Admin's service list on Settings goes into the locked rules; unlisted names are marked.
  Commit `feat: observations`.
- `[ ]` **3. Table.** Package, migration, repository, service (record with fingerprint, replace on rerun, not-real);
  add to `FEATURES` in `test_independence.py`. Tests mirror `tests/loops/test_service.py`.
- `[ ]` **4. Wiring and deletion.** Shared placing helper in `wiring.py`; record observations; extend `clearing.py`.
  Tests: no loop from an observation; delete removes them. Commit `feat: store observations`.
- `[ ]` **5. Result page** lists them with highlighted quotes and "Not real" (`pipeline/findings.py`).
- `[ ]` **6. Back-fill**: the 90 day button on the Mailboxes page. Commit `feat: back-fill observations`.
- `[ ]` **7. Docs** and end-to-end check.
