# Architecture

## Shape

```
shared/                      ported from the resume screener; never import the application
  service_kit/               auth, audit, crypto (AES-GCM), db, repository, web helpers, worker, health
  ui_kit/                    Jinja components and the Table/Field/Badge/Action models
  ai_kit/                    LangGraph helpers (fan-out, isolated steps, outcomes, checkpointer), LLM gateway client
application/app/
  accounts/   Admin adds Staff and gives the Management role; Staff sign in
  mailboxes/  Staff add mailboxes (secret sealed), connection test
  filters/    Staff choose which subjects and senders are read
  pipeline/   LangGraph graphs, run service, queued job, results pages
  settings/   Admin: gateway address and key, concurrency, categories
  ledger/     who wrote to whom and when, from Inbox and Sent headers; no subjects or text. silence.py
              counts quiet clients and reply times for the Clients page
  loops/      what is waiting (escalations, questions, promises, opportunities), ranked by counting
  observations/  what each email tells about the client (praise, competitors, budget and so on), with "not real"
  insights/   the audited view of one email behind an insight, for Management
  health/     client health score, sentiment trend and the client pages; counted from facts `wiring.py` reads
  actions/    early warnings and the eight next-best-action rules (pure), the stored actions and their pages
  contacts/   the people at a client and dependency risk (pure), the roles set by hand
  team/       communication figures (pure) and their pages
  companion/  the companion app's API: JWT sessions, batch intake, the Local mail provider and its log
  mail_providers/   the provider seam (base.py, imap.py, pop3.py)
  mailrules.py      client, direction, automated mail and quote rules, shared
  scope.py          which mailboxes a page is about: own, or all visible to Management
  insight.py        the one shape of a score, risk or recommendation, with its supporting quotes
  evidence.py       finds the AI's quotes in an email so a page can highlight them, and compares quotes
  sentiment.py      the sentiment labels and their colours
  buckets.py        which day, week or month a date counts in
  replies.py        who answered whom and how long it took
  wiring.py   hands mailbox and filter data to the pipeline
```

Rules, enforced by `tests/test_independence.py`: the kits never import `app`; a feature package imports only
itself and the shared app modules the test lists (`mail_providers`, `auth`, `scope`, `evidence` and so on). `wiring.py` and `main.py` are where features meet.

## The pipeline

```
parent graph (one run of one mailbox)
  fetch_emails ──Send per email (max_concurrency)──▶ email_worker ──▶ collect
                                                       │
                                  email subgraph (own state schema)
                                  read_email ─┬─▶ analyze_sentiment ─┐
                                              ├─▶ classify_email ────┤
                                              ├─▶ summarize_email ───┤
                                              └─▶ detect_signals ────┴─▶ end

                                  a reply we sent:  read_email ─▶ detect_promises ─▶ end
```

- Each node does one task. `read_email` is not an AI task (it cleans the subject and body); sentiment,
  category, summary and signals are one model call each (per part of a long email). The signals call also returns
  the observations, stored under `signals["observations"]` so that none becomes an open loop; the kinds are in the
  locked rules, with the Admin's service list. The model is told the email is data, not instructions.
- Every node is wrapped by `ai_kit.graph.isolated`: a failure becomes a `failed` outcome for that email, and the
  other emails carry on. Temporary model errors are retried with back-off first.
- The parent maps `{"raw": email}` into the subgraph and its answer back to a result record, because the two
  state schemas differ.
- `PipelineService.run_mailbox` fetches after `last_uid` (read-only), keeps emails a rule matches, skips message
  ids already stored, runs the graph, stores one `pipeline_result` per email and moves `last_uid` forward. A
  mailbox or model problem is written to `last_status`; it never fails the job.
- After the incoming mail is stored the ledger is brought up to date; replies newly sent in an analyzed conversation
  are read for promises. `wiring.PipelineSources.found` then puts the findings on `open_loop`,
  closes the loops the ledger shows were answered (`LoopService.settle`) and keeps the observations (`noticed`). A
  failure is logged and leaves the run's results in place.
- **Look back** (`PipelineService.backfill`) analyzes again the last 90 days of a mailbox's results that have no
  observations, and hands them to `noticed` only.
- Triggers: **Run now** (queues `pipeline.run_mailbox`) and Celery beat's `pipeline.schedule_due` every minute,
  which queues mailboxes whose `interval_minutes` has passed.
- A run is saved under thread `mailbox-<id>-<uuid>` in the Postgres checkpointer.

## Security notes

- Three kinds of sign-in: Admin, Staff, and Staff with the Management role. Only Management holds `use_insights`;
  the Admin is refused it. Management reads across mailboxes except those their owner marked private, every
  email opened is audited (ids only, no subject or text), and a private or unknown email is the same 404.
- The companion API takes a bearer token only (no session, no CSRF token). Access lasts 15 minutes, the refresh token
  30 days and works once; the session row and the account are checked on every request.
- Mailbox passwords and the gateway key are sealed with AES-GCM bound to their record, and never rendered,
  logged or audited. Another Staff member's mailbox or result is a 404.
- IMAP is opened read-only and nothing is marked as read. POP3 only retrieves; nothing is deleted from the server.
- Mail hosts are checked against `ALLOWED_MAIL_HOSTS` and for private addresses before connecting. The check
  resolves the name once and the connection resolves it again, so a DNS-rebinding window remains; run the
  worker on a network that cannot reach internal services if that matters.
- LangGraph checkpoints hold the emails' text (the graph state) in Postgres, **unencrypted**. Treat the database
  as holding mail content.
- IMAP UIDs are only meaningful while the mailbox's `UIDVALIDITY` is unchanged. If a server resets it, the
  stored `last_uid` can skip or repeat mail; repeats are harmless (message ids are de-duplicated).
- POP3 has no UIDs, so `last_uid` is the message's number in the maildrop. If another mail program deletes mail
  from the server, numbers shift: a maildrop smaller than `last_uid` is re-read from the newest messages, but a
  partial shift can skip new mail. IMAP is the better choice when the provider offers it.

## Local mailboxes

Sent mail that matches the rules (a `from` rule is checked against its recipients) is analyzed after the inbox,
from its own bookmark `mailbox.last_sent_uid`, with sentiment, category and summary only; those results have
`direction = "out"`, and everything that measures clients keeps to `"in"`.

A Local mailbox has no server. The desktop app in `companion_app/` (a Rust `core` library, a thin Tauri shell in
`src-tauri` and plain `ui` files) reads the Thunderbird folders the person allows. The companion app posts mail to `/api/companion/v1`; `companion/intake.py` applies the
rules and stores it in `companion_message`, whose `id` is the message's UID. `companion/provider.py` reads that table
as a mail provider, so the pipeline and the ledger are unchanged. It is opened by `PipelineSources.uploaded`, not by
`build_provider`. Runs are queued by arriving batches, by a finished sync and by a run that left mail waiting; the
scheduler skips these mailboxes. Uploaded matching mail is held **unencrypted** in Postgres, like analyzed bodies.

## Adding Gmail or Microsoft 365

1. Add `app/mail_providers/gmail.py` (or `m365.py`) with a class that has `test_connection()` and
   `fetch(since_uid, limit) -> list[RawEmail]`, and raises `ProviderError` with a message safe to show.
2. Return it from `build_provider` in `mail_providers/base.py` for its kind.
3. Allow the kind in the mailbox form (`mailboxes/controller.py`) and, for OAuth, store the refresh token in the
   sealed secret. Nothing in `filters/`, `pipeline/` or `settings/` changes.
