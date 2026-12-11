# 11 Local mail companion: design

Status: `[~]` all four parts built. The Windows installer builds and its tests pass in GitHub Actions; it has not been
installed or tried. Signed releases need the owner's signing key.

Releases: `app_downloads/` holds the installers and `manifest.json`; the web app offers them at `/companion-download`,
the app reads `/api/companion/v1/version`.

## Why

Some mailboxes have no IMAP server. Mail arrives by POP3 and the sent copies exist only on the person's computer, as
mbox files kept by Thunderbird. SMTP only sends, so it cannot be used to read mail. The web application is central and
cannot reach into a computer, so a desktop app there reads the files and pushes the mail to the web application.

## What it does

- A new mailbox type, **Local**. One mailbox covers received and sent mail; both are analyzed.
- A companion app for Windows and Linux. It is installed, not a background service: it syncs while open.
- The user signs in to it with the web application account and picks one of their Local mailboxes.
- It asks which Thunderbird folders it may read, and which are Inbox and which are Sent. Nothing is read before that.
- It sends mail in batches of **at most 10**, at an interval set in the app. The web application never polls it.
- **The web application applies the rules.** Rules are shown in the app and edited only in the web application.
- Each batch is queued on arrival and analyzed by the existing pipeline, with no button to press.
- Sent mail gets sentiment, category and summary, as received mail does (all mailbox types).
- The installers are offered on the web only for Local mailboxes, picked by the browser's operating system.
- The app checks for new versions and installs one when the user clicks Update.
- Connections, errors and network failures are logged.

App screens and behaviour: [companion app design](../../../companion_app/docs/design.md).
Requests and replies: [API contract](../../../companion_app/docs/api.md).

## Not included

Tray icon, background service, macOS, other mail programs, reading mail in the web application like a mail program.

## Approaches considered

| Approach | Trade-off |
|---|---|
| Upload mbox files in the browser | No app to build, but manual, slow for gigabyte files, and re-uploaded for new mail |
| Web application reads the folder (mounted into its container) | Simple, but only when it runs on the same computer |
| **Companion app (chosen)** | Works with a central server; one more program to build, sign and update |

For the app: **Tauri** (chosen: about 5-10 MB, builds its own installers, needs the system WebView), Go with Wails
(similar, installers need more tooling), Python with Qt or Electron (50 MB or more).

## Server

### Data (migration 0032, additions only)

| Table | Holds |
|---|---|
| `companion_device` | one sign-in: owner, computer name, platform, app version, hash of the current refresh token, the account's session stamp, expiry, revoked, last seen, last sync |
| `companion_message` | uploaded mail: mailbox, folder, headers, text and HTML (matched mail only), quote flag, matched. Its id is the message's UID |
| `companion_log` | owner, session, level, event, counts, when it happened and when it arrived |

`mailbox` gains `last_sent_uid`. A Local mailbox keeps `host` empty and `port` 0, has no password, and its
`username` is the owner's email address, which tells sent mail from received.

### Pipeline

A `local` provider implements `MailProvider` over `companion_message`, so the pipeline and the ledger do not change how
they read. A first run starts at the oldest upload, 50 emails a run. One run at a time per mailbox; mail arriving
during a run is picked up by a run queued when it ends. One notification per sync. The scheduler skips Local mailboxes.

### Sessions

A 15 minute JWT access token with every request, and a 30 day refresh token replaced on each use (using an old one
ends the session). Every request also checks the session row and the account's session stamp, so revoke, disable and
role change take effect at once. Signed with a key derived from `SECRET_KEY`.

### Privacy

- Mail that matches no rule reaches the server. Its subject, text and file names are not stored or sent to the AI,
  except for a sent reply in a conversation whose incoming email was analyzed.
- With **Track open loops and clients** off, unmatched mail is not stored at all.
- Attachment contents are never uploaded.
- Logs never hold passwords, tokens, subjects, senders or text.
- Deleting results, a mailbox or an account clears `companion_message` too (`clearing.py`, `offboarding.py`).

### Sent mail must not count as client feeling

Client sentiment, health score, escalations and dashboards measure the client. Every reader of `pipeline_result` that
does so must keep to `direction == "in"`, with a test for each.

The sentiment and category charts count received mail only. The Usage page's spend includes sent mail, and its
"emails processed" does not. Results lists both, filtered by Received or Sent.

## Open questions

None.

**Decided (2026-12-11):** a sent reply keeps its text, although it matches no rule, when the incoming email in that
conversation was analyzed, so promises in it are still found. In practice "analyzed" is judged on arrival: the
conversation has an incoming email that matched a rule, which is analyzed from the queue.
