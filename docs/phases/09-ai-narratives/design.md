# 09 AI narratives: design

## Goal
Add written explanation on top of counted facts.

## Already built
- `[x]` Summary of each email, gateway client, versioned prompts, token and cost tracking.

## To build
All use one narrative service (`app/narratives/`): numbered facts and quotes in, text with citations out. A statement
citing nothing, or an unknown number, is dropped. Facts and hypotheses are in separate parts of the reply.

- `[ ]` Client briefing and meeting preparation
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

## Open questions
1. Which of these matter most? Build order follows your answer.
2. A monthly spend limit for narratives?
3. Whole quotes from several clients go to the model together for trends. Acceptable?
