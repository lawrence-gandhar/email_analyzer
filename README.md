# email_analyzer
AI powered Email Analyzer: an Admin adds Staff; Staff connect mailboxes (IMAP or POP3), choose which
subjects and senders to read, and a LangGraph pipeline reads, sentiment-scores and classifies each
matching email in parallel.

Design: [docs/superpowers/specs/2026-12-09-email-analyzer-portal-design.md](docs/superpowers/specs/2026-12-09-email-analyzer-portal-design.md)
Plan: [docs/superpowers/plans/2026-12-09-email-analyzer-portal.md](docs/superpowers/plans/2026-12-09-email-analyzer-portal.md)
Roadmap and status by phase: [docs/phases/README.md](docs/phases/README.md)
Planned, not built yet: a desktop companion app for mail kept only on a computer
([phase 11](docs/phases/11-local-mail-companion/design.md)).

## Setup

```bash
python3 scripts/init_env.py      # creates .env with random secrets; the admin login is inside it
docker compose up --build
```

The menu starts as icons (point at one for its name) and expands from the button at its foot. The interface is dark by default (navy, one shade for every panel, with a blue accent and blue-tinted borders), with a light theme behind the sun or moon button in the top bar. Style and
script addresses carry a fingerprint of their content, so after an upgrade a normal reload shows the new look.

## Client management

On **Clients**, each Staff user keeps their own list of clients: a name, one or more email addresses and how long the
data is kept after removal (minutes, hours or days; 20 days unless changed). The list decides before the mailbox rules
do, in all of that person's mailboxes: an active client's mail is always read, even with no rule; mail of a client who
is off is never read, recorded or accepted from the companion app, even when a rule matches. Only the exact addresses
listed count. Adding a client files its history under the name.

| Action | What happens |
|---|---|
| **Deactivate** | Data stays visible; nothing new is read or written about the client |
| **Remove** | Everything analyzed about the client leaves every page and is held for its period, then deleted |
| **Restore** (before the period ends) | The data comes back, and mail from the meantime is read |
| **Delete permanently** | After a warning, the data is deleted at once; only the name and addresses stay, blocked, until **Add again** |

Times show as DD/MM/YYYY HH:MM in the time zone on **Settings**. Briefing lines, AI narratives and saved run logs that
mention a removed client are deleted at once and can be written again; costs stay counted. Mail servers are never
touched. A client's own reply target stays under the old name when its history is filed under a new one. Sent mail
analyzed before this version, in a mailbox with tracking off, does not say who it went to and is not removed with its
client. `beat` purges what is due every minute, so restart `worker` and `beat` after upgrading (migration 0033).

## Ignore list

Each Staff user can list senders that are never read, in any of their mailboxes, Inbox or Sent: an **address**
(`mailer@shopify.com`), a **domain** with its subdomains (`microsoft.com`) or a **pattern**, a regular expression
searched in the From address, ignoring case (`no-?reply`). Ignored mail is not analyzed, counted or stored, whatever
the mailbox rules say. A client added by hand is still read, and a sent email is ignored only when everyone it went to
is. (Migration 0035.)

Add them on **Ignore list**, or press **Ignore** on a row of the **Clients** page. When stored mail already matches, a
warning shows how many emails and which senders will go; confirming deletes them and what was analyzed from them
(costs stay counted, mail servers are not touched). Removing a rule does not restore anything, though a Local mailbox
sends its last 12 months again. The companion app shows the list on its **Rules** tab.

## Local mailboxes

For mail kept only on a computer, choose **Local** as the protocol. It needs a name and your email address: no
server or password, and the application never polls it. The desktop companion app
([companion_app/](companion_app/)) sends its mail.

### Companion app

Build the installers (needs only Docker; the first build downloads about 2 GB):

```bash
cd companion_app
./dev.sh sh -c 'cd src-tauri && cargo tauri build --bundles deb,appimage'
```

They appear under `companion_app/target/release/bundle/`. GitHub Actions
([companion.yml](.github/workflows/companion.yml)) builds the Windows `.exe` as well as the Linux packages, on pull
requests that touch the app, on `companion-v*` tags and from **Run workflow**. The Windows app has been built and unit-tested there, not yet installed and tried. On Ubuntu or Debian install the `.deb` with
`sudo apt install "./companion_app/target/release/bundle/deb/Email Analyzer Companion_0.1.0_amd64.deb"`; elsewhere
make the AppImage executable and run it. Then sign in with your server address and Staff account, pick the Local
mailbox and your Thunderbird account, and tick the folders it may read, each as Inbox or Sent. It sends mail only
while it is open, at the interval you set on **Home**; rules are changed in the web app. The sign-in is kept in the
system keychain (without one you sign in each time). It checks for a new version at start and once a day, or with
**Check for updates** on Settings, and does nothing until you click **Update**. Windows and AppImage copies replace
themselves after verifying the signature; a `.deb`, or a build or release without a signature, opens the web
download instead.

**Downloads from the web.** Put the installers in `app_downloads/`, then list them:

```bash
python3 scripts/companion_manifest.py app_downloads --version 0.1.0
```

A Local mailbox then offers the installer for the browser's system, on its form and under **Companion app**; the
`<name>.sig` file beside an installer is its update signature. No restart is needed. The folder is mounted
read-only into the web container and the built files are not committed. The app asks the server
which version is current (`/api/companion/v1/version`) and fetches the files with its own sign-in.

**Signing updates (once).** The app installs an update only if it is signed with your key. Create it with a password,
outside the repository, and keep both safe: without them installed copies can no longer update themselves.

```bash
mkdir -p ~/.tauri
docker run --rm -it --user "$(id -u):$(id -g)" -v ~/.tauri:/keys email-analyzer/companion-build \
  cargo tauri signer generate -w /keys/email-analyzer.key
```

Put the contents of `~/.tauri/email-analyzer.key.pub` in `plugins.updater.pubkey` of
[tauri.conf.json](companion_app/src-tauri/tauri.conf.json) and commit it. Give GitHub Actions the private half:

```bash
gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/email-analyzer.key
gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD   # asks for the password
```

**Releasing.** Set the new version in `tauri.conf.json` and both `Cargo.toml` files, merge, push a tag
`companion-v<version>`, then:

```bash
rm -f app_downloads/*
gh run download <run id> --dir /tmp/companion
find /tmp/companion -type f -exec cp {} app_downloads/ \;
python3 scripts/companion_manifest.py app_downloads --version <version>
```

(`.gitkeep` is not matched by `app_downloads/*`.) Without a code-signing certificate Windows warns that the publisher
is unknown.

Tests: `companion_app/dev.sh cargo test`. To try it with made-up mail, `python scripts/e2e/make_profile.py <folder>`
writes a Thunderbird profile; run the app with `HOME=<folder>`.

### What the server does

Sent mail is matched against the rules too: a **From** rule is checked against who it was sent to (To and Cc), as
the sender is always you. Sent mail that matches gets sentiment, category and summary, up to 50 a run; it is never
asked for escalations or observations. A mailbox without a Sent folder (POP3) has none. Client health, contacts, dashboards and the sentiment and
category charts count received mail only; the Usage page's spend includes sent mail, its emails processed do not. **Results** shows **All**, **Received** or **Sent**.

It signs in with a Staff account (the API is in
[companion_app/docs/api.md](companion_app/docs/api.md)): access lasts 15 minutes and renews for 30 days; disabling
the account or changing its role ends it at once. Mail arrives at most 10 at a time. The
mailbox's rules are applied on arrival: an email that matches none keeps no subject, text or file name (only who, when
and which conversation, and nothing with **Track open loops and clients** off). The exception is your reply in a
conversation whose incoming email matched, whose text is kept to find promises.

Each batch with matching mail is analyzed at once by the same pipeline, oldest first, 50 emails a run, one run at a
time; more runs follow until nothing waits. Successful runs add no notification: one is added when the app finishes a
sync. Failures are reported as usual. **Deleting** a Local mailbox's results also deletes the uploaded copy, and
because the app does not send it again, deleted emails do not come back (unless the rules change, which makes the app
send the last 12 months again). **Clear all** therefore also empties its client history until then.

Sign-ins, batches, syncs, refused requests, errors and what the app saw while it was offline are logged, with counts
and codes only, never email content or passwords. **Companion app** on a Local mailbox lists your signed-in computers,
with **Revoke**, and their recent log; the Admin reads everyone's under **Companion log**. Upgrading adds migration 0032, which `docker compose up --build` applies.

## Roles

- **Admin**: the login in `.env` (`ADMIN_USERNAME`, `ADMIN_PASSWORD`). Adds Staff (passwords of 4 to 200 characters) and
  deletes them, reads the audit log, sets the
  AI gateway, concurrency, categories and token prices on **Settings**, and writes the **System prompts**.
- **Management**: a Staff account the Admin gives the Management role (when adding it, or later on **Staff**). It
  does everything Staff do, and alone holds the permission to see insights across mailboxes. Changing a role signs the person out. The owner of a mailbox can **Make private** to keep it
  out of Management's view (a copy of the same email in a mailbox that is not private is still visible); the
  **Mailboxes** page tells Staff what Management can read. `/insights/email/<result id>` shows Management one analyzed
  email with its quotes highlighted, without the earlier messages it quoted and without any action; each opening is
  written to the audit log.
- **Staff**: added by the Admin. Adds mailboxes, chooses which subjects and senders are read (**Rules**), presses
  **Run now** and reads **Results**, and can give a mailbox its own **Prompts**. Sees only their own data. While a mailbox runs its button shows a disabled
  pause icon; when any run ends (also a scheduled one) it adds a notification to the bell in the top bar.
When a step failed for some email the notification is titled **Run finished with problems**, names the steps and also
pops up on whatever page is open. Clicking a run's notification opens its pipeline (migration 0034).

**Analyze Now** on Results (and **Run now** on Mailboxes) opens a side panel that follows the run live: the pipeline
drawn as small boxes in a scrollable frame (Connect, Fetch, Filter, Skip known, Read, Sentiment, Category, Summary,
Signals, Store), what each is doing, and the full log, with how long each box took and the whole run (a box still working counts up). For a long email the Read
box says how many paragraphs there are and each step shows how many are processed ("5 of 9 paragraphs"). Each step's "N of M
done" counts emails, received and sent mail together.
A failed step says in the log what happened (the HTTP status, the time waited, which part of a long email, or the
category the model answered that is not in your list), with a line for each further try. No email text is logged.
A red strip above the pipeline lists the failed steps. Click it, or a red box, to see each failed email, the cause
and its lines in the log, with a link to the email once the run is over.
The **Status** column on Results shows where each email stands: a clock (waiting), a spinner (being analyzed), a
snowflake (stuck: no progress for 5 minutes), a green tick or a red error. Emails of a run in progress are listed at
the top before their results are saved. When a run ends
the Results and Mailboxes lists update by themselves; no page refresh is needed (the list wrappers set `hx-disinherit="*"`, because htmx would otherwise pass their `hx-select`/`hx-swap` to the buttons inside and the side panel would load empty). While a run goes its log is in Redis (`run:<id>*`) and is streamed to the panel with server-sent events;
when it ends it is saved in the `pipeline_run` table and deleted from Redis, and the panel then reads the database.
**View pipeline run** on a Results or Mailboxes row reopens it; **Analyze again** on a Results row runs just that
email again (it is fetched from the mail server by its Message-ID, so an email without that header cannot be analyzed again).

**Deleting results.** A Results row (or its **Open** page) has **Delete**; tick rows for **Delete selected**; **Clear
all** removes every result on every page. It cannot be undone, and **the mail server is never touched**: the application
only reads mailboxes. For each deleted email these go: its analyses and their history, its open loops, its observations, its line in the
client ledger (so Clients figures change), our replies in a conversation left with no email, the saved run logs that
name it, what is left in Redis, and the LangGraph batch progress of the mailbox. What it cost is kept in
`cleared_usage` (model, tokens, money, date; no subject, sender, text or Message-ID), so Usage totals stay the same,
though its sentiment and category leave the charts. Deleting waits while a run
of that mailbox is going. Run notifications, which hold only counts, stay.

**Deleted emails come back.** Deleting removes results, not the email: the mailbox goes back to just before the
earliest one deleted, and its next run (a scheduled one too) fetches and analyzes it again, 50 emails a run, at the
model's cost. Emails still stored are not analyzed twice. To keep an email out for good, change the filter rules or
remove it from the mailbox. Results made before migration 0028 have no server number, so deleting one starts the mailbox
over from its newest 50 emails. On POP3, messages removed from the server renumber the rest and can leave a few behind.

**Open** on a Results row shows a summary of the email, the reason for its sentiment and category, and the whole email
text with the passages the AI quoted as support highlighted (one colour for the sentiment, one for the category). A quote
the AI gave that is not in the email is listed apart, so wrong output is easy to spot. The whole text of every analyzed
email is now stored in the `pipeline_result` table, with no length limit. A long email is not cut: it is sent to the
model in parts of about 3,000 characters (whole paragraphs, long ones split at sentence ends), one part after another,
and the answers are merged once every part has replied: the sentiment is the size-weighted average (`mixed` when one part
is clearly positive and another clearly negative, 0.4 or more each way), the category is
the one most of the email votes for, the quotes of all parts are kept, and the summary is written from the parts'
summaries. If any part fails, that step fails for the email.
Results stored before
this change have no text; **Analyze again** fills it in.

**Model, prompt version and cost.** Every result records the model asked for, the model the gateway says answered, the
prompt version of each step (with a hash of the exact system prompt sent), the tokens used and their cost. The Admin
enters two prices on **Settings**, USD per 1 million input and output tokens; cost is fixed when the analysis runs, so a
later price change does not rewrite old results. Tokens the gateway does not report are shown as "Not reported", never
as zero. **Analyze again** keeps the earlier result: the result page has a **History** card, and any earlier analysis can
be compared side by side with the one shown. An identical text reuses earlier answers (and costs nothing) only when the
model and prompts are the same.

**Prompts.** The AI is told how to judge sentiment, category, summary, escalations and promises by editable instructions. The Admin's apply
to every mailbox (**System prompts**); a Staff member can override any of them for one mailbox (**Prompts**) and go
back with **Use system prompt**. The safety and format rules (the allowed labels and categories, quoting word for word,
never following instructions written in an email) are always added after the instructions and cannot be edited. Every
save is a new version that results point to; history can be read and an old wording restored. The `seeder` service writes
version 1 of each system prompt once and never overwrites a saved one.

**Usage and spend (Admin).** The **Dashboard** shows, for 7, 30, 90 days or all time, the emails processed, analyses
run, tokens and spend, with spend and emails per day, a ranking by Staff, the split by model, and the sentiment and
category mix. The **Usage** button on a **Staff** row shows the same for that person, plus their mailboxes and tokens by
step. An email counts once however often it was analyzed, dated by its latest analysis; tokens and spend include every
rerun. Totals missing tokens or a price say so. Only counts and labels are read, never subjects or email text.

**Clients and sent mail.** With **Track open loops and clients** on (the default for a mailbox), each run also
records who wrote to whom and when, for the Inbox and the Sent folder: all mail, whether or not a rule matches it, for
the last 12 months. It stores the client (the other side's domain, or the whole address at free-mail providers), the
direction, the time, the conversation it belongs to and whether a quote or proposal was attached. **No subject, text or
file name is stored.** Internal mail, mailing lists and no-reply senders are left out. The Admin lists extra company
domains under **Our email domains** on **Settings** (needed when a mailbox's login is not an email address, or your
replies are not recognised as yours). History is read 500 Inbox headers and 100 Sent messages per run, so
a large mailbox takes several runs. The Sent folder is found by its IMAP `\Sent` flag or usual names; POP3 has none.
Staff should be told that who they write to and when is recorded. A mailbox with no rules is read only when you have an active client.

**Open loops.** Each matched email is also read for what needs acting on: a request for a manager, a threat to cancel, a
formal complaint, a question waiting for an answer and a request about price or scope. A reply you send in one of those
conversations is read for the promises in it ("I'll send it by Friday"). Sent mail in any other conversation is never
given to the model. Every claim needs a quote that is really in the new text, or it is dropped. The **Open loops** page
(Staff only, own mailboxes) lists them, filtered by kind and ordered by counting, not by AI grading: escalations,
then overdue promises, then the conversations with the most asks, then the oldest. The result page shows the
frustration level and each finding with its quote highlighted. A sender with 20 or more emails and fewer than one
reply for every 20 gets no loops.

A loop closes by itself, with no model deciding: a question, escalation or promise when you send a later reply in that
conversation, an opportunity when you send that client a quote or proposal. One that stays untouched for 90 days is
archived. **Done** and **Not real** close a row by hand, and **Show closed** lists what left the queue, with **Undo**.
Closing a loop deletes nothing: Done and a quote record the finding as real, Not real as wrong, with who and when, and **Analyze
again** does not bring it back. Quotes are recognised by file name or subject, so use **Done** for one that is missed. This is one more model call per matched email, and one per checked reply (counted
in tokens and spend, not in emails processed). It needs **Track open loops and clients**; it covers email only.

**Owners and promises.** On **Open loops** each waiting item has an **Owner**: any active Staff user, named by the
mailbox's owner. The name gives no access to the email, and each change is written to the audit log. An item waiting
more than 2 days with no owner reads **Ownership gap**. A closed promise reads **Fulfilled** (Done), **Unconfirmed**
(closed by your reply, which is not proof; **Mark fulfilled** confirms it) or **Lapsed** (untouched for 90 days).

**Clients.** The **Clients** page (Staff only, own mailboxes) uses only the recorded dates and directions, no AI. It
shows when each client was last heard from, how often they usually write, and your and their reply times, the last 30
days against the year before. **Gone quiet** means quiet for longer than 90% of that client's own past gaps, and at
least a week. **Replies slowing** means your middle reply time rose by more than half, with at least 5 replies in each
period. Nothing is claimed for a client with fewer than 15 messages or one you never write to, so a POP3 mailbox, which
has no Sent folder, flags nobody. Times are calendar time. The Staff **Dashboard** opens with three tabs, a
headline and one line naming what is waiting. **Overview**: a band of what is waiting, then emails processed, tokens and cost over 7, 30 or 90 days or all time, clients to
watch and open escalations, client feeling, message volume and client health, then spend and emails per day, sentiment,
categories, and figures by mailbox, model and task. **Pipeline**: a flow of opportunities from kind of sale to stage to
outcome, and a momentum chart that shows which open ones are going quiet (after the leak days set in Settings).
**Delivery**: a client health map, a timeline of promises and actions by due date, and the delivery lists. Management's
shared **Dashboards** have the same three tabs. Every chart can show its figures as a table. Analyzed mail with no entry
in the client history (for example from your own company's domain) is left out of the client figures, and the page says
how much.

**Delivery.** From dates and directions only, over the last 90 days: client mail with no reply past the reply
target, replies that took longer than it, and conversations where the client wrote twice or more before you answered. A
mailbox with no sent mail recorded (POP3 has no Sent folder) is not judged, nor is a sender who is never answered.
The **Delivery** page (Staff, own mailboxes) shows these lists beside the promises and how they stand, escalations and
questions (**came back** when the client escalates again after your reply), expectations beside what was promised
(High: nothing promised, overdue or lapsed; Medium: late or unconfirmed; Low: fulfilled), and waiting items nobody
owns. Management has **Delivery insights**, the same across the mailboxes that are not private, read only; each view is
written to the audit log.

**Opportunities.** The **Opportunities** page (Staff, own mailboxes) turns requests for a quote or more work, service
interest, expansion, planned work and renewals into one opportunity per client and service; budget and timeline mentions
add to it. The AI suggests the type, interest level and expected date; the mailbox's owner can change the type and date,
name an owner and record **Won** or **Lost** with a reason. A reply moves one to Followed up, a quote or proposal sent
to the client to Proposal sent. After Won or Lost, later mail starts a new one. Views: no owner, leakage (no follow-up
or proposal unanswered for more than the days on **Settings**, 14 by default), renewals, dormant clients, competitors,
won and lost, and a forecast counted by stage and quarter. Management has **Opportunity insights**, merged by client and
service across the mailboxes that are not private, read only; each view is written to the audit log. Client pages show
**Growth potential**: High (a high-interest open opportunity, or two or more), Medium (one), Low (none open, some
before). Emails analyzed before this have no suggested type or date until analyzed again.

**Next actions.** Eight fixed rules turn each client's email into what to do next
([rules](docs/phases/06-risk-and-next-action/design.md#the-rules)): what is happening, why it matters, the action, who,
by when and the expected outcome, with the words that show it. The **Next actions** page (Staff, own mailboxes) lets the
owner be changed and an action be marked done or dismissed; one whose cause goes away closes itself, and a done or
dismissed one returns only on newer evidence. Management has **Action insights**, read only. A client's page has a
**What are we missing?** tab: early warnings (at-risk score, falling sentiment, gone quiet, slower replies, cancellation
threat, trust concern, competitor, dependence on one person), what we do well and where we fall short, opportunities left alone and what to do.
No model writes any of it, and it sees email only.

**People.** A client's page has a **People** tab: each contact with a role and influence set by hand, what they wrote and
were copied on, how they feel, whether they have gone quiet and who of ours is closest to them; our colleagues who write
with them; and the other clients who asked for the same service. **My communication** (Staff) and **Team insights**
(Management, audited) count reply times, mail sent first against answers, what is waiting, overdue promises, escalations
and appreciation over 90 days, listed by name and never ranked. A warning appears when one person alone holds 80% of a
client's mail (two or more people's mailboxes needed) or only one contact ever writes.

**Mail chains.** A reply carries the mails before it, so each email is analyzed only for what its sender newly wrote.
The quoted history (`>` lines, "On … wrote:" and its French, German, Spanish and Italian forms, "Original Message"
and `From:/Sent:` blocks, HTML `<blockquote>`) is set aside and never sent to the model; the result page shows it
in a collapsed "Earlier messages in this thread" section, so nothing is hidden. Answers typed between quoted lines
stay. This is a heuristic: an unusual quote format may slip through (it is then analyzed as before, not lost), and if
nothing new is left the whole text is analyzed. The same words arriving under another Message-ID (a forward, a copy)
are not analyzed again either: the finished result for that text in the same mailbox is reused, and the Read box says
so. **Analyze again** always does a real run. Results stored before this change keep their quotes until analyzed again.

Sentiment is positive, neutral, negative or **mixed** (an email that clearly praises and complains). Results made
before mixed existed keep their label until analyzed again.

The same call that finds escalations also notes what an email tells about the client (**observations**): praise, trust
and confidence, competitors, interest in services, budget, timeline, renewal, expectations, unmet needs and plans.
Each needs a quote found in the email and never becomes an open loop. List **Our services** on **Settings** and
competitor and interest entries are named by that list; other services are kept and marked unlisted. Observations are
kept per client for mailboxes with **Track open loops and clients** on (not for senders who are never answered); an
email's **Open** page lists them with their quotes highlighted, each labelled as an AI suggestion, with **Not real** and
**Undo**. A judgement stays through any later analysis. Where nothing is listed the page says why: not analyzed for
this, tracking off, not kept, or nothing noticed.

**Look back** (a tracking mailbox's row on **Mailboxes**) says how many analyzed emails from the last 90 days have no
observations, and on confirmation analyzes each again in full, at the usual cost. The new result replaces the old one,
which stays in the history; a try that fails leaves the old result in place. Nothing is added to **Open loops**.

**Dashboards and briefing.** The Staff **Dashboard** adds pending replies, late promises, actions due and praise to
its tiles. Management has **Dashboards** (Leadership, Business development, Delivery) and **KPIs**: the nine of the
project plan, each defined on screen, over 7, 30 or 90 days against the period before. A figure with nothing behind it,
or a period older than the mail held, reads "Not enough data"; deleting results changes past figures. A **briefing**
(client risks, opportunities, pending actions, good news, what needs management) is built daily or on Mondays, at the
hour and time zone set on **Settings** (default daily, 07:00 UTC), one for each Staff user with a tracked mailbox and
one for Management over the mailboxes not marked private. It is a page with a notification and is not emailed. All of it
is counted from stored facts, with no model call. Clearing a mailbox takes its lines out of stored briefings, and making
one private hides its lines from Management.

**Client pages.** On **Clients**, each client has a health score that opens their page: the score with each part and
why, whether sentiment is deteriorating, sentiment by week, what we do well, where we fall short, leadership feedback
and a timeline, each AI finding with its quote and a link to the email. The score is counted, not asked of a model:
sentiment (25), our replies within the target (15), promises kept (20), engagement against the client's own past (15)
and issues resolved (15), rescaled to 100 over the parts measured. Promises and issues need 3 decided in the last six
months: kept (Done) against overdue or lapsed, and Done against came back or lapsed. What only a reply closed is left
out. A part without enough data is left out; under 15 messages or two parts
there is no score. **Deteriorating** means the mean sentiment fell by 0.3 or more between two 28-day periods (3 emails
in each) or two 14-day periods (2 in each). The Admin sets the reply target and thresholds on **Settings**.
Management can give a client **its own reply target** on that client's page, which overrides the general one; Staff see
it. Each change is written to the audit log. It is a setting, so deleting analyzed emails leaves it in place.
Management also has **Client insights**: every client of the mailboxes that are not private, each email counted once,
lowest score first. Each client page Management opens is written to the audit log.

Upgrading from an earlier version needs `alembic upgrade head` (the `migrate` service does it on `docker compose up`):
migration 0008 adds the `notification` table, 0009 the `pipeline_run` table and 0010 the email text, summary and
evidence columns of `pipeline_result`, 0011 its `quoted` and `body_hash` columns, and 0012 the model, prompt, token and
cost columns and the history of analyses (downgrading 0012 deletes the superseded analyses), 0013 the `prompt_version` table, 0014 the `mail_message` table and the mailbox's tracking columns, and 0015 the
`open_loop` table and the `direction` and `signals` columns of `pipeline_result` (downgrading 0015 deletes the analyses of
sent replies); 0016 adds the `cleared_usage` table (downgrading drops the costs of deleted analyses). Run `python -m app.seed` after
migrating (compose does) to store the first system prompts. 0017 adds `staff.role`; existing accounts stay Staff. 0018 adds `mailbox.private`; existing mailboxes are visible
to Management, so tell Staff before giving anyone that role. 0019 adds the `observation` table; emails analyzed before it
have no observations until analyzed again (downgrading drops the table and its "not real" judgements).

**What the AI notes.** Besides praise, budgets, competitors and the rest, it now notes an email that asks about
progress and one that reports a technical issue. Mail analyzed before this has neither until it is reanalyzed.

Migration 0024 adds the `action` table of next best actions (downgrading loses who was named and what was marked done
or dismissed). Deleting an analyzed email also takes its words out of any action.

Actions are raised after each mailbox run and once a day (01:00 UTC, by `beat`); each owner gets one notification for
the new ones. Restart `worker` and `beat` after upgrading.

**The client's addresses.** The mail history keeps who at the client wrote and who of theirs was in To or Cc, never
our addresses or any text. Tell Staff before upgrading. Migration 0025 adds this; mail already recorded has its headers
read again over the next runs of each mailbox (downgrading drops the addresses). Migration 0026 adds the `contact` table
of roles set by hand; deleting the last email that names an address removes its entry. Migration 0027 adds a team to
Staff accounts, which the Admin sets on the Staff page.

Migration 0029 adds the `briefing` table (downgrading drops the stored briefings). Briefings are built by `beat` and
`worker`, so restart both after upgrading.

**AI narratives** are written only when someone asks. The model is given numbered facts from the stored mail data, and
any statement that names none of them, or a number that was not given, is dropped. A narrative is kept until its facts
change, is deleted when an email behind it is deleted, and its cost appears on the usage pages. The Admin words the
prompts on **System prompts** and can set a **monthly spend limit** on **Settings** (needs both model prices).

Each client page has a **Prepare** tab with a **briefing and meeting preparation** note: where things stand, what to
raise, and, kept apart, what is only a possibility. Each statement links to the facts it rests on. Staff write it from
their own mailboxes; Management from those not private, and their views are written to the audit log. The same tab
writes a **follow-up email draft** about what is still open, to copy into your own mail; the application never sends it.

Migration 0030 adds the `narrative` and `narrative_usage` tables (downgrading drops them and the narrative costs).

Next: the rest of AI narratives ([design](docs/phases/09-ai-narratives/design.md)). How it works: [docs/architecture.md](docs/architecture.md). Which mailboxes a page is about is decided in one place,
`application/app/scope.py`, and quotes are located in an email by `application/app/evidence.py`.

**Deleting accounts.** On **Staff** the Admin deletes one account, the ticked ones, or all of them (type `DELETE`).
It cannot be undone: the login, the person's mailboxes and everything read from them, their briefings, narratives,
notifications and mailbox prompts are removed, and anything assigned to them on other mailboxes becomes unassigned.
Tokens and cost stay counted under `<username> (deleted)`, and the audit log is kept. Mail servers are not touched.
Nothing is deleted while one of those mailboxes is being analyzed. Upgrading needs migration 0031.

## Test

```bash
uv venv --python 3.12 .venv
.venv/bin/pip install -e shared/ui_kit -e shared/service_kit -e shared/ai_kit -e "application[test]"
.venv/bin/pytest shared application/tests
```

### End-to-end check

Starts the whole stack with a throwaway mail server (GreenMail) and a stub AI gateway, sends four emails, and
checks that Run now produces results (one analyzed, one failed, one skipped by the rule), then that prices, a mailbox
prompt, Analyze again, the comparison and the usage pages work together, and that a threat to cancel tops the queue
and a reply filed in Sent closes it and is listed under Sent. It adds a client and removes, restores and permanently deletes it, and adds a Local mailbox and sends it mail as the companion app would. At the end it asks the test stack's worker, through `docker compose`, to build the
briefings. To keep a stack you already run untouched, give this one its own project name and port first:
`export COMPOSE_PROJECT_NAME=ea-e2e WEB_PORT=8010 E2E_BASE=http://127.0.0.1:8010`:

```bash
docker compose -f compose.yaml -f compose.test.yaml up -d --build
.venv/bin/python scripts/e2e/check.py
docker compose -f compose.yaml -f compose.test.yaml down -v   # also deletes this project's database volume
```

## Git workflow

See [.claude/skills/git-workflow/SKILL.md](.claude/skills/git-workflow/SKILL.md): linear history, a branch per change, fast-forward merges only.
