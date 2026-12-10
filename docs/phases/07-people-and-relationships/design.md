# 07 People and relationships: design

## Goal
Know who is involved, how strong each tie is, and where it hangs on one person.

## Already built
Nothing as a feature. The sender of each analyzed email is stored (`pipeline_result.sender`); the ledger stores only
the client's domain.

## To build

### `[x]` Contacts
Contact address on ledger rows, and a `contact` list per client with a role set by hand (decision maker, influencer,
technical, procurement, project), influence, and sentiment and engagement counted from mail. Silence per contact reuses
`ledger/silence.py`.

### `[x]` Dependency risk
One colleague handles 80% or more of a client's messages (15 or more), or only one contact ever writes. Worded as "of
the connected mailboxes".

### `[x]` Relationship graph
Clients, contacts, colleagues, teams, services, opportunities, competitors as queries over existing tables, shown as
tables ("who is closest to the decision maker", "who else asked for this service"). No graph database.

### `[x]` Communication metrics
Per colleague and team: reply times, follow-ups due, escalations, appreciation received, and **proactive against
reactive** (we wrote first, or again unprompted, against answered a client message). Listed by name, never ranked, with
the caution that volume and speed are not productivity. Staff see their own; Management sees all. Needs `staff.team`.

## Decisions
1. The client's addresses on a message are recorded: sender, To and Cc. Ours are not. Staff (and clients, if needed)
   should be told; that is for the organisation to do.
2. Mail already in the ledger has its headers read again, a batch each run, to fill the addresses in.
3. One role and influence per contact address, shared by everyone whose mailbox has the contact; changes are audited.
4. Contacts and figures come from one's own mailboxes. Management reads every mailbox that is not private, audited.
5. Management sees communication figures per person, listed by name and never ranked. Staff see their own.
6. "One colleague handles it" means: 80% or more of a client's messages (15 or more) are held by one person alone, and
   mailboxes of two or more people have seen the client. With one, nothing is claimed.
7. No projects.

## Limits
- A contact is called quiet only after 15 messages with them and our own replies among them.
- Reply time, sent, proactive and reactive need a mailbox with a Sent folder; a POP3 one shows "Not known".
- An address in two of one person's mailboxes can be counted twice in "waiting" and "escalations".
- A person is the owner of a mailbox: a shared mailbox counts as its owner.
- Addresses of mail that has since left the server are never filled in.
