# 04 Commitments and delivery: design

## Goal
Show what was promised, what is late, who owns it and whether it was really resolved.

## Already built
- `[x]` Promises read from sent replies, with quote and due date; overdue first in the queue. `loops/service.py`
- `[x]` Escalations and questions queued; closed by a reply; Done, Not real, Undo; archived after 90 days.
- `[x]` Reply times per client. `ledger/silence.py`

## To build

### `[ ]` Fulfilment state
Worked out from the loop, so the queue behaves as today:

| Loop | Commitment view |
|---|---|
| open, not due | Awaiting |
| open, past due | Overdue |
| closed by Done | Fulfilled |
| closed because we replied | **Unconfirmed**, with a "Mark fulfilled" button |
| archived | Lapsed |

### `[ ]` Owner
`open_loop.owner` (a username), assigned from the queue. Unowned items older than 2 days are an **ownership gap**.

### `[ ]` Delivery lists
- **Unanswered:** client mail with no later reply in its conversation after the target time.
- **Delayed:** replies that took longer than the target.
- **Repeated follow-ups:** two or more client messages in a conversation before we answered.
- **Resolution:** an escalation or question is "came back" when the client escalates again in the same conversation
  after our reply; otherwise "replied, not confirmed" or "done".

The first three come from the ledger; the pairing inside `silence._replies` is reused.

### `[ ]` Expectation against delivery
`expectation` observations beside commitments in the same conversation: expectation, our commitment, actual state, gap
(High: no commitment or overdue; Medium: late or unconfirmed; Low: fulfilled).

## What could break, and the guard
Loop closing and ranking are not changed; their tests stay as they are.

## Open questions
1. A promise loop closes on any later reply, but the plan says a reply is not proof. Keep closing it and show
   "Unconfirmed" (recommended), or keep it open until someone presses Done?
2. Reply target: one for everyone (recommended to start) or per client?
