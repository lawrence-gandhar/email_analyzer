# Sent Mail Analysis (Part 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sent mail that matches a mailbox's rules gets sentiment, category and summary, for IMAP and Local mailboxes, without changing any client figure.

**Architecture:** A run reads Sent after the inbox through a new `MailProvider.fetch_sent`, with its own bookmark `mailbox.last_sent_uid` (the column exists since 0032). Results are ordinary `pipeline_result` rows with `direction="out"`; everything that measures clients keeps to `"in"`. No migration.

**Tech Stack:** as the application: Litestar, SQLAlchemy, LangGraph, pytest.

**Spec:** [phase design](../../phases/11-local-mail-companion/design.md), "Sent mail must not count as client feeling".

## Global Constraints

- Our own sent mail never changes client sentiment, health score, escalations, observations, opportunities, actions or dashboards.
- Signals (escalations, open loops) and observations are never asked for on sent mail.
- Promises are read only in tracked conversations whose incoming email was analyzed, as today. A sent email in both groups is analyzed once, in one result.
- On sent mail a `from` rule is matched against the recipients (To and Cc); `subject` rules are unchanged.
- At most `FETCH_LIMIT` (50) sent emails a run. A first IMAP run takes the newest 50 of the last 365 days; a Local mailbox starts at the oldest upload.
- A failure reading Sent never fails the inbox run, and moves no Sent bookmark. A mailbox without a Sent folder (POP3, or none on the server) says nothing about it.
- `README.md` is updated in every commit.

Tests run with `.venv/bin/pytest shared application/tests -q -p no:warnings`.

## Review Focus

- A reply to a client with a negative tone: the client's sentiment, health score and dashboards stay as they were. (Task 4)
- A reply already stored with its text but unmatched is sent again after the matching change: it is now analyzed. (Task 2)
- An email we sent to ourselves, present in Inbox and Sent: one result, not two. (Task 3)
- The model fails on a sent email: the failed result is stored and the bookmarks move, as for received mail. (Task 3)
- Deleting a sent result: it is analyzed again at the next run, and received results are not. (Task 4)

---

### Task 1: Match sent mail and read the Sent folder

**Files:** Modify `application/app/filters/rules.py`, `mail_providers/{base,imap,pop3}.py`, `companion/{provider,repository}.py`, `wiring.py`; tests beside the existing ones for each.

**Interfaces — produces:**
- `rules.matches(email, rules, sent: bool = False) -> bool`; `MailboxSources.matches` and `companion.intake.Mailboxes.matches` take the same.
- `MailProvider.fetch_sent(since_uid: int | None, limit: int) -> list[RawEmail]`: oldest first; `[]` when there is no Sent folder.
- `CompanionRepository.matched_after(mailbox_id, number, limit, folder="inbox")`.

- [ ] **Step 1: Failing tests:** `from_rule_matches_recipients_on_sent_mail` (equals, contains, domain; To and Cc; not the sender); `imap_fetch_sent_first_run_takes_the_newest`; `imap_fetch_sent_resumes_after_a_uid`; `imap_without_a_sent_folder_gives_nothing`; `pop3_has_no_sent_mail`; `local_fetch_sent_gives_matched_sent_rows_only_oldest_first`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. IMAP uses `list_uids("sent", today - 365 days)` and `fetch_uids("sent", ..., full=True)`; when `since_uid` is above every number there (folder renumbered), start as a first run.
- [ ] **Step 4:** Run the whole suite. Expected: PASS.
- [ ] **Step 5:** Commit `feat: match and read sent mail`.

### Task 2: Local intake and queueing

**Files:** Modify `companion/intake.py`, `wiring.py` (`local_pending`, `local_follow_up`); `application/tests/companion/test_intake.py`, `test_pipeline.py`.

- `MATCHING = "2"`, so apps send their last year again.
- Intake matches sent mail with `sent=True`. A stored row is also replaced when the new one is matched and the stored one is not.
- `local_pending` is true while matched sent mail waits past `last_sent_uid`; `local_follow_up` also counts a move of `last_sent_uid` as progress.

- [ ] **Step 1: Failing tests:** `sent_mail_to_a_ruled_address_is_matched_and_keeps_its_text`; `a_reply_stored_unmatched_becomes_matched_when_sent_again`; `matched_sent_mail_is_pending_until_read`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite. Expected: PASS.
- [ ] **Step 5:** Commit `feat: keep uploaded sent mail that matches`.

### Task 3: Analyze sent mail

**Files:** Modify `promptspec.py`, `pipeline/{subgraph,service}.py`; `application/tests/pipeline/`.

**Interfaces — produces:**
- `promptspec.SENT_FULL = ("sentiment", "category", "summary")`; `SENT_TASKS` stays `("promises",)`.
- `build_email_subgraph(..., sent: bool = False, tasks: tuple[str, ...] | None = None)`: builds only the boxes named; no result reuse when `sent`.

Order in `_run`: inbox analyzed and stored; ledger sync gives the tracked replies; `fetch_sent` gives the matched ones. By Message-ID, skipping what is stored: matched only → `SENT_FULL`; both → `SENT_FULL + SENT_TASKS`; reply only → `SENT_TASKS`. Then store, and only then move `last_sent_uid`. The run's summary adds ` N sent emails analyzed.`

- [ ] **Step 1: Failing tests:** `matched_sent_mail_gets_sentiment_category_and_summary`; `no_signals_are_asked_of_sent_mail`; `unmatched_sent_mail_is_not_sent_to_the_model`; `a_tracked_reply_that_matches_is_analyzed_once_with_promises`; `a_tracked_reply_that_does_not_match_is_read_for_promises_only`; `mail_to_ourselves_gives_one_result`; `a_sent_folder_failure_keeps_the_inbox_results_and_the_sent_bookmark`; `a_model_failure_on_sent_mail_is_stored_and_moves_the_bookmark`; `an_uploaded_sent_email_is_analyzed_end_to_end` (Local).
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite. Expected: PASS.
- [ ] **Step 5:** Commit `feat: analyze sent mail that matches the rules`.

### Task 4: Keep client figures to received mail

**Files:** Modify `analytics/service.py` (`mix`), `clearing.py` (`_rewind`); tests in `analytics`, `clearing`, `health`, `dashboards`.

`wiring.py`'s client, contact, analyzed-thread and left-out readers already keep to `"in"`; each gets a test so it stays so. The sentiment and category charts count received mail only. Deleting a sent result moves `last_sent_uid` back to before it.

- [ ] **Step 1: Tests:** `sent_mail_is_left_out_of_the_sentiment_and_category_charts` (fails first); `deleting_a_sent_result_has_it_read_again` (fails first); and one guard each for the client facts and health score, contact scores, analyzed threads, left-out count, delivery and loops, each storing a strongly negative `out` result and asserting nothing changed. A guard may pass at once; check it fails with that reader's filter removed.
- [ ] **Step 2:** Run them. Expected: the first two FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite. Expected: PASS.
- [ ] **Step 5:** Commit `fix: keep sent mail out of client figures`.

### Task 5: Results page, documents and end to end

**Files:** Modify `pipeline/{repository,controller}.py`, `templates/results.html`, `scripts/e2e/check.py`, `README.md`, `docs/architecture.md`, `docs/phases/11-local-mail-companion/{design.md,plan.md}`, `docs/phases/README.md`, `companion_app/docs/design.md`.

- Results lists both, with **All**, **Received** and **Sent** (`?show=in|out`, kept across pages), and each sent row marked **Sent**. The **Received** column becomes **Date**. **Analyze again** stays unavailable for sent mail.

- [ ] **Step 1: Failing tests:** `results_list_sent_mail_marked_as_sent`; `results_can_show_received_or_sent_only`; `another_persons_sent_results_are_not_listed`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Extend `check.py`: the GreenMail reply filed in Sent and the Local sent email match a rule and appear under **Sent**.
- [ ] **Step 4:** Run the suite, then the end-to-end check in a throwaway project. Expected: PASS.
- [ ] **Step 5:** Commit `feat: show sent mail on Results`.
