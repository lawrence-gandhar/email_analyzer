# 08 Dashboards and briefings: design

## Goal
Show each audience what needs attention without making them look for it.

## Already built
- `[x]` Staff dashboard: open loops, escalations, clients gone quiet. `app/dashboard.py`
- `[x]` Admin dashboard: usage, spend, health of services. `app/analytics/`
- `[x]` Notifications. `app/notifications/`

## To build

### `[ ]` Dashboards
- **Leadership** (Management): client health, at risk, new and missed opportunities, sentiment trend, escalations,
  engagement.
- **Business development** (Management): the phase 05 views in one place.
- **Delivery** (Management): late commitments, escalations, repeats, pending replies, gaps.
- **Mine** (Staff): pending replies, commitments, follow-ups, praise, issues to escalate. Extends today's tiles.

Built from `Tile`, `Table`, `ColumnChart` and the functions of earlier phases; no new counting.

### `[ ]` Briefing
Daily or weekly, by the existing Celery beat: risks, opportunities, pending actions, good news, needs management. Kept
and shown on a page, with a notification. It is not emailed: the application sends no mail.

### `[ ]` Platform KPIs
The ten of your section 15, each with its definition on screen, compared with the previous period.

## What could break, and the guard
Admin and Staff dashboards keep every present tile.

## Open questions
1. Briefing daily or weekly, and at what time and time zone?
2. Should it be emailed later? That needs an outgoing mail server.
