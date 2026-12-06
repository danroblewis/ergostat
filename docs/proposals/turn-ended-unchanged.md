# A resident turn that ended without its valve: a status for it

A proposal for the owner (2026-12-06). Not built.

## What happened

In the second at-work pilot, a resident's first turn on a change ended with the work written but not pushed: Claude
Code had refused a Bash command, and the session ended its turn. The change stayed `asked`. Nothing would ever come:
no push, so no CI and no reviewer, so no event to wake the resident. The block had no `every:` heartbeat, and the
goal's stall rule (`within: 2h`) counts wall-clock time, so in a compressed bench it never fired. At work it would
fire after two real hours, and only if the owner reads it.

Part of this was a bug, now fixed: the session's status said `"on": "owner: Bash permission is denied, ..."`, and
`translate` (ergostat/resident/wrapper.py) made an Inbox ask only when `on` was exactly `owner`, `the owner` or
`you`. Now any `on` that starts with the owner is an ask, with the reason as its question when it gave no `says`.

What is left is not a bug in an existing state. The record already has what is needed: each `ergostat.resident.turned`
carries `unhandled` (each item still in the resident's states, and for how many turns) and `unsaid` (items it said
nothing of). But no sensor reads these, and no state says "this turn ended, the item did not change, and no valve was
called on it". A turn that ends waiting on CI, on a reviewer, or on nothing, when no valve ran to make that wait real,
waits for an event that will never come.

## The proposal

1. **A status, `ended, unchanged`**, worked out per item at each turn's end (from the record, no new event type): the
   item is still in the resident's states, its state is the one it had when the turn began, no valve of the block's
   was called on it in the turn, and its status does not wait on the owner (that one is an Inbox ask already). The
   resident's page and its row in the model query show it beside `unhandled`, in words, for each such item.
2. **Where the loop is stuck.** A goal that stays off because of such an item says so (`explain` and the goal's
   stuck-where line): "pr/15312: the resident's last turn ended without acting on it, and nothing it waits on will
   come", with the turn as evidence. This is status, never a decision: it does not go to the Inbox.
3. **An optional backstop.** A resident option, for example `resident: {again_after: 30m}`, that wakes the resident on
   an item that has stayed `ended, unchanged` that long (a heartbeat for those items only, level-triggered). Off unless
   the owner sets it: ergostat adds nothing of its own accord.

## What it is not

- Not a new Inbox kind. The Inbox holds decisions the owner answers; a stuck turn is a fault of the loop. If the
  session needs the owner, it says so with `waiting` on the owner or an `ask`, which already reach the Inbox.
- Not a stop-check (asking the session to continue before it ends its turn); that is a separate proposal.

## Decide

- Is (1) the right status, and its words?
- Should (2) show on the goal, on the resident, or both?
- Is (3) wanted, and under what name?
