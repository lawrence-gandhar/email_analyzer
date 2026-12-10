# 09 AI narratives: design

## Goal
Add written explanation on top of counted facts.

## Already built
- `[x]` Summary of each email, gateway client, versioned prompts, token and cost tracking.

## To build
All use one narrative service (`app/narratives/`): numbered facts and quotes in, text with citations out. A statement
citing nothing, or an unknown number, is dropped. Facts and hypotheses are in separate parts of the reply.

- `[x]` Client briefing and meeting preparation
- `[ ]` Follow-up email draft, to copy; never sent
- `[ ]` Root causes of recurring problems ("possible factors", never stated as fact)
- `[ ]` Cross-client trends, client voice, emerging service demand and capability gaps
- `[ ]` Repeated questions and knowledge gaps
- `[ ]` Management communication and communication quality
- `[ ]` Win/loss analysis

Narratives are made on request or with the briefing, cached until their facts change, deleted when a cited email is
deleted, and counted in the usage pages. Prompts are editable by the Admin only, using the existing versions.

## What could break, and the guard
New prompt tasks must not appear on mailbox **Prompts** or run in the email pipeline: keep them apart from `TASKS`.

## Decisions
1. Build order: the narrative service, client briefing and meeting preparation, and follow-up drafts first. The rest
   follow after these have been tried.
2. Spend limit: a monthly amount the Admin sets; empty means none.
3. Cross-client features may send client names and quotes as written. Private mailboxes are left out.
4. Narratives are made on request only, never by the scheduled briefing.
