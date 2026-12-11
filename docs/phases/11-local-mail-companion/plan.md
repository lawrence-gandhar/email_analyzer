# 11 Local mail companion: plan

Design: [design.md](design.md). One branch per part; each part is usable and tested on its own.

## Part 1: server (`feature/companion-server`)

Detailed steps: [server plan](../../superpowers/plans/2026-12-11-local-mail-companion-server.md).

- `[x]` 1. Local mailbox type
- `[x]` 2. Tables and migration
- `[x]` 3. Sign-in and JWT sessions
- `[x]` 4. Receiving batches
- `[x]` 5. The `local` provider and automatic analysis
- `[x]` 6. Logging, linked computers and revoke
- `[x]` 7. Docs and end-to-end check

## Part 2: companion app (`feature/companion-app`)

Detailed steps: [app plan](../../superpowers/plans/2026-12-11-local-mail-companion-app.md).

- `[x]` Reading mbox files, sign-in, folder permission, sync in tens, screens, local log

## Part 3: sent mail analysis (`feature/sent-analysis`)

Detailed steps: [sent mail plan](../../superpowers/plans/2026-12-11-local-mail-companion-sent.md).

- `[x]` Rules matched against recipients, sentiment, category and summary, client figures kept to received mail,
  Results filter

## Part 4: download and updates (`feature/companion-download`)

Detailed steps: [downloads plan](../../superpowers/plans/2026-12-11-local-mail-companion-downloads.md).

- `[x]` `app_downloads/`, download by operating system, version check, signed updates, installer workflow
- `[x]` Windows installer built in GitHub Actions
- `[ ]` Windows app installed and tried; signing key added by the owner
