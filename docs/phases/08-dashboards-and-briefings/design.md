# 08 Dashboards and briefings: design

## Goal
Show each audience what needs attention without making them look for it.

## Already built
- `[x]` Staff dashboard: open loops, escalations, clients gone quiet. `app/dashboard.py`
- `[x]` Admin dashboard: usage, spend, health of services. `app/analytics/`
- `[x]` Staff dashboard also shows the person's own client trends and their email analysis and cost, and says how much mail the client figures leave out. `app/dashboard.py`
- `[x]` Notifications. `app/notifications/`

## To build

### `[x]` Dashboards
- **Leadership** (Management): client health, at risk, new and missed opportunities, sentiment trend, escalations,
  engagement.
- **Business development** (Management): the phase 05 views in one place.
- **Delivery** (Management): late commitments, escalations, repeats, pending replies, gaps.
- **Mine** (Staff): pending replies, commitments, follow-ups, praise, issues to escalate. Extends today's tiles.

Built from `Tile`, `Table`, `ColumnChart` and the functions of earlier phases; no new counting. Left out: satisfaction
by project (mail is not linked to projects), money amounts, and communication suggestions (phase 09).

### `[x]` Briefing
Daily or weekly, by the existing Celery beat: risks, opportunities, pending actions, good news, needs management. Kept
and shown on a page, with a notification. It is not emailed: the application sends no mail.

### `[x]` Platform KPIs
The nine of section 15 of the project plan, each with its definition on screen, compared with the previous period.

## What could break, and the guard
Admin and Staff dashboards keep every present tile.

## Decisions (10 December 2026)
1. **Schedule:** the Admin chooses daily or weekly (Mondays), the hour and the time zone on Settings. Default: daily,
   07:00, UTC.
2. **Recipients:** Management gets one briefing over every mailbox not marked private; each Staff user with a tracked
   mailbox gets one over their own.
3. **Email:** none. A page and a notification.
4. **KPIs:** Management only, over 7, 30 or 90 days against the period before (30 to start). The project plan lists
   nine, so nine are built.

The briefing and the KPIs are counted from stored facts; no model is asked. A stored briefing line remembers the
mailboxes it came from: it is deleted when one of them is cleared, and hidden from Management when one is made private.

## Redesign (11 December 2026)

`[x]` Decided by the owner from reference screens: a glass CRM look over the whole app, dark by default with a light
switch, and four visual panels.

- Staff and Management dashboards have three tabs: **Overview**, **Pipeline** (opportunity flow, momentum) and
  **Delivery** (client health map, delivery timeline).
- Each panel is counted from what was already stored. No table was added and no model is asked.
- A closed opportunity keeps no earlier stage, so the flow shows it as "Closed" before Won or Lost.
- "Going quiet" starts after the leak days set in Settings, counted from the newest sign of it in the mail.
- Left out because nothing records them: money values, forecasts, team capacity and photos.
- Second pass, after the owner compared it with the references: the menu starts as icons; the tabs, with an icon and a
  line each, sit above a large headline and a sentence naming what is not zero; figures are one band per group instead
  of boxed tiles; every Overview panel has a subtitle, and the month charts are two to a row.
- The headline greets by name without a time of day: the server knows only UTC.
- Colours, from a screen the owner gave: flat navy surfaces with a blue accent, the menu darkest. The glow and the
  violet are gone; the light theme uses the same blue.
- Top bar: theme switch, bell and account. No search and no "Ask AI".
