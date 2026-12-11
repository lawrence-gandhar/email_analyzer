# Companion API contract

Base path `/api/companion/v1`. JSON in and out. All but `login`, `refresh` and `version` need
`Authorization: Bearer <access token>`.

Errors are `{"code": "...", "message": "...", "request_id": "..."}`, as elsewhere in the application: 400 invalid,
401 not signed in (refresh, or sign in again), 404 not your mailbox, 413 batch too large, 429 too many attempts.

| Method and path | Request | Reply |
|---|---|---|
| `POST /login` | `username`, `password`, `device_name`, `platform`, `app_version` | `access_token`, `expires_in` (900), `refresh_token` |
| `POST /refresh` | `refresh_token` | the same three, with a new refresh token |
| `POST /logout` | | 204 |
| `GET /mailboxes` | | `[{id, name, address}]`, Local mailboxes of this person |
| `GET /mailboxes/{id}/config` | | `rules: [{field, match, value}]`, `ignored: [{kind, value}]` (kind: address, domain, pattern; the server drops this mail), `rules_version`, `accepting`, `history_days` (365), `batch_limit` (10) |
| `POST /mailboxes/{id}/messages` | `messages` (1 to 10) | `accepted`, `matched`, `duplicates` |
| `POST /mailboxes/{id}/sync/finish` | `sent`, `matched`, `failed`, `duration_ms` | 204 |
| `POST /logs` | `entries` (1 to 100): `level`, `event`, `detail`, `at` | 204 |
| `GET /version` | | `version`, `files: [{platform, kind, name, sha256, signature}]`, `platforms` (see below); 204 with no release |
| `GET /files/{name}` | | the installer; 404 for a name the release does not list |

`platforms` is the form Tauri's updater reads: `{"windows-x86_64": {"url", "signature"}, "linux-x86_64": {...}}`,
holding only signed Windows installers and AppImages. A `.deb` cannot replace itself. The app puts its own server
in front of the `url`'s path, so the address behind a proxy does not matter.

One message:

```json
{"folder": "inbox", "message_id": "<a@example.com>", "subject": "Quote", "sender": "Ann <ann@example.com>",
 "to": ["me@company.com"], "cc": [], "date": "2026-12-10T09:30:00+05:30", "in_reply_to": "", "references": [],
 "attachments": ["quote.pdf"], "automated": false, "text": "...", "html": null}
```

Mail of a client the person has turned off or removed is dropped: it is not stored and not counted in the reply.
The client list is part of `rules_version`, and `accepting` is true with no rules when a client is active.

`folder` is `inbox` or `sent`. A message without a Message-ID is given `<sha256 of date, sender and subject@local>`
by the app. A batch body is at most 10 MiB; `text` and `html` are each cut to 1,000,000 characters by the app.
