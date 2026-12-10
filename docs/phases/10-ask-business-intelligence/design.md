# 10 Ask your business intelligence: design

## Goal
Answer management's questions from stored insights and email evidence, with sources.

## Already built
Nothing.

## To build
- `[ ]` **Question to query:** the model picks from a fixed set of lookups and filters (clients, period, kind, service).
  It never writes SQL and cannot widen what the person may see.
- `[ ]` **Retrieval:** health, risks, opportunities, commitments, observations; Postgres full-text search over email
  text for supporting passages.
- `[ ]` **Answer:** list, reasons, linked emails, suggested actions, with the phase 09 citation check. "I do not have
  evidence for that" is a valid answer.
- `[ ]` **What-if:** same facts, with every assumption listed apart.
- `[ ]` Page for Management; every question and every email opened is audited; cost counted.

## What could break, and the guard
Read-only. Email text is data, not instructions: the existing data rule applies to everything retrieved.

## Open questions
1. Is full-text search enough to start (recommended)? Meaning-based search needs embeddings, which the gateway client
   does not have today, plus the pgvector extension.
2. May Staff ask too, about their own mailboxes?
3. Keep question history, and for how long?
