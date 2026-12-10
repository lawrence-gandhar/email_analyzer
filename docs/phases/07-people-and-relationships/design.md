# 07 People and relationships: design

## Goal
Know who is involved, how strong each tie is, and where it hangs on one person.

## Already built
Nothing as a feature. The sender of each analyzed email is stored (`pipeline_result.sender`); the ledger stores only
the client's domain.

## To build

### `[ ]` Contacts
Contact address on ledger rows, and a `contact` list per client with a role set by hand (decision maker, influencer,
technical, procurement, project), influence, and sentiment and engagement counted from mail. Silence per contact reuses
`ledger/silence.py`.

### `[ ]` Dependency risk
One colleague handles 80% or more of a client's messages (15 or more), or only one contact ever writes. Worded as "of
the connected mailboxes".

### `[ ]` Relationship graph
Clients, contacts, colleagues, teams, services, opportunities, competitors as queries over existing tables, shown as
tables ("who is closest to the decision maker", "who else asked for this service"). No graph database.

### `[ ]` Communication metrics
Per colleague and team: reply times, follow-ups due, escalations, appreciation received, and **proactive against
reactive** (we wrote first, or again unprompted, against answered a client message). Listed by name, never ranked, with
the caution that volume and speed are not productivity. Staff see their own; Management sees all. Needs `staff.team`.

## Open questions
1. Recording contact addresses widens what is kept about people. Approve it, and tell Staff and (if needed) clients?
2. Management sees metrics per person (recommended: yes, unranked) or per team only?
3. Projects appear in your graph but nothing records them. Skip (recommended) or let Staff tag conversations?
