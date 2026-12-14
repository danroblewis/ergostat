# A block that waits for evidence

Status: **proposal for the owner (2026-12-06); not built.** From the at-work comment-ledger pilot (index:
[at-work.md](at-work.md)).

## The job

A verifier block takes each comment marked "applied" and checks that the promised text is in the document's next
revision. Most claims arrive *before* that revision exists. The right answer is "not yet: wait until the plant shows
it", not "no". Verification is nearly always this shape: CI that has not reported, a reviewer who has not answered, a
document not yet republished.

## The gap

- A `takes:` block can only finish an item or give it back (a nack). Each nack counts against
  `lease: {attempts: 3}` (`ergostat/leases/compile.py`, `TERMS_KEYS`), and the third makes a dead letter
  (`ergostat/state.py`).
- In the pilot, 22 claims were nacked 3 times in about 1 s and became 22 dead letters, all before the evidence could
  exist.
- The workaround was an `every: 30s` sweep over all claims (`verify.py --all`). That is a level trigger written by hand.
  It also gives up the lease's one-item-at-a-time accounting and the per-item history of tries.

## Design

A third answer from a run, beside done and a nack: **not yet**, with what it waits for.

```yaml
blocks:
  verify:
    type: program
    run: python3 ledger/verify.py
    takes: {materialization: comment, at: applied, to: verified}
    waits:
      on: [doc.revised]            # events that may bring the evidence: offer the item again when one arrives
      most: 14d                    # then it is stuck, saying what it waited for
```

- The program says not yet the way it says done: a line `{"wait": {"for": "63B@rev3 published"}}` on stdout, or exit
  75 (EX_TEMPFAIL). The lease is released **without counting an attempt**. The item records `item.waiting` with the
  reason, and its state does not change.
- The item is offered again only when one of `waits.on` is recorded, or when a named sensor's reading changes
  (`on: {sensor: doc-revision}`). This is a level trigger, as with event-based sampling, never a timer loop. With no
  `on:`, a back-off between offers (`every:` doubling up to `most:`/10) is the floor.
- After `most:`, the item is stuck and says so: "waiting 14 d for 63B@rev3 published". A goal on the stock of
  waiting items shows where its loop is stuck, in the evidence's words.
- `attempts:` still counts real failures: a crash, a timeout, a nack.
- Pages: the item's lifecycle shows `waiting` spans, drawn as any other state stay (C5 Spans). It needs no new
  component.

## Alternatives

- **A sweep (`every:`) over the whole materialization.** It works, as the pilot showed, but it is a timer, it re-reads
  everything, and it hides per-item tries.
- **Gate `takes:` on a `where:` that needs the evidence** (`where: revision_published`). That works only when the
  evidence is a field of the same item. Here it is a different document's revision.
- **Raise `attempts:` and `ttl:`.** That only delays the dead letter, and it burns tries.

## What it would make worse

- An item can now wait forever if `most:` is unset. Make `most:` required, or default it, say 7d.
- Another state-like status (`waiting`) beside the materialization's own states. It must not be confused with them: it is
  a lease outcome, shown under the item's state, never as one.
- A program that always says "not yet" hides a broken check. The count of waits per item, and the `most:` stuck
  status, expose it.

## What exists already (added by check-fold)

A run can already give its item back **uncounted** and put it off: `{"nack": {"why": "revision 3 not published yet",
"count": false, "after": "30m", "news": true}}` (SPEC section 9.5; `ergostat/spec/engine.py` `nack_of`). The pilot's
dead letters are correct under today's rules. `news: true` wakes the item only on news of *that item*. Here the
evidence is another item (the next revision), so today the only choice is to poll with `after:`. The design above adds
waking on another item's events. Until it is decided, document the uncounted nack with `after:` in
docs/AGENT-GUIDE.md as the way to wait.
