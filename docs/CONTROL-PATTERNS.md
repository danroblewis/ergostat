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

Three whole models use these patterns together: `research/iris-v2/` holds the (1+1)-ES, the genetic algorithm and
simulated annealing rewritten with `adapt:`, `anneal:`, `until:`, `stall:`, `while-missed:`, `fresh:`, emit blocks (`type: emit`),
cross-item reads and `cycle:`, each README saying what moved out of Python and what still could not.

| Pattern | What it stops | Written with |
|---|---|---|
| [Hysteresis](#hysteresis) | a loop that switches on and off at its threshold | `until:` on an `onoff` (or a machine block's `goal:`), `min-on`, `min-off`, a goal's `tolerance` |
| [Anti-windup and stall detection](#anti-windup-and-stall-detection) | a setting pushed past what works; a loop that runs for ever without getting there | `gain`, `deadband`, `limits`, `max` on a machine block; `on-delay` on a goal; an `alarm` block |
| [Feedforward on arrival](#feedforward-on-arrival) | waiting for the goal to miss before acting on a disturbance you can see | an `expr` (or `select`) block reading the arrival flow beside the feedback |
| [Cascade loops](#cascade-loops) | one slow loop doing a fast loop's work | a block whose `out:` is another goal (its setpoint) |
| [Gain scheduling](#gain-scheduling) | one step size for every distance from the setpoint | a parameter `table:` (a lookup) in an auxiliary's equation, read by the block |
| [Adapt: an outer loop on a setting](#adapt-an-outer-loop-on-a-setting) | a hand-written program that steps a step size, a temperature or a batch size | a goal's `adapt:` section (an `integral` block and its setting, read as `${NAME}`), a goal on `share:`, `mean:` or `variance:` |
| [Anneal](#anneal-a-temperature-cooled-per-step-reheated-on-new-data) | a hand-written cooling schedule; a search that never explores again when new data comes | a goal's `anneal:` section (an `anneal` block and its temperature, read as `${NAME}`) |
| [Champion](#champion-replace-the-winner-only-on-the-same-data) | a winner kept or lost on a luckier data set | a goal's `champion:` section (a materialization folded from the score events; the goal holds the winner's score) |
| [Drift](#drift-reopen-a-met-goal-only-on-a-sustained-shift) | a met goal reopened, and a run started, on one noisy reading | a goal's `drift:` section (a `cusum` block: Page's test on its measure) |
| [Combining goals with gates](#combining-goals-with-gates) | two loops fighting, or one acting when another says not to | an `expr` block over `goal.NAME.off` and `goal.NAME.error` |
| [Stall supervision](#stall-supervision) | a loop that acts for ever against a setpoint it cannot reach (windup) | a goal's `stall: {by, within}`: it reads stuck and closes its gates until its data changes |
| [Conditional goals and several gates](#conditional-goals-and-several-gates) | a goal judged when it does not matter; a block that must wait for two goals, or for one to be met | `while-missed:` on a goal; `goal: {all: [...]}`, `{any: [...]}`, `{name: G, when: met}` on a block |
| [Waiting for a fresh reading](#waiting-for-a-fresh-reading) | a second run before the sensor measured the first (dead time, one round of overshoot) | `goal: {name: G, fresh: true}` |
| [Sampled filters](#sampled-filters) | windows over wall-clock time that change with machine load | `filter`, `difference`, `sample` blocks with `each: {event: T}`, `{runs: B}`, `{rise: S}` |
| [A pool set by a controller](#a-pool-set-by-a-controller) | an on/off gate where the action should be graded (how many at once) | `pool: {now: block.X, most: N}` |
| [Event-based sampling, not timers](#event-based-sampling-not-timers) | a loop that waits on an arbitrary timer, or retries on one | `on: {stock: S, rises-by: N, at-most: D}`, `crosses:` with `until:`, `on: {event: T, after: D, backoff: ...}`, `pacing: auto` |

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
- A goal's `tolerance:` is hysteresis for the goal's *status* (met, missed), and so for every gate on it that has no
  `until:` of its own: the goal reads missed past the setpoint by more than the tolerance and met again only back
  within the setpoint, and its gate turns on and off with it (a goal `<= 4.2` with `tolerance: 0.8` starts its block at
  5.5, keeps it running at 4.5, and stops it at 4.0). It also stops `loop.off` and `loop.holding` from flapping on the
  pages. An `until:` sets the release point instead; the turn-on point stays the tolerance's.

## Anti-windup and stall detection

**A stepped setting.** A program block that steps a setting by its goal's error (a learning rate, a pool size, a
step size) can say its control law in the model instead of in its own code: `gain` (the step per unit of error,
each run: u = u_prev + gain × e, integral action in velocity form), `deadband` (no step while the error is within
± it), `resolution` (the setting rounded to steps of it) and `limits` (`[least, most]`: the setting is kept within
them). The block reads them from its input's `params`, so a tuning accepted later (SPEC §12d) reaches it at its next
run. In velocity form a clamp does not wind up: the setting stops at its limit, and the first error of the other
sign moves it back at once, with nothing stored to unwind. `max:` is a separate limit: the most one run may move.

**A stall.** A loop that keeps acting and never gets the goal back is the commonest failure of a training loop (the
model cannot reach 5%, so it trains for ever). A goal's `stall:` stops it ([Stall supervision](#stall-supervision));
two more things say so:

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

### A cascade observed, not run

modelling3 (docs/MODELLING3.md) drafts a cascade it finds in the record with the same parts, each controller an
`external` block (ergostat observes it, never runs it), on an agent whose `kind:` is the rung its decisions show:

```yaml
goals:
  job-submitted-held: {stock: job-submitted, hold: "<= 4", tolerance: 1}      # the outer: the constant its records carry
  instance-running-held: {stock: instance-running, hold: ">= 3", tolerance: 1} # the inner: the median it was handed
blocks:
  observed-scaler-desired:                 # the scaler: reads the queue, sets the desired count
    type: external
    agent: scaler-desired-controller
    in: goal.job-submitted-held
    out: goal.instance-running-held        # the cascade: it sets the inner goal's setpoint
  observed-group-reconcile:                # the group controller: launches or drains toward it
    type: external
    agent: group-reconcile-controller
    in: goal.instance-running-held
    out: [flow.instance-new-to-requested, flow.instance-running-to-draining]
    identify: {input: stock.instance-running, output: flow.instance-new-to-requested}
```

Each part it adds says `inferred:` (left out above). The inner loop is judged on its decisions held out
(`numbers/loopjudge.py`); the outer waits for the owner in the Inbox.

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

## Adapt: an outer loop on a setting

Most training models are two loops: the inner one does the work, the outer one tunes it. The (1+1)-ES's 1/5 rule steps
the mutation size sigma so that about one child in five is better than its parent. That is integral action on a
setting, stepped once per child scored, and a goal says it in one section: `adapt:` (SPEC §8, *Goal types*). It adds
the setting `sigma` (a stock, and the two-way flow `sigma-steps` that steps it) and an `integral` block,
`one-fifth-success-adapt` (SPEC §9.2), that steps it by `gain × error` once per `child.settled` event. The goal
measures its items itself: `share: child.better` over the last 20. A block reads the setting as `${sigma}`:

```yaml
name: adapt
materializations:
  child:
    query: type.startswith('child.')
    key: n
    fields:
      n: {type: integer}
      better: {type: boolean}
      state:
        values: [made, settled]
    events:
      made:
        when: type == 'child.made'
        n: data.n
        state: "'made'"
      settled:
        when: type == 'child.settled'
        n: data.n
        better: data.better
        state: "'settled'"
stocks:
  children-waiting:
    unit: children
    sensor: {materialization: child, state: made}
flows:
  children-made: {to: children-waiting, unit: children}
  children-settled: {from: children-waiting, unit: children}
goals:
  one-fifth-success:
    share: child.better          # the share of the last 20 children that beat their parent
    over: {last: 20}
    hold: "== 0.2"
    tolerance: 0.05              # the dead band: no step while within it
    adapt:
      setting: sigma             # the setting it owns, a stock: ${sigma}
      unit: sigma
      start: 0.5
      scale: log                 # d ln sigma = gain x error
      gain: -0.2                 # too many better (error < 0): a bigger sigma
      limits: [0.001, 10]
      each: child.settled        # one step per child scored
blocks:
  mutate:
    type: program
    every: 1m
    run: python3 mutate.py --sigma ${sigma}
    in: {sigma: +stock.sigma}     # what the diagrams draw: sigma into the inner loop
    out: flow.children-made
    affects: goal.one-fifth-success   # its children's scores are the goal's measure
  score:
    type: program
    takes: {materialization: child, at: made, to: settled}
    run: python3 score.py
    out: flow.children-settled
```

- Without `each:` it steps once per reading of the goal's measure. `scale: linear` (the default) steps the setting
  itself; `log` steps its logarithm, for a size that must stay above 0 and move by factors.
- `leak: 0.1` with `base: 0.5` returns the setting a tenth of the way to its base each step while the goal holds
  (return to base in band), as a genetic algorithm's mutation size or a cross-entropy width should.
- `resolution: 1` keeps a whole-number setting (a pool size, a batch) whole: the steps add up inside the block, and
  the setting moves (`setting.stepped`) only when its rounded value does.
- `sets: goal.OTHER` in place of `setting:` steps another goal's setpoint: the [cascade](#cascade-loops) said on the
  outer goal.
- `mean: P.FIELD` and `variance: P.FIELD` are the other measures of items (a genetic algorithm holds its diversity
  with `variance:`); `over: {within: 5m}` takes only the items that moved within the time.
- Each step is a `setting.stepped` event about the setting, so its history is in the record; the Blocks view draws
  the adapter as an integral controller of `sigma`, the outer loop.

## Anneal: a temperature cooled per step, reheated on new data

Simulated annealing takes a worse move with a chance that falls as its temperature falls, and the temperature cools by
a factor each step. New data makes the old answer doubtful, so the search should explore again: reheat. A goal says it
in one section, `anneal:` (SPEC §8, *Goal types*). It adds the setting `temperature` (a stock, and the two-way flow
`temperature-steps`) and an `anneal` block, `model-good-anneal` (SPEC §9.2), that multiplies it by `cool` once per
`each` event and adds `reheat` once per `reheat-on` event, kept within `limits`. A block reads it as `${temperature}`:

```yaml
name: anneal
materializations:
  proposal:
    query: type.startswith('proposal.')
    key: n
    fields:
      n: {type: integer}
      state:
        values: [made, judged]
    events:
      made:
        when: type == 'proposal.made'
        n: data.n
        state: "'made'"
      judged:
        when: type == 'proposal.judged'
        n: data.n
        state: "'judged'"
stocks:
  wrong:
    unit: flowers
    sensor: {run: python3 count_wrong.py, every: 1m}
flows:
  fixed: {from: wrong, unit: flowers}
goals:
  model-good:
    stock: wrong
    hold: "<= 5"
    anneal:
      setting: temperature       # the setting it owns, a stock: ${temperature}
      start: 1
      cool: 0.95                 # x0.95 per proposal judged
      each: proposal.judged
      reheat: 0.5                # +0.5 on new data: explore again
      reheat-on: data.changed
      limits: [0.01, 2]
blocks:
  propose:
    type: program
    goal: model-good
    every: 1m
    run: python3 propose.py --temperature ${temperature}
    in: {temperature: +stock.temperature}
    out: flow.fixed
```

- Without `each:` it cools once per reading of the goal's measure.
- Each move is a `setting.stepped` event about the temperature (`why`: cooled, reheated), so its history is in the
  record; a restart starts it from where it was.
- The Blocks view draws `model-good-anneal` as the schedule it is, `T ← 0.95 T once per proposal.judged event; T ← T
  + 0.5 on each data.changed event`, not as a controller of an error.

## Champion: replace the winner only on the same data

A hyperparameter search keeps the best model seen. Comparing a challenger's score on today's data with the winner's on
last week's keeps or loses a winner on a luckier data set. `champion:` keeps one winner, an item of the materialization
`GOAL-champion` folded from the score events, and replaces it only by a challenger scored better **on the same data**
as the winner's last score (replace-if-better). The winner scored again on new data moves to that data, so the next
challengers are compared there. Without a measure of its own, the goal holds the winner's score:

```yaml
name: champion
stocks:
  candidates:
    unit: models
    sensor: {run: python3 count_candidates.py, every: 1m}
flows:
  scored: {from: candidates, unit: models}
goals:
  best-model:
    hold: "<= 0.05"              # the winner's error, measured by the champion
    champion:
      scored: model.scored       # the event of a score
      of: data.model             # what was scored (default data.id)
      data: data.version         # the data it was scored on (default data.data)
      score: data.error          # (default data.score)
      better: lower              # or higher
blocks:
  search:
    type: program
    goal: best-model
    every: 5m
    run: python3 train_and_score.py
    out: flow.scored
    affects: goal.best-model     # its scores are what the champion keeps
```

- The item `best-model` of `best-model-champion` has `winner`, `score`, `scored_on`, `scores` (how many) and
  `replaced` (how many times a challenger won). A challenger scored on other data is not compared; score it again
  once the winner has been scored there.
- With a measure of its own (`stock:`, `query:`), the goal keeps it, and the champion is only the materialization.

## Drift: reopen a met goal only on a sustained shift

A model met its goal and rests. New data comes; one reading of its error is 6% against a setpoint of 5%. That is noise
as often as it is drift, and restarting the training on it wastes a run. `drift:` holds a met goal met until its
measure has shifted for good: a CUSUM (Page's test) sums how far each reading is past the setpoint, less a slack (the
goal's tolerance unless given), and a good reading takes some back. Only when the sum passes `threshold`, with at least
`least` readings in a row past the setpoint by more than the slack (2 unless given), is the goal reopened:
`goal.drifted` is recorded and its blocks act again. While it is missed it is judged as any goal.

```yaml
name: drift
stocks:
  wrong:
    unit: flowers
    sensor: {run: python3 count_wrong.py, every: 1m}
flows:
  fixed: {from: wrong, unit: flowers}
goals:
  model-good:
    stock: wrong
    hold: "<= 5"
    tolerance: 0.5               # the slack: within 0.5 of the setpoint is noise
    drift:
      threshold: 2               # reopened once the excess sums past 2 ...
      least: 3                   # ... over 3 readings in a row past 5.5
blocks:
  train:
    type: program
    goal: model-good
    every: 1m
    run: python3 train.py
    out: flow.fixed
```

- It adds one block, `model-good-drift` (a `cusum`, SPEC §9.2), stepped once per reading of the goal's measure; its
  output is 1 while a drift is found, and the Blocks view draws it as the detector.
- It only holds a met goal met. A goal already missed is judged as any goal, met again only back within its setpoint;
  once reopened, it stays missed until then. Without `drift:`, one reading past the setpoint and the tolerance
  reopens it.
- `each: TYPE` steps it once per event of that type instead of once per reading, on the first reading at or after the
  event: for a measure that is a statistic of a batch (a window of events scored, a generation evaluated) read on the
  clock, so the clock reading one bad batch again never adds to the sum. modelling2's `materializations-hold` is one:
  `drift: {threshold: 0.15, least: 1, each: ergostat.heal.scored}` on the worst written materialization's fall under its
  level (docs/MODELLING2.md).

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

## Stall supervision

`on-delay:` and an alarm say a loop has stalled; `stall:` on the goal also stops it. A goal that cannot be reached (8
mislabelled flowers make "at most 5 wrong" impossible) otherwise keeps its training running for ever: integral windup
against an infeasible setpoint. With `stall:`, a goal acted on (missed, or met with a gate still open to its `until:`)
whose reading has not improved by `by` in `within` runs of the blocks it gates (or over a time) reads **stuck**: `goal.stuck` is recorded with why, and every gate on it closes.
It opens again only when its data changes: its reading moves by `by` (new flowers arrive, a label is fixed), its
setpoint moves, or it is met (`goal.unstuck`, with why).

```yaml
name: stall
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
    stall: {by: 1, within: 5}  # 5 training runs without 1 flower better: stuck, training stops
blocks:
  train:
    type: program
    run: python3 train.py
    goal: model-good
    until: "<= 2"
    out: flow.flowers-corrected
```

- `within:` is a number of runs (`5`), a time (`2h`), or both (`{runs: 5, time: 2h}`, whichever comes first). A time
  is the engine's running time: a host asleep is not counted, nor a gap in the readings past three read intervals. Runs
  are counted as each ends, and judged on a reading that came after the last of them, so a run's own effect is seen
  before it counts against the goal.
- `by:` is in the goal's unit: the least improvement that counts as progress, and the least move of the reading that
  counts as new data. Make it wider than the noise in the reading.
- Stuck is not met: the goal still reads missed (and its `on-delay:` still applies). A block may read
  `goal.model-good.stuck` (1 while stuck) like `.off`: an `alarm` on it, or an escalation gated by it.

## Conditional goals and several gates

A goal judged only while another is missed (`while-missed:`): improving the population's spread matters only while
the model is not good. A machine block may be gated by more than one goal (`goal: {all: [...]}` or `{any: [...]}`),
and by a goal while it is **met** (`{name: G, when: met}`): publish only while the model is good.

```yaml
name: conditional-gates
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "cat wrong.txt", every: 10s}
  labels-doubtful:
    unit: flowers
    sensor: {run: "cat doubtful.txt", every: 10s}
  versions-waiting:
    unit: versions
    sensor: {run: "ls staged | wc -l", every: 10s}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
  doubts-raised: {to: labels-doubtful, unit: flowers}
  doubts-settled: {from: labels-doubtful, unit: flowers}
  versions-staged: {to: versions-waiting, unit: versions}
  versions-published: {from: versions-waiting, unit: versions}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
  labels-trusted:
    stock: labels-doubtful
    hold: "<= 0"
    while-missed: model-good   # doubtful labels matter only while the model is not good
  published:
    stock: versions-waiting
    hold: "<= 0"
blocks:
  train:
    type: program
    run: python3 train.py
    goal: model-good
    out: flow.flowers-corrected
  relabel:
    type: person
    ask: Look again at the flowers marked doubtful
    goal: labels-trusted
    out: flow.doubts-settled
  publish:
    type: program
    run: python3 publish.py
    goal:
      all:                     # both gates open: a version waits, and the model is good
        - published
        - {name: model-good, when: met}
    out: flow.versions-published
```

- `while-missed: G` (or a list): while none of them is missed, the goal reads met (`loop.holding` with `judged: false`)
  and gates nothing.
- Each gate is an `onoff` ergostat puts in front of the block (`keep-published`, `while-model-good-met`), joined by a
  `select` (`gate-publish`: the least of them for `all`, the most for `any`; one unknown closes an `all`). They are
  drawn on the Blocks view as implied, like `keep-GOAL`.
- An `expr` over `goal.NAME.off` (below) still works for anything these do not say.

## Waiting for a fresh reading

A block gated by a goal can run again before the sensor has measured the effect of its last run (dead time), so it
overshoots by one round: a fourth stump, condensing on a stale error. `fresh: true` holds it until the goal's part has
a reading newer than the end of its own last run.

```yaml
name: fresh-reading
stocks:
  flowers-wrong:
    unit: flowers
    sensor: {run: "python3 evaluate.py", every: 1m}
flows:
  flowers-arriving: {to: flowers-wrong, unit: flowers}
  flowers-corrected: {from: flowers-wrong, unit: flowers}
goals:
  model-good:
    stock: flowers-wrong
    hold: "<= 6"
blocks:
  add-stump:
    type: program
    run: python3 add_stump.py
    goal: {name: model-good, fresh: true}   # never a second stump on the error the first one left unmeasured
    out: flow.flowers-corrected
```

- A block that takes items with `fresh: true` takes one at a time, each on a newer reading.
- A machine block already waits for its own flows' stocks to be read again after it acts; `fresh:` adds the goal's
  part, read by whatever sensor reads it (an evaluation on its own clock).

## Sampled filters

A `filter`, `difference` or `sample` block is indexed by a count, not the clock: it samples its input when it starts
and at each `each:`, an event of a type recorded (`{event: TYPE}`), a run of a block ended (`{runs: BLOCK}`), or a
signal turning on (`{rise: goal.G.off}`). SQL windows over time change with how loaded the machine is; these do not.

```yaml
name: sampled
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
  train:
    type: program
    run: python3 train.py
    in: block.still-improving
    out: flow.flowers-corrected
  gained:
    type: difference
    in: stock.flowers-wrong
    each: {runs: train}        # the change over the last 5 training rounds
    lag: 5
  smoothed:
    type: filter
    in: stock.flowers-wrong
    each: {event: epoch.ended} # the mean at the end of the last 3 epochs
    last: 3
  at-miss:
    type: sample
    in: stock.flowers-wrong
    each: {rise: goal.model-good.off}   # what it read when the goal was last missed
  still-improving:
    type: expr
    in: {off: goal.model-good.off, d: block.gained}
    expr: off * (d < 0)        # train while missed and the last 5 rounds took flowers off
    out: block.train
```

- `difference` has no value until it has `lag + 1` samples; `filter` takes `last: N` (a moving mean) or `alpha: A`
  (each sample moves it `A` of the way, an exponential filter).
- Events are counted from when ergostat started, only those written since its last look: the record is never scanned.

## A pool set by a controller

`pool: {now: ...}` may read a built-in block's output, not only a stock: a controller says how many runs go at once
(batch size, candidates per generation, labels asked per round). Its output is rounded down and held within 0 and
`most`; 0 takes nothing new, so the same block is the gate, graded.

```yaml
name: graded-pool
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
materializations:
  flower:
    query: key.startswith('flower/')
    fields:
      state:
        values: [unsure, labelled]
    events:
      unsure:
        when: type == 'flower.unsure'
        state: set('unsure')
      labelled:
        when: type == 'flower.labelled'
        state: set('labelled')
blocks:
  labels-wanted:
    type: proportional
    goal: model-good
    gain: 0.5                  # half a label per flower wrong past the setpoint
    max: 8
  ask-label:
    type: program
    run: python3 ask_label.py
    takes: {materialization: flower, at: unsure, to: [labelled]}
    pool: {now: block.labels-wanted, most: 8}   # as many labels at once as the controller says
    affects: [stock.flowers-wrong]
```

## Event-based sampling, not timers

A block on `every: 2s` waits two seconds whether or not anything happened, and a retry loop on a timer waits an
arbitrary time between tries. Control has two better words for both. **Event-based (Lebesgue) sampling** samples a
signal when it has moved, not when a clock ticks (Åström & Bernhardsson): send-on-delta runs a block once its level has
moved by N, level-crossing as it passes a level. A **delay** (dead time, e^(−sτ)) runs it a fixed time after something
happened, once, and never when nothing did. Ergostat records everything that happens, so most loops inside it need no
clock at all.

When to use which:

- **Poll** (`every:` on a sensor) an outside source that cannot push: a disk, an API, a queue someone else keeps. Its
  level then moves only at its readings, so a level trigger on it is as fast as its sensor, no faster.
- **Trigger on an event** (`on: {event: T}`) or **a level** (`on: {stock: S, rises-by: N}`) for anything ergostat
  records: events, and the stocks counted from them, which are read again as the record is written.
- **A heartbeat** (`at-most:`) is the only clock behind a level trigger: it runs anyway when the level moved, but less
  than N, for that long. It keeps a trickle from starving; it is not a schedule.
- **A delay with backoff** (`on: {event: T, after: 1m, backoff: {factor: 2, cap: 1h}}`) for a retry: the wait grows each
  time the same item fails again, and nothing waits when nothing failed.
- A goal-gated block on a count from events can be left on its `every:` and written `pacing: auto` (SPEC §9.3,
  *Pacing*): its gate is checked again as the count moves, its `every:` the heartbeat.

The worked example: draft a new materialization when 10 new unexplained events have come, and at most every 10 minutes
while any have come at all. The count of unexplained observations is folded from the record, so the drafter runs
within a fraction of a second of the tenth, never on an idle clock, and the events it explains take items out of the
count it rises on: a feedback loop, which `check` passes, not a cycle, which it refuses.

```yaml
name: draft-on-ten
materializations:
  observation:
    query: key.startswith('observation/')
    fields:
      state:
        values: [unexplained, explained]
    events:
      seen:
        when: type == 'observation.seen'
        state: set('unexplained')
      explained:
        when: type == 'observation.explained'
        state: set('explained')
stocks:
  unexplained:
    unit: events
    sensor: {materialization: observation, state: unexplained, every: 1m}
flows:
  arriving: {to: unexplained, unit: events}
  explaining: {from: unexplained, unit: events}
blocks:
  drafter:
    type: program
    run: python3 draft.py
    on: {stock: unexplained, rises-by: 10, at-most: 10m, emits: [observation.explained]}
    out: flow.explaining
```

- `explain` says: *it runs when stock unexplained has risen by 10 since its last run began, and at most 10 minutes
  apart while it moves at all; unexplained is counted from events (materialization observation), so it is seen as they are
  recorded.*
- The Blocks view draws an event-based sampler (Δ = 10) between the count and the block, and a block with `after:` a
  dead time, e^(−sτ), after it.
- A level that wavers about a threshold needs hysteresis: `on: {stock: S, crosses: 80, direction: up, until: 70}` runs
  once as it rises past 80 and not again until it has been back under 70 (`check` refuses a crossing without `until:`
  or `deadband:`).
- The same budget holds as for an event trigger: the depth carried on the record, the breaker (`most:`), and `check`
  refusing a cycle through a level trigger as through an event trigger.
