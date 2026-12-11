# 14 Ignore list: design

Status: `[x]` done.

## Context

The Clients list holds newsletters, system mail and one-off senders (727 messages, 49 "clients", 26 with one or two
messages), and the only way to drop one is to add it as a client and delete it. Mailbox rules say what to read and
cannot say what to skip.

Wanted: an ignore list of senders and regex patterns, set in the web app, shown in the companion app, applying to
every mailbox of the user, Inbox and Sent.

## Decided with you
- Saving a rule deletes the stored mail it matches, after a warning that shows what will go.
- A sent email is ignored only when **all** its recipients are ignored.
- A client you added by hand wins over an ignore rule.

## Design

### Rules
Per Staff user, all their mailboxes. Table `ignore_rule` (owner, kind, value; migration 0035).

| Kind | Matches | Example |
|---|---|---|
| Address | exactly that address | `mailer@shopify.com` |
| Domain | the domain and its subdomains | `microsoft.com` |
| Pattern | a regex searched in the From **address** (not the display name), ignoring case | `no-?reply` |

- Patterns: up to 200 characters, must compile, may not match an empty string. They are run with a time limit (the
  `regex` package, new dependency) so a badly written one cannot hang a run. Up to 500 rules per user.
- Order of precedence: a client that is off (never read) → an active client (always read) → ignore list → mailbox
  rules.
- Sent mail: your own address is left out, then every To/Cc must be ignored.

### One gate
`clientbook.py` `Book` gains the ignore rules; `verdict()` answers `BLOCKED` for ignored mail. Every place mail is
read already asks it (pipeline run, Analyze again, Look back, sent mail, mail ledger, companion intake), so nothing
ignored is analyzed, counted or stored. `listed()` includes the rules only when there are some, so an upgrade does
not make anyone's companion app send its mail again. The "Analyze again" message says the sender is ignored or off.

### The page
New sidebar page **Ignore list** (Staff), in the `clients` package (`clients/ignore.py`):
- Add: a box for addresses and domains (one a line, told apart by the `@`), and a separate pattern field.
- The table of rules, each with Delete.
- On each row of the automatic list on **Clients**: an **Ignore** action, filled in with that domain or address.

**Warning before saving:** how many stored emails and listed clients match, ten example addresses, and any added
client the rule also matches (still read). Confirm "Add and delete"; cancel changes nothing. With nothing to delete
it saves at once. Refused while one of your mailboxes is being analyzed.

**Deleting** reuses `Clearing.clear` (results, open loops, observations, ledger lines, uploaded mail, contacts,
briefing lines, narratives, run logs; costs stay counted), without moving mailbox bookmarks back. Older sent mail
that did not record its recipients cannot be identified, as with client removal. Mail servers are not touched.

**Removing a rule** applies from then on and restores nothing. A Local mailbox sends its last 12 months again, so
those senders' mail comes back there; an IMAP mailbox only reads new mail.

### Companion app
- `GET /mailboxes/{id}/config` adds `ignored: [{kind, value}]` (`companion/intake.py`, `companion_app/docs/api.md`).
- The **Rules** tab shows an "Ignored" list, read-only, changed in the web app: `core/src/api.rs` (`Config`, with a
  default so a newer app works with an older server), `src-tauri` `rules` command, `ui/index.html`, `ui/app.js`.
- The server does the ignoring. The app still sends that mail and the server drops it unstored, so patterns behave in
  one way only. Installed apps keep working and show the list after they are updated; publishing a new installer is
  your release step.
