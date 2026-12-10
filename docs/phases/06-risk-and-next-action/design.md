# 06 Risk and next best action: design

## Goal
Say who needs attention and what to do about it.

## Already built
Nothing. It uses silence flags, escalations, health and opportunities from earlier phases.

## To build

### `[ ]` Risk flags
Counted: at-risk score, deteriorating sentiment, gone quiet, replies slowing, cancellation threat, trust concern,
competitor named. Each flag keeps its evidence and is worded as an early warning, not proof.

### `[ ]` Next best action
Rules written as data (the eight rows of your table). Each answers: what is happening, why it matters, what to do, who,
by when, expected outcome, with evidence. Package `app/actions/`: stored with status open, done or dismissed, and an
owner, so a dismissed one does not come back. One open action per client and rule.

### `[ ]` "What are we missing?"
Per client, four sections: doing well, lacking, opportunities missed, do next. Assembled from phases 02 to 05; the
wording is not model-written (phase 09 may add a summary above it).

## What could break, and the guard
Read-only over earlier data; nothing existing changes.

## Open questions
1. Who is the default owner of each action type? Recommended: the Staff member whose mailbox holds the latest evidence.
2. Notify the owner when an action is created? Recommended: one notification per run.
