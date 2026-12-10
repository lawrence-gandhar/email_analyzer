# 05 Opportunities: design

## Goal
Turn detected interest into a pipeline that cannot be forgotten silently.

## Already built
- `[x]` Requests for price, quote, more work or wider scope become opportunity loops. `promptspec.py`, `wiring.py`
- `[x]` They close when a quote or proposal is sent to that client. `mailrules.carries_quote`

## To build

### `[ ]` `opportunity` table
Package `app/opportunities/`: client, type (new project, upsell, cross-sell, renewal), service, timeline, budget note,
interest, stage (identified, followed up, proposal sent, won, lost), owner, outcome reason, last discussed, and the
loops and observations behind it. Built from opportunity loops and the `service_interest`, `budget`, `timeline`,
`renewal`, `expansion` and `future_initiative` observations. One per client and service.

Stages advance from the ledger (a reply, then a quote); **won** and **lost** are set by hand. Closing an open loop does
not close the opportunity.

### `[ ]` Views
Pipeline with filters; **No owner**; **Leakage** (no follow-up in 14 days, or a proposal unanswered 14 days);
**Renewals** coming up; **Dormant** (gone quiet, with past interest); **Competitors** (who, how often, why);
**Won and lost** with reasons; forecast as counts by stage and expected quarter. No probability is invented.

## What could break, and the guard
The opportunity loop and its closing rule are untouched.

## Decided with the owner (2026-12-10)
1. The services are the **Our services** list on Settings.
2. An opportunity belongs to one mailbox. Staff see and edit their own; Management sees them merged by client and
   service, read only.
3. The AI suggests the type (new project, upsell, cross-sell, renewal) and the expected date; the mailbox owner can
   change both. Emails analyzed earlier have neither until analyzed again.
4. Leaked after 14 days without follow-up, or with a proposal unanswered; the number is on Settings.
5. Created by an opportunity request, service interest, expansion, future initiative or renewal. A budget or timeline
   mention only adds detail to one from the same email or conversation. With no service named: "Service not named".
6. After Won or Lost, later mail starts a new opportunity; the closed one stays with its reason.
7. Growth potential is counted: High with a high-interest open opportunity or two or more open, Medium with one open,
   Low with none open but interest noticed before, otherwise "Not enough data".

## How it is built
The pipeline is worked out on reading from the loops, observations and ledger. The `opportunity` table holds only what
a person decided (owner, type, date, won or lost with its reason), so a rerun cannot add a second one and deleting
emails leaves no mail text behind. The AI also gives an interest level (high, medium, low), shown as its suggestion.
