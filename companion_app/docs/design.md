# Companion app design

Built with Tauri (Rust core, HTML/CSS interface) for Windows and Linux. Part of
[phase 11](../../docs/phases/11-local-mail-companion/design.md). Built, except what is under **Updates**.

## Screens

```
+-- Email Analyzer Companion ------------------------+
| Home | Rules | Activity | Settings                 |
|                                                    |
|  (o) Connected   My mailbox - mail.example.com     |
|  Last sync 10:42   34 sent, 12 matched your rules  |
|  Next sync in 9 min      [ Sync now ]  [ Pause ]   |
|  Sync every [ 15 ] minutes                         |
+----------------------------------------------------+
```

| Screen | Content |
|---|---|
| First run | Server address, username, password; pick a Local mailbox; pick the Thunderbird account; tick folders and mark each Inbox or Sent |
| Home | Connection, last and next sync, Sync now, Pause, the interval (1 to 1440 minutes, default 15) |
| Rules | The mailbox's rules, read only, with **Edit in web app** |
| Activity | The local log: each sync with counts and errors |
| Settings | Change folders, Disconnect, version. Check for updates comes with Part 4 |

Closing the window quits and says syncing will stop. Only one copy runs.

## Reading mail

- Thunderbird profiles are found on Windows (`%APPDATA%\Thunderbird`) and Linux (`~/.thunderbird`, Snap, Flatpak).
- Files are opened read-only and read as a stream. Drafts, Trash and Junk are never offered.
- Signing in as someone else forgets the previous person's mailbox and folders.
- The position in each file is remembered. A file that shrank or changed before that position (compaction) is read
  again, and known Message-IDs are skipped.
- Deleted but not yet compacted messages and a half-written last message are skipped.
- The first sync goes back 12 months.

## Sync

1. Ask for the mailbox's configuration. With no enabled rule, send nothing.
2. If the rules version changed, start the 12 month window again.
3. Send new messages in batches of at most 10, oldest first. A position is saved only after its batch is accepted.
4. Tell the server the sync is finished, and send any waiting log entries.

A network failure is logged, shown on Home and retried at the next interval, or sooner with Sync now.

## Security

- HTTPS only, except `localhost`. The app listens on no port.
- The password is used once and not kept. The refresh token is in the system keychain, the access token in memory.

## Updates

Not built yet (Part 4). Checked at start and once a day. The user clicks Update; the download's signature is verified first. Where a package
type cannot update itself, the new installer is downloaded for the user to run.
