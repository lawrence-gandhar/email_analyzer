# 06 Risk and next best action: design

## Goal
Say who needs attention and what to do about it.

## Already built
Nothing. It uses silence flags, escalations, health and opportunities from earlier phases.

## To build

### `[x]` Risk flags
Counted: at-risk score, deteriorating sentiment, gone quiet, replies slowing, cancellation threat, trust concern,
competitor named. Each flag keeps its evidence and is worded as an early warning, not proof.

### `[x]` Next best action
Rules written as data (the eight rows of your table). Each answers: what is happening, why it matters, what to do, who,
by when, expected outcome, with evidence. Package `app/actions/`: stored with status open, done or dismissed, and an
owner, so a dismissed one does not come back. One open action per client and rule.

### `[x]` "What are we missing?"
Per client, four sections: doing well, lacking, opportunities missed, do next. Assembled from phases 02 to 05; the
wording is not model-written (phase 09 may add a summary above it).

## What could break, and the guard
Read-only over earlier data, with these additions to what existed: two new things the AI notes (prompt rules version 5,
and praise now names its service), an opportunity says since when its proposal is unanswered, and a run is followed by
a refresh of the actions that cannot fail the run.

## Limits
- Progress questions and technical issues come only from newly analyzed mail, and the same issue is counted only when
  the AI names it with the same words.
- A "not real" or a reply changes an action at the mailbox's next run or the daily refresh, not at once.
- Done and Dismiss have no undo; the rule speaks again only on newer evidence.

## Decisions
1. A new action belongs to the person whose mailbox holds the evidence. It can be reassigned to any active Staff user;
   naming someone does not show them the mailbox.
2. One notification per refresh and owner.
3. One open action per mailbox, client and rule. Staff see their own mailboxes; Management reads all that are not
   private, one row per client and rule, and each view is audited.
4. "Asks about progress" and "technical issue" are two new things the AI notes. Only newly analyzed or reanalyzed
   mail has them.
5. An open action whose cause has gone closes itself ("No longer needed").
6. A done or dismissed action returns only on evidence newer than what it was raised on.
7. Due in 2 days (dissatisfaction, unanswered proposal), 7 (status update, progress review, repeated issue) or 14
   (expansion, new initiative, new engagement).
8. Status update after 15 days without mail from us; "repeatedly" is 3 or more emails in 90 days; a proposal is
   unanswered after 7 days.

## The rules
| Rule | Raised when | Do this |
|---|---|---|
| Status update | We have not written for 15 days, to a client we do write to who was in touch in the last 90 | Send a proactive status update |
| Progress review | 3 emails in 90 days ask about progress | Arrange a progress review |
| Expand a service | Praise that names a service, last 90 days | Explore expanding that service |
| New initiative | They mention something they plan to start, last 90 days | Start a business discussion |
| Dissatisfaction | An open escalation, falling sentiment, or a trust or confidence drop in the last 30 days | Arrange a management-level conversation |
| Proposal follow-up | A proposal sent 7 days ago or more with nothing from them since | Follow up on the proposal |
| Root cause | 3 emails in 90 days report the same technical issue | Arrange a root-cause analysis |
| New engagement | They need something they do not get, last 90 days | Explore a new engagement |
