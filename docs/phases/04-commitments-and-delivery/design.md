# 04 Commitments and delivery: design

## Goal
Show what was promised, what is late, who owns it and whether it was really resolved.

## Already built
- `[x]` Promises read from sent replies, with quote and due date; overdue first in the queue. `loops/service.py`
- `[x]` Escalations and questions queued; closed by a reply; Done, Not real, Undo; archived after 90 days.
- `[x]` Reply times per client. `ledger/silence.py`

## To build

### `[x]` Fulfilment state
Worked out from the loop, so the queue behaves as today:

| Loop | Commitment view |
|---|---|
| open, not due | Awaiting |
| open, past due | Overdue |
| closed by Done | Fulfilled |
| closed because we replied | **Unconfirmed**, with a "Mark fulfilled" button |
| archived | Lapsed |

### `[x]` Owner
`open_loop.owner` (a username), assigned from the queue. Unowned items older than 2 days are an **ownership gap**.

### `[x]` Delivery lists
- **Unanswered:** client mail with no later reply in its conversation after the target time.
- **Delayed:** replies that took longer than the target.
- **Repeated follow-ups:** two or more client messages in a conversation before we answered.
- **Resolution:** an escalation or question is "came back" when the client escalates again in the same conversation
  after our reply; otherwise "replied, not confirmed" or "done".

The first three come from the ledger; the pairing inside `silence._replies` is reused.

### `[x]` Expectation against delivery
`expectation` observations beside commitments in the same conversation: expectation, our commitment, actual state, gap
(High: no commitment or overdue; Medium: late or unconfirmed; Low: fulfilled).

## What could break, and the guard
Loop closing and ranking are not changed; their tests stay as they are.

## Decided with the owner (2026-12-10)
1. A promise still leaves the queue when we reply, and reads **Unconfirmed** until someone presses Mark fulfilled.
2. One general reply target (Settings), which a client's own value overrides. Management sets a client's value on that
   client's page; Staff see it. Each change is written to the audit log.
3. The mailbox's owner can name any active Staff user as owner of an item. The name gives no access to the email.
4. The health score leaves out Unconfirmed promises and "replied, not confirmed" asks. It counts only confirmed
   against overdue or lapsed, and done against came back or lapsed.
5. In expectation against delivery, a promise not yet due reads "Not due yet" with no gap level; a lapsed one is High.

## How the score's two parts work
Both count loops raised in the last 180 days, so a promise left to lapse after 90 days still counts, and need 3 or more
decided ones. Commitments: fulfilled against overdue or lapsed. Resolution: done against came back or lapsed.
