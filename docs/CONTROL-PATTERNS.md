# Control patterns

The layer of a model that decides *when* to act is a control system, and ergostat already has the parts to write it
as one: release points, minimum on and off times, a stepped setting's gain, dead band and limits, on-delays, alarms,
lookups and arithmetic gates. The builders of 22 Iris training models used none of them. Each model's training was an
on/off switch on a goal at its threshold, so one new flower past it started a whole training run again. This page
is the set of patterns that layer is made of, each with a short model that `ergostat check` passes as written
(`tests/test_control_patterns_doc.py` checks every model on this page).

Every example uses the same small process: `flowers-wrong` is how many flowers the classifier gets wrong, new
flowers arrive into it (`flowers-arriving`, a disturbance: no block sets it), and training takes them out
(`flowers-corrected`). The goal `model-good` holds it at 6 or fewer. Swap in your own stock; the patterns do not
change.

The keys are in docs/SPEC.md: goals in §8, blocks and the built-in block types in §9 and §9.2, a machine block's
control law (`gain`, `deadband`, `limits`) in §9.3, parameters and lookups in §7b. How each pattern is drawn on the
Blocks view is in [MODELLING-WELL.md](MODELLING-WELL.md) §2.

| Pattern | What it stops | Written with |
|---|---|---|
| [Hysteresis](#hysteresis) | a loop that switches on and off at its threshold | `until:` on an `onoff` (or a machine block's `goal:`), `min-on`, `min-off`, a goal's `tolerance` |
| [Anti-windup and stall detection](#anti-windup-and-stall-detection) | a setting pushed past what works; a loop that runs for ever without getting there | `gain`, `deadband`, `limits`, `max` on a machine block; `on-delay` on a goal; an `alarm` block |
| [Feedforward on arrival](#feedforward-on-arrival) | waiting for the goal to miss before acting on a disturbance you can see | an `expr` (or `select`) block reading the arrival flow beside the feedback |
| [Cascade loops](#cascade-loops) | one slow loop doing a fast loop's work | a block whose `out:` is another goal (its setpoint) |
| [Gain scheduling](#gain-scheduling) | one step size for every distance from the setpoint | a parameter `table:` (a lookup) in an auxiliary's equation, read by the block |
| [Combining goals with gates](#combining-goals-with-gates) | two loops fighting, or one acting when another says not to | an `expr` block over `goal.NAME.off` and `goal.NAME.error` |

## Hysteresis

An `onoff` block turns on when its goal misses its setpoint and, with `until:`, turns off only once the stock is back
to the **release point**. Between the two it keeps what it was doing. Without `until:` it releases at the setpoint
itself, so a stock that sits at the threshold (6 of 120 flowers wrong) starts and stops the loop on every reading.

```yaml
name: hysteresis
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
blocks:
  keep-good:
    type: onoff
    goal: model-good     # on once more than 6 flowers are wrong ...
    until: "<= 2"        # ... and off only once 2 or fewer are (the release point)
    min-on: 10m          # never on for less than ten minutes
    out: block.train
  train:
    type: program
    run: python3 train.py
    in: block.keep-good
    out: flow.flowers-corrected
```

The shorter form is the same loop: a machine block may name its goal and its release point, and ergostat puts the
`onoff` in front of it (`keep-model-good`, listed as implied by `ergostat block`).

```yaml
  train:
    type: program
    run: python3 train.py
    goal: model-good
    until: "<= 2"
    out: flow.flowers-corrected
```

- The band between the setpoint and the release point is the hysteresis. Make it wider than the noise in the reading
  (here: how many flowers one new batch can put wrong).
- `min-on` and `min-off` keep the block on, or off, for at least that long once it switches: a minimum run time, so
  a loop that releases early still does a whole run's worth.
- A goal's `tolerance:` is a different thing: hysteresis for the goal's *status* (met, missed), not for what acts.
  It stops `loop.off` and `loop.holding` from flapping on the pages; it does not change when the block runs.

## Anti-windup and stall detection

**A stepped setting.** A program block that steps a setting by its goal's error (a learning rate, a pool size, a
step size) can say its control law in the model instead of in its own code: `gain` (the step per unit of error,
each run: u = u_prev + gain × e, integral action in velocity form), `deadband` (no step while the error is within
± it), `resolution` (the setting rounded to steps of it) and `limits` (`[least, most]`: the setting is kept within
them). The block reads them from its input's `params`, so a tuning accepted later (SPEC §12d) reaches it at its next
run. In velocity form a clamp does not wind up: the setting stops at its limit, and the first error of the other
sign moves it back at once, with nothing stored to unwind. `max:` is a separate limit: the most one run may move.

**A stall.** A loop that keeps acting and never gets the goal back is the commonest failure of a training loop (the
model cannot reach 5%, so it trains for ever). Two things say so:

- A goal's `on-delay:` is how long it may miss its setpoint before that is a bad event: `goal.delayed` is recorded
  once a spell ("stuck for 3h, past its on-delay of 2h"), and the model query `goal model-good | alarms` lists it.
  Without `on-delay:` the goal uses its own measured recovery time (never under 5 minutes), or an hour.
- An `alarm` block raises an alarm while what it reads is past a bound for `for:` that long; its output commands
  whatever should happen then (here: start again from scratch), and each raising is an object of `ergostat.alarm`.

```yaml
name: anti-windup
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
  flowers-relearned: {from: flowers-wrong, unit: flowers}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
    on-delay: 2h               # missed for more than 2 h: goal.delayed, once a spell (a stall)
blocks:
  train:
    type: program
    run: python3 train.py      # reads params.gain, .deadband, .limits from its input
    goal: model-good
    until: "<= 2"
    gain: 0.05                 # the learning rate moves by 0.05 per flower of error, each run
    deadband: 1                # no step while the error is within 1 flower
    limits: [0.001, 0.5]       # the learning rate it steps is kept within these: no windup
    max: 200                   # at most 200 flowers corrected by one run
    out: flow.flowers-corrected
  stalled:
    type: alarm
    in: stock.flowers-wrong
    above: 6
    for: 3h                    # raised once it has been past the setpoint 3 h, whatever is acting
    out: block.retrain-from-scratch
  retrain-from-scratch:
    type: program
    run: python3 train.py --reset
    in: block.stalled
    out: flow.flowers-relearned
```

- One block sets a flow. The escalation moves its own flow (`flowers-relearned`), or put a `select` in front of one
  block to choose between the two commands.
- A goal that misses also says where its loop is stuck, without any of this (SPEC §8, *Where a goal off is stuck*):
  never ran, its last run failed, capped by its day's spend, its runs produced nothing, or it acted and the stock did
  not move.
- A `limit` block (`min`, `max`, `rate`: the most change per hour) clamps any signal between two blocks, and a
  `timer` (`after:`) turns on once its input has been nonzero that long: a stall detector on a command rather than on
  the stock.

## Feedforward on arrival

Feedback waits for the goal to miss. When the disturbance is measured (here: flowers arriving), a block can act on it
as it comes, before the stock crosses the setpoint, and feedback still catches what the feedforward missed. Read the
arrival flow beside the feedback and combine the two:

```yaml
name: feedforward
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
flows:
  flowers-arriving:
    to: flowers-wrong
    unit: flowers
    sensor: {run: "cat arrived-last-10m.txt", every: 1m}   # the disturbance, measured
  flowers-corrected: {from: flowers-wrong, unit: flowers}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
blocks:
  feedback:
    type: onoff
    goal: model-good
    until: "<= 2"
    out: block.train-when
  train-when:
    type: expr
    in:
      fb: block.feedback
      arriving: flow.flowers-arriving
    expr: max(fb, min(1, arriving))     # train when the goal misses, or as soon as flowers arrive
    out: block.train
  train:
    type: program
    run: python3 train.py
    in: block.train-when
    out: flow.flowers-corrected
```

- A graded feedforward sends an amount rather than 1: `expr: fb * 50 + arriving` commands a run sized to what
  arrived. The block reads its command from its input.
- A block may also be started by an event, a run for each (`on: flower.added`, SPEC §9.3, *Started by an event*):
  feedforward per arrival rather than per reading.
- `select` (`pick: max`, `min` or `first`) combines commands without arithmetic.

## Cascade loops

A block's `out:` may be another goal: it sets that goal's setpoint. The outer loop decides what the inner loop should
hold; the inner loop, faster, holds it. Here the outer loop asks the grading queue to be shorter the more flowers are
wrong, and grading (the inner loop) keeps it there:

```yaml
name: cascade
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
  flowers-due:
    unit: flowers
    sensor: {run: "cat due.txt", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-called: {from: flowers-wrong, to: flowers-due, unit: flowers}
  flowers-graded: {from: flowers-due, unit: flowers}
goals:
  model-good:                  # the outer goal: what the owner wants
    stock: flowers-wrong
    hold: "<= 6"
  grading-keeps-up:            # the inner goal: its setpoint is set by the outer loop
    stock: flowers-due
    hold: "<= 50"
blocks:
  outer:
    type: expr
    in:
      wrong: stock.flowers-wrong
    expr: max(5, 50 - 5 * wrong) # the more flowers wrong, the shorter the grading queue must be
    out: goal.grading-keeps-up # sets the inner goal's setpoint
  call-flowers:
    type: program
    run: python3 call.py
    goal: model-good
    out: flow.flowers-called
  grade:
    type: program
    run: python3 grade.py
    goal: grading-keeps-up     # the inner loop, faster than the outer
    out: flow.flowers-graded
```

- The inner goal's `hold:` is its setpoint until the outer block first sets it.
- A `proportional` block (`goal`, `gain`, `min`, `max`: gain × error, clamped) is the other common outer law.
- Keep the inner loop several times faster than the outer (its sensor's `every:` and its block's runs), or the two
  fight. A cascade drawn across systems (a block outside setting a goal inside) is SPEC §4a.

## Gain scheduling

One gain is wrong at every distance from the setpoint: too timid far away, too jumpy close in. A parameter with a
`table:` is a lookup, linear between its points, called like a function in an equation. An auxiliary computes the
scheduled gain from the stock, and the block reads it:

```yaml
name: gain-scheduling
parameters:
  base-rate:
    value: 0.1
  rate-by-error:                       # the schedule: a lookup, linear between its points
    table: [[0, 0.1], [6, 0.5], [30, 1]]
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
auxiliaries:
  learning-rate:
    driven-by: [+stock.flowers-wrong]
    equation: base-rate * rate-by-error(stock.flowers-wrong)   # far from the setpoint: big steps; near it: small
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
blocks:
  train:
    type: program
    run: python3 train.py              # reads its learning rate from its input
    goal: model-good
    in: +auxiliary.learning-rate       # more correction as it rises
    out: flow.flowers-corrected
```

- The schedule's variable can be anything in the model: the stock, the error (`goal.model-good.error` read through a
  block), the time of day (a `schedule` block), a load.
- A `lookup` block (`table:` of points) does the same between two blocks, without an auxiliary.
- `estimate: true` on a parameter has it fitted from the record and proposed (SPEC §12b), never written until
  accepted; `range:` bounds it.

## Combining goals with gates

Two goals often share one actor, or one must wait for another: train only once the new files are in, never train
while the budget is spent. An `expr` block reads each goal's `.off` (1 while it misses, 0 while it is met) or
`.error` (r − y) and computes the command:

```yaml
name: expr-gates
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
  files-waiting:
    unit: files
    sensor: {run: "ls incoming/*.csv 2>/dev/null | wc -l", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
  files-arriving: {to: files-waiting, unit: files}
  files-ingested: {from: files-waiting, unit: files}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
  files-taken-in:
    stock: files-waiting
    hold: "<= 0"
blocks:
  ingest:
    type: program
    run: python3 ingest.py
    goal: files-taken-in
    out: flow.files-ingested
  train-when:
    type: expr
    in:
      bad: goal.model-good.off         # 1 while model-good misses its setpoint
      ingesting: goal.files-taken-in.off
    expr: bad * (1 - ingesting)        # train while the model is bad, but never while files wait to be taken in
    out: block.train
  train:
    type: program
    run: python3 train.py
    in: block.train-when
    out: flow.flowers-corrected
```

- AND is a product (`a * b`), OR is `max(a, b)`, NOT is `1 - a`. An interlock is `want * (1 - max(busy, hot))`
  (the factory's own merge queue, SPEC §13, *A kept slot*).
- A gate built only of `.off` has no hysteresis of its own: put the release points on the goals' blocks (above), or
  feed the gate from `onoff` blocks with `until:`.
