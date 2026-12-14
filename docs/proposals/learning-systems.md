# Proposal: learning systems, the Iris methods as parts of real control systems

Status: proposal for the owner, 2026-12-03. Nothing here is built. It asks how the generic learning and feedback
methods in the owner's 22 Iris models (`~/chirp/iris_*`, `~/chirp/iris_v3/*`, `research/iris-v2/`) can be used in
real systems: factories, queues, fleets and backlogs that improve themselves over time, each drawn as an ergostat
control system.

Every part named below is marked:

- **exists**: in SPEC or the goal-type library today. Each YAML block marked *checked* passed `ergostat check` as
  written (an isolated `ERGOSTAT_HOME`, 2026-12-03, main at 4c8d0391d); the notes `check` printed are said where they
  matter.
- **pattern**: existing parts put together; nothing new is needed.
- **proposed**: does not exist. Its YAML is a sketch of what it could look like, never run.

## In one page

- **A learning loop is an outer loop.** The Iris models are almost all two loops: an inner loop that does the work and
  an outer loop that tunes it (goal-types.md, *The problem*). The same is true of every real system below. The inner
  loop is a regulator on the work (a queue, a fleet, a stock of failures). The outer loop moves something the inner
  loop reads: a setting, a choice among candidates, a decision rule, or an estimate. Learning is control one level up.
- **Most of the methods are already parts.** `adapt:` covers the 1/5 rule, adaptive gain, the bold driver and every
  "step a number to hold a rate" loop. `anneal:` covers temperatures. `champion:` covers keeping the best candidate.
  `drift:` covers reopening on a sustained shift. The observer (SPEC §9.6) is already an adaptive scalar Kalman filter
  on any stock. List folds and list arithmetic (2026-12-03) carry weight vectors. Active learning is a `takes: order:`
  and a `pool:` set by a controller.
- **Four things are missing as parts**, and they recur across domains: extremum seeking with no setpoint to hold
  (`seek:`, for SPSA and Kiefer–Wolfowitz), successive halving over candidates (`tournament:`, the `funnel` of
  goal-types.md), sampling over discrete choices (`sample:`, cross-entropy), and putting a learned value into force
  safely (a setting through the change pipeline: tried, shadowed, verified, reverted). The first two deserve built-in
  goal types; the third waits for a second real use; the fourth is the most important and is not a goal type at all.
- **Classifiers are roles, not goal types.** Naive Bayes, LDA, prototypes, perceptrons and kNN are decision rules a
  routing or triage role uses. They belong on the rung ladder: a role starts as a person or an AI, a classifier
  program shadows it, and it moves down when it agrees often enough. A goal holds the role's accuracy, `drift:`
  reopens it, and active learning decides which items a person still sees.
- **Nine worked systems** (section 2) span a software factory, a support queue, autoscaling, inventory, a render farm,
  a page drafter, ergostat's own modelling, a personal review queue and a factory of factories.
- **The anti-patterns are the ones that broke things this week**: a learner whose score can be gamed (the modelling
  score rewarded wrong merges), a learner with no stall, a learner that acts on the world without a valve, and a
  learning loop per object.

## 0. What a learning loop is, in ergostat's words

A learning loop is an ordinary control loop whose **plant is another loop**:

```
                 ┌────────────── outer: the learner ──────────────┐
  objective ──▶ (+)─▶ [ learner ] ──▶ setting / choice / rule ──▶ │
                 ▲                                                ▼
                 │                 ┌──── inner: the regulator ────┐
                 │   setpoint ──▶ (+)─▶ [ controller ] ─▶ valve ─▶ [ the work ] ──┬──▶ y
                 │                 ▲                                              │
                 │                 └──────────────── sensor ◀─────────────────────┤
                 └──────────────────── score (a sensor of the inner loop) ◀───────┘
```

What the learner moves decides which part it is:

| The learner moves | What it is in ergostat | Examples | Part |
|---|---|---|---|
| a number the inner loop reads | a **setting**: a stock a goal type owns, read as `${NAME}` | a step size, a WIP limit, a batch size, a target utilisation | `adapt:`, `anneal:` (exists); `seek:` (proposed) |
| the inner loop's setpoint | a **cascade**: `out: goal.X`, or `adapt: {sets: goal.X}` | the utilisation target an SLO sets | exists |
| which candidate is in force | a **champion**: one item, replaced only by a better score on the same data | a build strategy, a dashboard, a reorder policy | `champion:` (exists); `tournament:`, `sample:` (proposed) |
| how a role decides | a **decision rule** on a lower rung, moved down the ladder | a router, a triager | `moving:` (exists) and the classifier as the owner's program |
| what the loop believes the world is | an **estimate**: a sensor-side filter, never an actor | demand, a true queue depth | the observer (exists); a richer filter (proposed) |

Four rules hold for every learning loop, whatever its method:

1. **It acts through a valve or not at all.** A learner may change a setting, a champion or a model change. It never
   changes the world (invariant 2): the inner loop's valve does, with the limits the owner wrote. A learned setting
   stays inside `limits` the owner declared; the limits are never learned.
2. **Every move is an event.** `setting.stepped`, a score, a `ladder.compared`: the learner's history is in the record,
   so it can be replayed, verified and reverted (invariant 10).
3. **It has a stall.** A learner that cannot improve its score must stop, say where it is stuck, and wait for its data
   to change (`stall:`), like any loop that spends.
4. **Its score is not its only judge.** What admits a learned change must include something the learner did not
   optimise (section 3, *anti-patterns*).

## 1. The method families as reusable control parts

### 1.1 The families, and what each is in control terms

| Family | Methods (from the 22) | Control role | Written today as | Verdict |
|---|---|---|---|---|
| **Integral adaptation** | (1+1)-ES's 1/5 rule, evolution strategies' sigma, adaptive gain (Rprop, bold driver), GA diversity | integral action on a setting, to hold a rate or a spread at a setpoint | `adapt:` (exists) | done |
| **Schedules** | simulated annealing; SPSA's decaying gains | an open-loop schedule, reset by an event | `anneal:` (exists) | done |
| **Change detection** | (all of them, to rest and wake) | Page's CUSUM: reopen a met goal on a sustained shift | `drift:` (exists) | done |
| **Replace-if-better** | hyperparameter search's champion, random restarts, the best of a population | a latch on the best candidate scored on the same data | `champion:` (exists); `argmin`/`argmax`/`top` folds (exist) | done |
| **Extremum seeking** | SPSA, Kiefer–Wolfowitz, gradient where no gradient is computed | dither, measure either side, demodulate, integrate: climb a measure that has a best value and no setpoint | pattern (iris_v3/spsa: seeded draws for the dither, an emit block for the update, a list fold as the integrator) | **new goal type `seek:`** |
| **Racing** | successive halving (hyperparameter search) | many candidates on a small budget, the best share promoted to a larger one | pattern (iris_v3/hyperparameter_search: a `rung` and a `trial` materialization, about 100 lines) | **new goal type `tournament:`** |
| **Distribution search** | cross-entropy, genetic, population ES | a distribution over candidates moved toward the ones that paid | pattern (iris_v3/cross_entropy: `ewma` of lists over the elite) | **`sample:` for discrete choices, later** |
| **Estimation** | Kalman, least squares (recursive), the innovation test | an observer: what the world is, from noisy readings and a model | the observer on stocks (exists: `observe: true`, `stock.X.estimate`); list folds for a filter's state | **extend the observer, not a goal type** |
| **Prototype and linear classifiers** | nearest centroid, LVQ, kNN, perceptron, passive-aggressive, LDA, naive Bayes | a decision rule: the controller of a routing or triage role | the owner's program, its sufficient statistics folded (`fold: add`, `mean` of lists) | **a role on the ladder, no goal type** |
| **Ensembles** | AdaBoost, random forest | several decision rules voting; boosting reweights where the vote is wrong | a `select` over numeric votes; candidates in shadow; `champion:` over ensembles | **pattern** |
| **Active learning** | uncertainty sampling | spend the scarce sensor (a person) where the rule is least sure | `takes: order:` by margin, `pool: {now: block.X}` from a controller on accuracy | **pattern** |

### 1.2 Which deserve goal types

A method earns a built-in goal type when all four hold:

1. **It recurs across domains**, not only in Iris.
2. **It has state a block keeps between steps** (an integrator, a phase, a rung), which otherwise takes a program or
   fifty lines of materializations.
3. **It draws as a textbook block** on the Blocks view (invariant 13): an integrator, a schedule, a detector, a
   latch.
4. **It needs no program**: built-in blocks only, so nothing outside ergostat runs.

| Candidate | 1 | 2 | 3 | 4 | Recommendation |
|---|---|---|---|---|---|
| `seek:` (extremum seeking) | yes: target utilisation, batch size, suite trigger size, a dispatcher's slot count, a poll interval with a cost | yes: the probe phase, the last two readings, the step count | yes: the classic extremum-seeking loop (dither, demodulator, integrator) | yes | **build** |
| `tournament:` (successive halving) | yes: dispatcher settings, test selections, model choices, page recipes, modelling's own search | yes: rungs, budgets, promotions | yes: a funnel (the goal page already has `goal G \| funnel`) | yes | **build**, after a prototype as an owner's goal type |
| `sample:` (cross-entropy over discrete choices) | perhaps: page recipes, brief templates, model tiers | yes: the probabilities | yes: a distribution updated by the elite | needs a weighted draw (`choice()`, below) | **wait** for a second real use; `tournament:` and `champion:` cover most |
| `estimate:` (a Kalman filter on a reading) | yes | yes | yes | yes | **not a goal type**: an estimator is a sensor (invariant 2: sensors measure, never act), and a goal type says how a goal is held. Extend the observer instead (section 5) |
| classifiers | yes | the statistics are folds already | as a decision block, yes | no: the rule is the owner's | **no goal type**: a role and its rung |
| ensembles, boosting | rarely needed beyond `champion:` | | | | **pattern** |
| active learning | yes | no: `order:` and `pool:` say it | yes | yes | **pattern** |

### 1.3 The existing goal types, as used outside Iris

These are in `ergostat/library/goal-types/` and SPEC §8 *Goal types* (exists).

| Type | Adds | Real uses (section 2) |
|---|---|---|
| `adapt:` | a setting (a stock and its two-way flow `NAME-steps`) and an `integral` block; `sets: goal.X` for a cascade; `leak`, `base`, `resolution`, `limits`, `each` | a WIP limit, the number of builders, a target utilisation set by an SLO, an active-learning budget |
| `anneal:` | a temperature setting and an `anneal` block, cooled per `each`, reheated per `reheat-on` | how far a policy search reaches; reheated when demand shifts |
| `champion:` | a materialization `GOAL-champion` folded from score events, replaced only on the same data | the best test selection, reorder policy, page recipe, build strategy |
| `drift:` | a `cusum` block that reopens a met goal on a sustained shift | a router's accuracy, a triage's agreement, flakiness, a model's kept share |

A goal carries **one** goal type (`check`: `two-goal-types`). Annealing a search *and* keeping its champion is two goals
(section 2.4 does this); that is right, since they hold two different measures.

### 1.4 The proposed goal types

**`seek:`, extremum seeking** (proposed). For a measure with a best value and no level to hold: cost per request,
minutes of suite per hour of main kept healthy, total wait in a render farm. The goal's `hold:` says when it is good
enough, as any goal: while the goal is met the seeker rests; while it is missed the seeker climbs. With a scalar
setting it is Kiefer–Wolfowitz (probe each side in turn); with `size: N` it is SPSA (all N at once along a random ±1
direction). It adds a setting and a built-in `seek` block:

```yaml
# proposed: not in SPEC
goals:
  cheap-enough:
    auxiliary: cost-per-request        # lower is better; the hold says when to stop climbing
    hold: "<= 0.0020"
    tolerance: 0.0002
    stall: {by: 0.0001, within: {runs: 40}}
    seek:
      setting: target-utilisation      # a setting, read as ${target-utilisation} (or `sets: goal.X`: a cascade)
      start: 0.6
      limits: [0.4, 0.85]              # the owner's bounds: never learned
      probe: 0.03                      # c: how far either side it probes
      gain: 2                          # a: the step per unit of the measured slope
      decay: spall                     # a_k = a/(k+1)^0.602, c_k = c/(k+1)^0.101; or none
      settle: 10m                      # how long each probe is held before its reading counts
      each: {runs: scale}              # or: hold each probe for `settle`
      pause-while-missed: [fast-enough]   # a constraint: the seeker holds while this goal is missed
```

The `seek` block runs a small state machine (probe up, read, probe down, read, step) and records each move as
`setting.stepped` with `why: probe+ | probe- | step`. The Blocks view draws it as the textbook extremum-seeking loop:
a dither added to the setting, the measure multiplied by the dither (the demodulator), and an integrator. `decay`
reheats (k back to 0) on `goal.drifted`. `pause-while-missed` is how a seeker on cost is kept from buying cost with
latency: it never probes while the latency goal is missed.

**`tournament:`, successive halving** (proposed; goal-types.md called it `funnel` and left it waiting for the
modelling comparison). Candidates are items of a materialization the owner names; a trial is one candidate run for a budget
by a block the owner names, which says a score. The type adds what iris_v3/hyperparameter_search wrote by hand: a
`GOAL-rung` materialization (what each rung admits, how many finished, its verdict due), the trial's rung and budget as
fields, and two emit blocks (judge: promote the best 1/`keep`, stop the rest; crown: the last rung's best, said as a
score event a `champion:` goal can take).

```yaml
# proposed: not in SPEC
goals:
  best-dispatch:
    hold: "<= 12"                      # the crowned candidate's mean wait, minutes, on replay
    tournament:
      candidates: dispatch-setting     # a materialization the owner writes: one item per candidate (its settings as fields)
      trial: replay-dispatch           # the owner's block: takes a candidate, runs it for ${budget}, says the score
      scored: trial.scored
      score: data.mean_wait
      better: lower
      open: 27                         # candidates a bracket opens
      keep: 3                          # each rung keeps the best third ...
      budget: {first: 30, grow: 3}     # ... and gives it three times the budget (minutes of replay)
      crowned: dispatch.crowned        # the event the last rung's winner is said as (a champion's `scored:`)
```

It can be prototyped today as an **owner's goal type** (`goal-types: {tournament: ./goal-types/tournament.yaml}`),
since a type file may add materializations and emit blocks (SPEC §8, *Goal types*). That prototype is the right first step:
it moves iris_v3/hyperparameter_search's rung machinery into one reusable file, and shows whether the parts are right
before they become a built-in.

**`sample:`, a distribution over discrete choices** (proposed, later). The setting is a choice among named options; a
materialization keeps a probability for each (`ewma` of lists, which exists); each `each` event draws the next choice and
records `setting.drawn`; the elite's choices pull the probabilities toward them; `floor:` keeps every option alive.

```yaml
# proposed: not in SPEC
goals:
  drafts-kept:
    share: draft.kept
    over: {last: 50}
    hold: ">= 0.6"
    sample:
      setting: recipe                  # read as ${recipe}: one of the options
      options: [table-first, chart-first, diagram-first, sentence-first]
      reward: data.kept                # read from the `each` event
      each: draft.judged
      elite: 0.2                       # the best fifth of the last window pulls the probabilities
      rate: 0.1                        # how far, each step
      floor: 0.05                      # no option below this: keeps exploring
```

It needs one expression function that does not exist, a weighted draw (`choice(options, weights)`, seeded like
`random()`). Until a second system needs it, `tournament:` with a small `open:` and `champion:` cover the same ground.

### 1.5 Classifiers as roles that move down the ladder

A classifier is not how a goal is held; it is how a **role decides**. The role (route a ticket, classify a failure,
choose a component for a page) is a block. Who fills it is an agent with a rung (invariant 4). The classifier is the
cheapest candidate on the ladder below the AI or the person that does the work today:

| Rung | The router or triager is | Its evidence |
|---|---|---|
| person | the lead reads each item | the record of their decisions: the training labels |
| AI | a session reads the item and decides | its runs kept as inputs and outputs (SPEC §10: 200 kept per role) |
| narrow AI | a cheap model with a fixed answer set | agreement in shadow |
| program | naive Bayes, LDA, nearest centroid, a perceptron, fitted on the record | agreement in shadow, then accuracy against later truth |
| rule | a lookup on one or two fields (the role drafter's `rule.py`, which exists) | 95% of kept runs reproduced |
| retired | nothing: the decision is no longer needed | shown as a success |

What exists: `moving: {to, phase, sample, within}` on the role's block (assist, shadow, approval, check), the
comparison of everything a run makes (events, drafts, actions), and the role drafter that writes a rule or a program
candidate from 20 kept runs (SPEC §10). What the owner writes: the classifier program itself. Its sufficient statistics
can be folded by ergostat (naive Bayes's sums with `fold: add`, a centroid with `mean` of lists, a perceptron's weights
with list `add` on each mistake: iris_v3/naive_bayes has no program at all), so the program is small and its model is
in the record. What does not work yet is counting what it decides from those folds (gap G2 in section 5).

**Ensembles** (pattern). Several candidates on one role are several programs; their votes are numbers a `select` or
`expr` block combines (`pick: max` of scores, or a weighted sum). Boosting's reweighting is a fold on the training
items' `weight` field, written by the candidate's own refit. A forest or a boosted ensemble is one more candidate under
`champion:`, scored on the same held-out items as the single rule it would replace.

**Active learning** (pattern, checked in section 2.2). The person is the scarce sensor. A program `takes:` the items
the rule is unsure of, `order: margin` (least sure first), into a state a person block is gated on, as many at once as
a `proportional` controller on the accuracy goal says (`pool: {now: block.labels-wanted}`). Accuracy short of its
setpoint asks more; met, it asks none.

## 2. A gallery of nine learning systems

Each system says what is measured, the objective, safety, how it improves, how its roles move down the ladder, and what
is declared and what inferred. The YAML marked *checked* passed `ergostat check`; long models are cut to the parts
that matter, said where.

### 2.1 The software factory: builders tuned, test selections raced, failures triaged

The factory is docs/FACTORY.md's: requests become changes, builders push them, the full suite drains the commits it
has not covered, and failures on main are fixed. Three learning loops sit on its regulators.

```
  OUTER 1 (adapt)       share of pushes needing no fix ──▶ builders-at-once ──▶ pool of brief (inner: changes flow)
  OUTER 2 (champion)    each selection strategy replayed on the same commits ──▶ the selection in force
  ROLE (ladder)         failure ─▶ classify (AI) ── shadowed by ── classify-nb (program) ─▶ kind
                                     ▲ refit-nb while triage-right misses; drift reopens it
```

*Checked* (cut: the `change` and `failure` materializations and the flows are left out; the whole file is 125 lines):

```yaml
budget: {daily: 5, max-cost: 0.5}

agents:
  coordinator: {kind: ai, description: the session that briefs builders}
  triager: {kind: ai, description: "reads a failing test's log and says flaky, environment or real"}
  triage-nb: {kind: program, description: "naive Bayes over a failure's signature words, refitted from settled failures"}
  selector: {kind: program, description: replays test-selection strategies on pushed commits}

goals:
  clean-pushes:
    description: nine in ten pushed changes need no fix after; the number of builders at once moves to keep it
    share: change.clean
    over: {last: 30}
    driven-by: [-stock.changes-building]
    hold: ">= 0.9"
    tolerance: 0.03
    adapt:
      setting: builders-at-once
      unit: builders
      start: 2
      gain: -20                # 0.05 under 0.9: one builder fewer; over it: one more
      limits: [1, 6]
      resolution: 1
      each: change.judged
  triage-right:
    description: "the triage's kinds agree with what the rerun or the fix showed, 19 times in 20"
    share: failure.agreed
    over: {last: 50}
    driven-by: [+stock.failures-new]
    hold: ">= 0.95"
    tolerance: 0.02
    drift: {threshold: 0.1, least: 3, each: failure.settled}
  best-selection:
    description: "the test selection that would have caught the most later full-suite failures, on the same commits"
    hold: ">= 0.95"
    champion: {scored: selection.scored, of: data.strategy, data: data.commits, score: data.caught, better: higher}

blocks:
  brief:
    type: program
    agent: coordinator
    takes: {materialization: change, at: requested, to: [building]}
    pool: {now: block.clean-pushes-adapt, most: 6}     # the setting, as its integral block says it
    run: python3 brief.py
    out: flow.changes-briefed
    affects: goal.clean-pushes
  classify:
    type: ai
    agent: triager
    takes: {materialization: failure, at: new, to: [classified]}
    prompt: prompts/classify.md
    goal: failures-classified-fast
    out: flow.failures-classified
    moving: {to: classify-nb, phase: shadow, sample: 1}
  classify-nb:
    type: program
    agent: triage-nb
    takes: {materialization: failure, at: new, to: [classified]}
    run: python3 triage_nb.py
    out: flow.failures-classified
  refit-nb:
    type: program
    agent: triage-nb
    goal: {name: triage-right, fresh: true}
    run: python3 triage_nb.py --refit
    affects: goal.triage-right
  replay-selections:
    type: program
    agent: selector
    on: {event: suite.finished, emits: [selection.scored]}
    run: python3 replay_selections.py
    affects: goal.best-selection
```

| | |
|---|---|
| **Measured** | each change's `clean` (no fix followed it once the full suite ran); each failure's `agreed` (a rerun or the fix confirmed its kind); each selection's catch rate on the commits since the last full run |
| **Objective** | as many builders as quality allows; the selection that catches the most for its cost; a triage that is right |
| **Safety** | `limits: [1, 6]` and `resolution: 1` on builders; the AI budget fails closed; the triager acts only by classifying (its kind starts nothing on the world); selections are scored on history, never by skipping tests live; `drift:` never reopens triage on one bad failure |
| **Improves by** | builders stepped once per change judged; a challenger selection replaces the champion only on the same commits; the classifier refitted while its agreement misses |
| **Down the ladder** | classify: AI, with naive Bayes in shadow; then approval, then alone; the AI kept for logs the program is unsure of (a confidence gate, as 2.2). The selector and the builder pool were never AI |
| **Declared / inferred** | all of it declared; modelling3 on a copy infers the coordinator's own informal loops (FACTORY.md §3) and should then recognise these as declared |

`check` said what a reader of this model should know: `triage-right` was **missing feedback** until `refit-nb` acted
for it (a classifier's accuracy goal needs something that improves the classifier, or `drift:` only reports); and the
two halves fell into **two clusters with no link** (`system-splits`), which is true: the triage and the builder pool
share nothing but the factory's name, and could be two systems.

The suite trigger (`on: {stock: commits-unverified, rises-by: 5}`) is the other knob worth learning: a smaller N runs
more suites and keeps main red for less time. That trade has a best value and no setpoint, so it is `seek:` (proposed)
on an auxiliary such as suite-minutes per day plus a weight times hours red. Today `rises-by` is a literal; it would
need to read a setting (gap G9).

### 2.2 A support queue: a router trained on the lead's labels, asking where it is unsure

Tickets arrive; a naive Bayes router sends each to a team and says its margin (log-odds over its second choice). A
ticket under the margin is unsure; the least sure are put to the lead, as many as an accuracy controller asks. Every
label is training data. *Checked* (whole, 120 lines; the materializations are cut here):

```yaml
parameters:
  sure-margin: {value: 2.0, description: "log-odds between the router's first and second team: under it, the ticket is unsure"}

goals:
  routed-right:
    description: nine in ten of the labelled tickets were routed where the lead put them; reopened only on a sustained fall
    share: ticket.right
    over: {last: 200}
    hold: ">= 0.9"
    tolerance: 0.02
    driven-by: [+stock.labels-given]
    drift: {threshold: 0.1, least: 3, each: ticket.labelled}
  few-asked:
    description: at most five tickets wait for the lead
    stock: tickets-asked
    hold: "<= 5"
    tolerance: 2
    stall: {by: 1, within: 1d}

blocks:
  route:
    type: program
    agent: router                                  # kind: program
    on: {event: ticket.opened, emits: [ticket.routed]}
    run: python3 route.py
    out: [flow.tickets-routed, flow.tickets-doubted]
  refit:
    type: program
    agent: router
    on: {stock: labels-given, rises-by: 20, at-most: 1d, emits: []}
    run: python3 refit.py
    affects: goal.routed-right
  labels-wanted:                                   # the active-learning budget
    type: proportional
    goal: routed-right
    gain: 100                                      # 0.05 short of 0.9: five labels at once
    max: 10
  put-to-lead:
    type: emit                                     # an emit block (an event rule): no program runs
    takes: {materialization: ticket, at: unsure, to: [asked], order: margin}
    pool: {now: block.labels-wanted, most: 10}
    emit: {event: ticket.asked, data: {id: key}}
    out: flow.tickets-put
  label:
    type: person
    agent: lead
    ask: "Label the tickets waiting for you: ergostat event --add ticket.labelled --data '{\"id\": ..., \"team\": ...}'"
    goal: few-asked
    out: flow.tickets-labelled
```

The ticket's `routed` kind puts it in `unsure` when `data.margin < param['sure-margin']`; its `labelled` kind sets
`right: data.team == item.guess`. A second materialization, `label`, keeps one item per label so `labels-given` only grows.

| | |
|---|---|
| **Measured** | the share of labelled tickets the router got right (`share:` over the last 200 labelled); how many wait for the lead |
| **Objective** | 90% routed right, with as few of the lead's minutes as that takes |
| **Safety** | the router changes only a ticket's team (no customer-facing action); the lead's queue is capped (`few-asked`, its `stall:`); `drift:` reopens only on a sustained fall; refits are paced by labels, not a clock |
| **Improves by** | refit every 20 labels; more labels asked while accuracy is short, none while it holds; the labels asked are the most informative ones (least margin first) |
| **Down the ladder** | the lead routes everything (person) → the router assists, then routes alone above the margin (program) → a rule for the teams a keyword always decides (the role drafter's `rule.py`) → the lead retired from routing, kept as the label source for the unsure tail |
| **Declared / inferred** | the router, the goals and the margin are declared; `sure-margin` could be `estimate: true` (fitted from the record, SPEC §7b) or held by `adapt:` on the share asked; the teams are data |

Section 4 shows this same system at three stages of maturity.

### 2.3 Capacity: an estimate of demand, a cascade from latency to utilisation, a seeker on cost

A web service's replicas are scaled by a program. Its queue depth is read every 15 s, noisy and late by a scrape. The
inner loop holds utilisation at a target; the outer loop moves the target to keep p95 latency under 300 ms. *Checked*
(whole):

```yaml
name: capacity

agents:
  scaler: {kind: program, description: sets the replica count from the estimated queue and the utilisation target}

stocks:
  queue:
    unit: requests
    description: requests waiting for a replica (read every 15 s; noisy, and late by a scrape)
    sensor: {query: {source: promql, promql: 'sum(queue_depth{app="web"})'}, every: 15s, description: the load balancer's queue depth}
    observe: true                       # the observer: an adaptive scalar Kalman estimate between and across readings
  replicas:
    unit: replicas
    description: replicas serving
    sensor: {query: {source: promql, promql: 'sum(replicas_ready{app="web"})'}, every: 15s, description: ready replicas}

flows:
  arriving: {to: queue, unit: requests, description: requests arriving (the disturbance)}
  served: {from: queue, unit: requests, description: requests the replicas serve}
  replicas-launched: {to: replicas, unit: replicas, description: replicas the scaler starts}
  replicas-stopped: {from: replicas, unit: replicas, description: replicas the scaler stops}

auxiliaries:
  utilisation:
    unit: share
    description: busy share of the replicas over the last minute
    sensor: {query: {source: promql, promql: 'avg(rate(busy_seconds_total{app="web"}[1m]))'}, every: 15s, description: busy share}
    driven-by: [+stock.queue, -stock.replicas]
  latency-p95:
    unit: ms
    description: the 95th percentile of response time over five minutes
    sensor: {query: {source: promql, promql: 'histogram_quantile(0.95, sum by (le) (rate(latency_ms_bucket{app="web"}[5m])))'}, every: 1m, description: p95 latency}
    driven-by: [+auxiliary.utilisation]

goals:
  fast-enough:
    description: "the outer loop: p95 latency at most 300 ms; it moves the inner loop's utilisation target"
    auxiliary: latency-p95
    hold: "<= 300"
    tolerance: 30
    stall: {by: 20, within: 2h}
    adapt:
      sets: goal.busy-enough           # a cascade: it steps the inner goal's setpoint
      gain: 0.0005                     # each reading (1m) 100 ms too slow: the target drops by 0.05
      limits: [0.3, 0.85]
  busy-enough:
    description: "the inner loop: utilisation held at its target (set by fast-enough), no replica idle for nothing"
    auxiliary: utilisation
    hold: "== 0.6"
    tolerance: 0.05
    on-stale: hold                     # never scale on a reading that stopped

blocks:
  scale:
    type: program
    agent: scaler
    goal: {name: busy-enough, fresh: true}
    in: {queue: +stock.queue.estimate, doubt: +stock.queue.uncertainty, utilisation: +auxiliary.utilisation}
    run: python3 scale.py
    max: 4                             # at most 4 replicas a step
    out: [flow.replicas-launched, flow.replicas-stopped]
    affects: goal.fast-enough
```

Three loops, three speeds: the observer corrects its estimate at every reading (15 s); the scaler acts on each fresh
reading; the outer `adapt:` steps the target once a minute. The inner loop is several times faster than the outer
(CONTROL-PATTERNS, *Cascade loops*).

The cascade holds latency, but it never asks whether 0.6 was cheap. That is the next loop, and it has no setpoint:
the cheapest target that keeps latency met. With `seek:` (proposed), a third goal on `cost-per-request` probes the
target either side and climbs downhill, with `pause-while-missed: [fast-enough]` so it never buys cost with latency,
and `sets: goal.busy-enough` in place of `adapt:`'s (one of the two owns the setpoint; the other is then a constraint).

| | |
|---|---|
| **Measured** | queue depth (estimated), utilisation, p95 latency; with `seek:`, cost per request |
| **Objective** | latency held; then cost minimised under it |
| **Safety** | the valve's `max: 4` a step; `limits: [0.3, 0.85]` on the target; `on-stale: hold`; `fresh: true` so the scaler never acts twice on one reading; `stall:` on the outer loop (an SLO no target can meet stops moving the target and says so) |
| **Improves by** | the estimate's gain adapts to how well the flows predict the queue; the target follows latency; the seeker (proposed) finds the cheapest target under it |
| **Down the ladder** | the scaler is a program from the start; in aws-sim the handover experiment first observed the simulator's own controllers (phase A), then replaced one with a declared loop (examples/aws-sim/README.md, *The handover experiment*). Learning comes after the handover, never before |
| **Declared / inferred** | modelling3 infers the HPA's cascade from aws-sim's records as `external` blocks (CONTROL-PATTERNS, *A cascade observed, not run*); the owner's own loop is declared beside it; `goal.process` (gain, time constant, dead time) can be identified from the record (SPEC §12d) and the inner loop's gain tuned from it |

### 2.4 Inventory: a policy search annealed, its champion kept, put in force by a change

The bench's `inventory` system (research/materialization-inference/bench/dyngen.py): orders ship from stock or are
backordered; a review orders up to S when the position is at or below s. The policy (s, S) is learned by replaying
proposed policies on the last four weeks of recorded demand. *Checked* (cut: the materializations, stocks and flows):

```yaml
parameters:
  reorder-point: {value: 40, description: "s: order when the position falls to this (the policy in force)"}
  order-up-to: {value: 120, description: "S: order up to this position (the policy in force)"}

goals:
  service:
    description: "the regulator's goal: 95 in 100 orders ship from stock"
    share: order.from_stock
    over: {last: 200}
    driven-by: [+stock.on-hand]
    hold: ">= 0.95"
    tolerance: 0.02
  best-policy:
    description: "the learner's goal: the cheapest policy replayed on the same weeks of demand, at most 80 a day"
    hold: "<= 80"
    stall: {by: 2, within: {runs: 200}}
    champion: {scored: policy.scored, of: data.id, data: data.weeks, score: data.cost, better: lower}
  search-cools:
    description: "the search's temperature: cooled per policy scored, reheated when demand shifts"
    mean: policy.cost
    over: {last: 20}
    hold: "<= 80"
    anneal: {setting: temperature, start: 1, cool: 0.97, each: policy.scored, reheat: 0.5, reheat-on: demand.shifted, limits: [0.02, 2]}

blocks:
  review:
    type: program
    agent: reorder-review              # kind: rule
    goal: service
    every: 1d
    run: python3 review.py --s ${param.reorder-point} --S ${param.order-up-to}
    out: flow.ordered
  propose:
    type: program
    agent: policy-search               # kind: program
    goal: best-policy
    every: 10m
    run: python3 propose.py --temperature ${temperature}
    in: {temperature: +stock.temperature}
    out: flow.policies-proposed
  replay:
    type: program
    agent: policy-search
    takes: {materialization: policy, at: proposed, to: [scored]}
    run: python3 replay_policy.py --weeks 4      # never orders anything: a simulation on recorded demand
    out: flow.policies-scored
    affects: [goal.best-policy, goal.search-cools]
  adopt:
    type: program
    agent: policy-search
    on: {event: policy.scored, emits: []}
    run: python3 adopt.py --margin 0.05          # proposes the champion's (s, S) as the parameters, once 5% better
```

| | |
|---|---|
| **Measured** | service (share of orders shipped from stock); each proposed policy's replayed cost a day (holding plus backorders) |
| **Objective** | the cheapest policy that keeps service; the regulator holds service with whatever policy is in force |
| **Safety** | proposals are replayed, never ordered; the champion is only compared on the same weeks; the policy changes the world only through the review's purchase orders, whose size the owner can bound; `stall:` stops a search that finds nothing better in 200 replays |
| **Improves by** | annealed neighbourhood search around the champion; reheated when demand shifts; a 5% margin before the policy in force changes |
| **Down the ladder** | the review is a rule from the start; the search is a program; the person (a buyer) only appears if the owner wants policy changes held for them |
| **Declared / inferred** | the policy is declared (parameters); in the bench the outer controller (`supply/plan.target`) is in the record, and modelling3 should find it as a cascade before anyone writes this model |

`check` found the two weak points of this design, and both are gaps (section 5):

- **One goal type per goal**: annealing the search and keeping its champion had to be two goals (`two-goal-types` was
  the first error). That is right: they hold two measures.
- **The learner and the regulator have no link** (`system-splits`, 0 links between the clusters). The policy goes into
  force as a model change (`adopt.py` proposes new parameter values), so nothing on the diagram connects the search
  to the review it tunes. A champion whose winner is a **setting** the review reads (gap G7) would draw the outer
  loop where it is, and a setting put into force through the change pipeline (gap G6) would shadow, verify and revert
  it.

`tournament:` (proposed) fits the same system better than annealing once there are many policy families (order-up-to,
fixed quantity, periodic review): open 27 policies on one week of replay, keep the best third on three weeks, and so on.

### 2.5 A render farm: dispatcher settings raced on replays of the farm's own record

The farm of examples/modelling3-farm (and the bench's `farm`): jobs wait in a backlog; a dispatcher admits them into
20 slots every 5 minutes. Its settings are a candidate: the slot limit, the order (oldest first, shortest first, fair
by artist), whether a long job may be pre-empted. Each candidate is judged by replaying a recording of the farm's real
arrivals with the candidate dispatching (the replay mode being built: `ergostat run --replay FILE --fast --seed N`,
the engine on a virtual clock, deterministic for a seed).

```
  arrivals (recorded) ─▶ replay(candidate, budget) ─▶ trial.scored {mean_wait, cost}
                              ▲                              │
   tournament: 27 on 30 min ──┘── best 9 on 90 min ── best 3 on 270 min ── crowned ─▶ champion ─▶ settings in force
```

Today (pattern): the `trial` and `rung` materializations of iris_v3/hyperparameter_search, copied and renamed: the rung's
state worked out from `admits`, `finished` and `judged`; a `judge` emit block taking trials `order: [mean_wait]`
promoting or stopping; a `crown` emit block; a `champion:` goal on the crowned score. About 100 lines.

With `tournament:` (proposed): the goal in section 1.4, and the owner writes only the candidates and the trial block:

```yaml
# proposed: the tournament section is not in SPEC; the rest exists
materializations:
  dispatch-setting:
    description: one candidate set of dispatcher settings
    query: type.startswith('dispatch-setting.')
    key: id
    fields:
      id: text
      slots: integer
      order: {values: [oldest, shortest, fair]}
      preempt: boolean
    events:
      drawn: {when: "type == 'dispatch-setting.drawn'", "...": data}
blocks:
  replay-dispatch:
    type: program
    description: replays the newest recording with this candidate dispatching, for the trial's budget
    takes: {materialization: dispatch-setting, at: queued, to: [trained]}   # states the tournament adds
    pool: 2
    run: python3 replay_dispatch.py --minutes ${budget}
```

| | |
|---|---|
| **Measured** | each trial's mean wait and slot-hours on replay; live, the backlog's age and the slots in use |
| **Objective** | the least mean wait for the slots paid for |
| **Safety** | trials never dispatch real jobs; a replay is a copy of the model in its own home and its own VictoriaMetrics; the champion goes live only through the change pipeline (G6) and is reverted when the live backlog's age regresses in the verify windows |
| **Improves by** | a bracket when the live goal drifts (`drift:` on backlog age) or the arrivals' mix changes; the champion refit on the newest recording first, a bracket only if that is not enough (iris_v3/hyperparameter_search's fast and slow loops) |
| **Down the ladder** | the dispatcher is a program; what moves down is the *tuning*: an owner who retuned it by hand each quarter is replaced by the tournament |
| **Declared / inferred** | modelling3 found the dispatcher's loop in the farm's record by itself (a goal `>= 20`, 39 minutes at speed 1); the tournament tunes the declared dispatcher that replaced it |

### 2.6 The page drafter: recipes raced on the owner's own questions, kept by what the owner keeps

ergostat's page designer drafts a page for a question (`pages: ask` and `pages: auto`, page-designer.md §6a and §6b),
recording each question as an `ergostat.question` with what was drafted and what was kept. Its readings include
`kept-share` and `regenerations-per-kept`. The owner's rule is that a page is judged by understanding at a glance
through implicit signals (the same question asked again, turns in a session), never by speed or time on the page.

```
  OUTER (drift)        kept-share over the last 50 questions ──▶ reopens the recipe search on a sustained fall
  OUTER (champion)     each recipe replayed on the same 20 past questions, scored by a held-out judge ──▶ recipe in force
  INNER                a question ──▶ draft (AI, then program, then rule) ──▶ the owner keeps it, edits it or asks again
```

Sketch (not checked: it reads ergostat's own `ergostat.question` items, whose fields are not yet a goal's `share:`):

```yaml
# a sketch on existing parts; the field names on ergostat.question are assumptions
goals:
  drafts-kept:
    share: ergostat.question.kept
    over: {last: 50}
    hold: ">= 0.6"
    tolerance: 0.05
    drift: {threshold: 0.15, least: 3, each: ergostat.question.answered}
  best-recipe:
    hold: ">= 0.7"
    champion: {scored: recipe.scored, of: data.recipe, data: data.questions, score: data.score, better: higher}
```

| | |
|---|---|
| **Measured** | live: kept, edited, regenerated, the question asked again with no page kept; offline: each recipe's drafts on the same past questions |
| **Objective** | the owner understands at a glance: fewer regenerations per kept page, fewer questions asked twice |
| **Safety** | drafts are pages, never actions; the AI budget (`ai-daily`, `pages-daily`); a page the owner saved is never replaced unasked; the offline judge is **not** the live objective (below) |
| **Improves by** | recipes (prompt, component order, how much text) raced offline; the champion live; `sample:` (proposed) over the component for a shape once the choices are many |
| **Down the ladder** | already designed: lint rules, programs choosing components by shape, a decision checklist for the screenshot review, retired pages (page-designer.md §3) |
| **Declared / inferred** | the recipes are declared; which questions recur is inferred from use |

This is the system most exposed to a gameable objective. An AI judge that scores drafts can be pleased by drafts that
please AI judges. So the judge that ranks recipes offline is a sensor, and the live owner signals (kept, asked again)
are what `drift:` watches; a recipe that wins offline and loses live is reverted.

### 2.7 ergostat's own modelling: the search's proposers as these families

Modelling is a learning system that learns a model. The joint structure search (joint-structure-search.md §7.1 and
§16) already casts the 22 families as proposers and schedulers, and the change pipeline (SPEC §12e3) is its judge:

| Family | Its role in the search | State |
|---|---|---|
| annealing | the tolerance for a worse change in a shadow branch, cooled per step | built (`Anneal`, the default scheduler: 40 bits cooled by 0.7) |
| genetic | a population of change sets, crossover by union | built (`Population`) |
| kNN, nearest centroid, LVQ | the key proposer: fields ranked by their nearest labelled prototypes, moved toward keys that paid | built (`proposers.py`, *keys*) |
| least squares | a surrogate that screens loop and part moves before the judge | built |
| successive halving | candidate changes on a short span, the best on a longer one | left for later (§16) |
| Kalman | each candidate's bits as an estimate with a variance, decided when small | a template (`modelling_kalman`), not in the search |
| SPSA, Kiefer–Wolfowitz | a law's gains, a loop's lag and deadband, as continuous parameters | left for later |
| cross-entropy | a distribution over move types | left for later |

As a control system it already has the shape this proposal asks of every learner: the proposers propose, the judge
disposes on held-out record, the change pipeline shadows, rate-limits (the churn budget, a goal `churn-bounded`),
verifies and reverts. What the goal types would add is that the schedulers become visible parts: the annealing
temperature a setting on the Blocks view (`anneal:`), halving over candidate changes a `tournament:` whose rungs are
spans of record, and the churn budget `adapt:`ed against the verify windows' regression rate.

The lesson from this system is the anti-pattern of section 3: the bits score rewarded wrong merges and low-cardinality
keys (seven strategy builders found it, 2026-12-02), so every strategy that climbed it faithfully got worse. A learner
is only as good as the score it climbs, and that score must be checked by something it does not climb (here: the
truth files of the bench, and the coherence checks).

### 2.8 A personal review queue: the WIP limit adapted

A person reviews colleagues' changes. Too many open at once and each takes longer; too few and requests wait. The
limit is a setting; the goal is that four in five reviews finish within a working day of being started. *Checked*
(whole, cut to the goals and blocks):

```yaml
agents:
  me: {kind: person, description: the person whose review queue this is}

goals:
  on-time:
    description: four in five reviews done within a working day of starting; the work-in-progress limit moves to keep it
    share: review.on_time
    over: {last: 20}
    driven-by: [-stock.reviews-open]
    hold: ">= 0.8"
    tolerance: 0.05
    adapt:
      setting: wip
      unit: reviews
      start: 3
      gain: -10               # 0.1 short of 0.8: one review fewer at once
      limits: [1, 6]
      resolution: 1
      leak: 0.1               # while on time, back towards 3
      each: review.done
  open-cleared:
    description: I work on the reviews I have open until none is
    stock: reviews-open
    hold: "<= 0"

blocks:
  pull:
    type: program
    description: lets the oldest waiting review in while fewer than wip are open (no program runs)
    takes: {materialization: review, at: requested, to: [started]}
    pool: {now: block.on-time-adapt, most: 6}   # the setting wip, as its integral block says it
    emit: {event: review.started, data: {id: key}}
    out: flow.reviews-pulled
  review:
    type: person
    agent: me
    ask: Finish the reviews you have open
    goal: open-cleared
    out: flow.reviews-finished
    affects: goal.on-time
```

| | |
|---|---|
| **Measured** | whether each review finished within 8 working hours of starting |
| **Objective** | reviews on time with as much taken on as that allows |
| **Safety** | the limit is between 1 and 6, whole; it returns to 3 while on time (`leak`), so a good week does not ratchet it up; the person is only asked, never acted for |
| **Improves by** | one step per review done; Little's law does the rest (fewer open, each shorter) |
| **Down the ladder** | the pull is a rule (an emit block) from the start: the person's own "should I start another?" moved down a rung on the first day. The reviewing itself stays the person's |
| **Declared / inferred** | declared; the person's actual working hours (when `on_time` is fair) are a disturbance worth estimating |

`pool: {now: stock.wip}` was refused by `check` (`stock wip has no sensor`): a setting is read by `pool:` through its
integral block (`block.on-time-adapt`), not as its stock. A small papercut (gap G8).

### 2.9 A factory of factories: ergostat improving the factory that improves ergostat

Three levels, each a factory whose product is the level below's improvement:

| Level | Its work | Its learner | Its judge |
|---|---|---|---|
| 1. the product | the owner's systems (2.1 to 2.8) run | each system's own learning loops | its goals, on the live record |
| 2. the factory | changes to ergostat's code (docs/FACTORY.md) | builders-at-once (`adapt:`), test selection (`champion:`), triage (ladder) | main healthy, regressions open, the full suite |
| 3. the factory's model | changes to `dev/v2/ergostat.yaml` itself: pool sizes, prompts, brief templates | modelling3 on the factory's record, and the factory's own `adapt:`/`champion:` loops | the change pipeline: shadow, verify against `main-healthy` and `regressions-open`, revert |

This is supervisory control, not a cascade: level 3 does not set level 2's setpoints, it changes level 2's *structure*
and *settings*, and every such change is a model change through the change pipeline (FACTORY.md §4.6: apply the churn
budget to what the factory writes to its own model). The outer level must be the slowest: level 2 learns per change
(minutes to hours), level 3 per verify window (days). A level that learns faster than the one under it can settle
chases noise.

The owner's own goals stay above all three: the AI cap and the protections of FACTORY.md §6 (one suite at a time,
the home guard, no employer names) are never adapted by any level.

## 3. Composition patterns

### 3.1 An outer learning loop tuning an inner regulator

The common case (2.1, 2.3, 2.8). The inner loop holds the work; the outer loop holds a rate or a quality by moving a
setting the inner reads (`adapt:`), or the inner's setpoint (`adapt: {sets: goal.X}`, or a block's `out: goal.X`).

- The inner loop is several times faster (its sensor's `every:`, its runs). An outer loop stepped per inner event
  (`each:`) cannot outrun it.
- The inner loop's goal has `fresh: true` on its block, so the outer loop's step is measured before the inner acts again.
- The outer goal has `stall:`; the inner goal has its own. Two stalls, two reasons said.

### 3.2 A learner proposing and a judge disposing

The learner never writes what is in force. It proposes; something it did not optimise judges; the change pipeline
puts it in force in steps.

| Stage | Exists for modelling's structure changes | For a learned setting or policy |
|---|---|---|
| tried | the judge, on the record after | a replay of the candidate (2.4, 2.5) |
| in shadow | `shadow-windows` windows | the candidate runs beside the incumbent, deciding but not acting (`moving: {phase: shadow}` for a role) |
| dry run | the whole-model dry run | `check` on the model with the setting |
| written | within the churn budget | **proposed (G6)**: a setting change classed and costed like any change |
| verified, reverted | `verify-windows` windows; reverted by policy when inferred | **proposed (G6)**: the live goal over the verify windows against the incumbent's |

### 3.3 Shadow tournaments before live switches

Race many candidates offline on replays (cheap, deterministic, no world actions), crown one, then shadow the crowned
one live against the incumbent before it acts. 2.5 is the full form: `tournament:` offline, `champion:` across
brackets, the change pipeline live. The deterministic replay (`--seed`) makes two candidates comparable on exactly
the same arrivals, which is what `champion:`'s same-data rule needs.

### 3.4 Estimators feeding controllers

The estimator is a sensor: it measures and never acts (invariant 2). The controller reads the estimate and its
uncertainty (`in: {q: +stock.queue.estimate, doubt: +stock.queue.uncertainty}`), and may act more gently when unsure.
The estimator's innovations are evidence: five in a row past three standard deviations record `model.disagrees`, a
finding modelling takes up (SPEC §9.6). A residual is never silently ignored (invariant 7).

### 3.5 Classifiers moving down the ladder

The role is fixed; who fills it moves (invariant 3). A classifier enters as a candidate in shadow, earns approval, then
acts alone, and returns a phase on drift (`ladder.returned`). Each step is an Inbox decision with evidence (agreement
over the sampled runs), answered by policy under `accept: all` (the owner's rule: no approvals for what is undoable).
The tail the classifier is unsure of stays with the rung above (a confidence gate: 2.2).

### 3.6 Hierarchies of factories

A factory that improves a factory (2.9) is supervisory: the upper level changes the lower one's structure and settings
through the change pipeline, never its setpoints directly, and is slower than it. The owner's protections are outside
every level.

### 3.7 Anti-patterns

| Anti-pattern | What goes wrong | Instead |
|---|---|---|
| **A learning loop per object** | a goal and a setting per ticket, per job, per weight: a switch per object, no rate law, a model that grows with the record (MODELLING-WELL.md, *Aggregate, not per object*; `check`'s `one-object-loop`) | one loop on a count or a share across the objects; a list-valued setting where each element must differ (gap G1) |
| **A learner that acts on the world without a valve** | a tuner that resizes a fleet itself, a classifier that closes tickets | the learner moves a setting; the inner loop's valve acts, within the owner's `limits` and `max` |
| **An objective that can be gamed** | the learner climbs its score and the score stops meaning what it meant: the modelling bits score rewarded wrong merges (2026-12-02); an AI judge pleased by drafts that please AI judges | a second measure the learner does not climb admits its change (a held-out judge, the live goal in the verify windows, a truth file); `pause-while-missed` on the goal it could sacrifice |
| **A learner with no stall** | integral windup against a setpoint no setting can reach: a search that runs for ever, spending | `stall:` on every learning goal; `limits:` on every setting |
| **Comparing on different data** | a challenger kept or lost on a luckier week | `champion:` (same data only); replays seeded the same |
| **Learning faster than the loop it tunes can settle** | the outer loop chases the inner's transients | `each:` an event of the inner loop's completion; `fresh: true` |
| **Learning the limits** | the owner's bounds drift with the learner's success | limits, caps and protections are declared and never adapted |

## 4. Iterative improvement, as a process for the person building the model

The same support queue (2.2) at three stages. Each stage is a valid model; each is reached from the last by a change
the owner can read.

**Stage 1: a declared regulator, observed.** The lead routes everything. The goal holds the queue; `stall:` says when
the lead cannot keep up. A program router is declared as the candidate and assists: when the lead opens an Inbox
entry, it suggests and its decision is shown after the lead answers (`ladder.compared`). Nothing is learned yet, but
every routing is now a label. *Checked*:

```yaml
goals:
  routed-quickly:
    description: at most three tickets wait for a team
    stock: tickets-new
    hold: "<= 3"
    tolerance: 2
    stall: {by: 1, within: 4h}

blocks:
  route:
    type: person
    agent: lead
    ask: Route the new tickets to their teams
    goal: routed-quickly
    out: flow.tickets-routed
    moving: {to: route-nb, phase: assist}       # the program suggests, the lead decides
  route-nb:
    type: program
    agent: router                               # kind: program
    description: "the candidate: naive Bayes's team for each new ticket (run only by the move)"
    run: python3 route.py
    out: flow.tickets-routed
```

What to watch: the agreement reading on the role's page ("matched 41 of 50"), per team. Stay here until there are
enough labels to fit on (a few hundred) and agreement is high on the common teams.

**Stage 2: the learner in shadow, then with approval.** The router decides every ticket in shadow; its agreement is
recorded per run. Then approval: it routes, and the lead approves or corrects (`ladder.approved`,
`ladder.corrected`). A correction is a label. A goal on agreement with `drift:` is added now, so the move can return
on its own.

**Stage 3: the learner earns its way to live; the person moves to the tail.** The router routes alone above its
margin; the lead sees only the unsure tickets, as many as the accuracy controller asks; refits come from the labels.
This is the whole model of 2.2. From here the next moves are smaller: `sure-margin` held by `adapt:` on the share
asked (so the lead's load is a setpoint, not a constant), a rule drafted for the teams a keyword always decides, and a
second candidate (LDA, or an ensemble) raced against the router under `champion:` on the same held-out labels.

| | Stage 1 | Stage 2 | Stage 3 |
|---|---|---|---|
| Who routes | the lead (person) | the lead, the router deciding beside them | the router (program); the lead for the unsure tail |
| What learns | nothing; labels accumulate | agreement is measured | the router refits; the margin and the asks adapt |
| What says it works | `routed-quickly` met | agreement over 20 compared, rising | `routed-right` met; `few-asked` met; no drift |
| What brings it back | `stall:` | a drop returns the phase (`ladder.returned`) | `drift:` reopens accuracy; a regressed setting is reverted (G6) |

The same three stages fit every system in section 2: declare the regulator and observe it; add the learner in shadow
(a candidate, a replay, a tournament offline); let it earn its way to live through the change pipeline; then move the
roles that remain down the ladder.

## 5. What's missing to make this real

### 5.1 The gaps

| # | Gap | Found in | Recommendation | Size |
|---|---|---|---|---|
| G1 | **Goals per item**: a goal type holds one setting for the whole goal. Rprop keeps a step size per weight; a population keeps a sigma per candidate. `per: item` exists, but only for the worst item's age or a group's count | iris_v3/adaptive_gain (15 weight items, each its own law) | Not a goal per item (the per-object anti-pattern). A **list-valued setting**: `adapt: {setting: steps, size: 15}` with a list measure, stepped element by element (list arithmetic and list folds already do the arithmetic) | medium |
| G2 | **Folding a computed cross-item field**: a field that reads `item(...)` is never folded, so what a classifier decides from folded statistics cannot be counted by a stock or SQL. This is why scoring and classifying stay Python | iris_v3/spsa, naive_bayes, one-plus-one, annealing | Keep "never folded" (it would go stale). Let an **emit block read the taken item's computed fields** as the dispatcher already works them out for `where:`, so a block with no program says `flower.scored {guess}` as an event, and the fold is of that event (honest: what was decided, when) | small to medium |
| G3 | **An event moving an unkeyed item**: an event about a flower cannot move the model (unkeyed) to `updated` | iris_v3/spsa | Mostly closed: an emit block started by the event (`on: {event: flower.reviewed}`) may say an event about another item (`item: "'model/iris'"`). Say so in CONTROL-PATTERNS; key the model if it needs the broadcast | small (docs) |
| G4 | `seek:` | 2.1, 2.3, 2.5; iris_v3/spsa, kiefer_wolfowitz | a built-in `seek` block and goal type (section 1.4) | medium |
| G5 | `tournament:` | 2.4, 2.5, 2.6, 2.7; iris_v3/hyperparameter_search | prototype as an owner's goal type first, then built-in (section 1.4) | medium to large |
| G6 | **A learned setting put into force safely**: the change pipeline carries only modelling's structure changes. A learned policy or setting goes live as a raw parameter change, unshadowed and unverified | 2.4, 2.5, 2.6, 2.9 | A `setting` class in the change pipeline: costed, shadowed where it can be, verified against the goals the setting affects over `verify-windows`, reverted by policy. `adapt:`'s small steps stay outside it (they are the loop itself); a step change from a champion goes through it | medium |
| G7 | **A champion's winner as a setting**: the winner is an item field, so the inner loop cannot read it as `${NAME}`, and the diagram shows the learner and the regulator unlinked (`system-splits` on 2.4) | 2.4 | `champion: {..., sets: SETTING}` (or `fields:` naming which of the winner's fields become settings), put into force through G6 | small to medium |
| G8 | A setting is not readable by `pool: {now: stock.SETTING}` (`check`: no sensor); `adapt:`'s `each:` takes an event type only, though its `integral` block takes `{runs: BLOCK}` | 2.3, 2.8 | let a setting's stock be read where a block's output is; pass `each:` through as the block takes it | small |
| G9 | **Literal knobs a learner would move**: `on: {rises-by: N}`, `until:` and a few others take literals, not `${NAME}` or `param.X` (`until:` is R8, still open) | 2.1; iris_v3/spsa | let them read a parameter or a setting | small each |
| G10 | **Extend the observer**: a scalar Kalman per stock, with the flows as its model. Missing: an estimate of an auxiliary (demand, a rate) with a level-and-trend model, and `estimate`/`uncertainty` of such a part | 2.3; iris_v3/kalman | `observe: {model: level \| level-trend, ...}` on stocks and auxiliaries; not a goal type | medium |
| G11 | A **weighted draw** for discrete choices | `sample:`; cross-entropy over a discrete set | `choice(options, weights)`, seeded like `random()` | small |
| G12 | **A learner that judges itself**: nothing says when a learning goal's only judge is the score it climbs | 2.6, 2.7 | a `check` finding: a goal with a goal type whose measure is folded only from the learner's own block's events, with no other goal gating what it puts in force | small |
| G13 | **A learner with no stall**: `check` does not note a goal with `adapt:`, `anneal:` or (later) `seek:` and no `stall:` | all | a `check` note, as `onoff-no-hysteresis` is | small |

### 5.2 A phased plan

Each phase ends with an example that runs, checked against `examples/` and the replay mode being built (`ergostat run
--replay FILE --fast --seed N`, the engine on a virtual clock: the same recording, code and seed give the same model).
Deterministic replays are what make a learning loop testable: a test can assert that the learner converged to the
same setting, in the same number of steps, on the same recording.

| Phase | What | Example that proves it | Test |
|---|---|---|---|
| 0 (docs) | CONTROL-PATTERNS gains the patterns of section 3: active learning, a classifier on the ladder, an estimate feeding a controller, a champion of policies replayed; G3 written down | the support router (2.2) as a CONTROL-PATTERNS model (the page's test checks every model on it) | `tests/test_control_patterns_doc.py` |
| 1 (small) | G8, G9, G12, G13, G2 | iris_v3/spsa's scoring moved out of `score.py` into an emit block (G2), as a copy in `research/` | `check` findings on purpose-written models; the copy's replay converges as v3's did (57 steps, published) |
| 2 | `seek:` (G4) | `examples/aws-sim` with the capacity cascade (2.3) and a seeker on cost per request, on a recording of the simulator | on replay: the target settles within its limits, latency stays met, cost falls; the same seed gives the same steps |
| 3 | `tournament:` (G5), owner's type first, then built-in; G7 | `examples/modelling3-farm`: dispatcher settings raced on replays of `farm_stream.py --record` (2.5) | the crowned setting beats the farm's own dispatcher's mean wait on a held-out recording; identical across two seeded runs |
| 4 | settings through the change pipeline (G6) | the bench's `inventory` (2.4) with the policy as a champion setting, shadowed and verified live in a replay | a deliberately worse policy is reverted by policy within the verify windows |
| 5 | G1, G10, G11 and `sample:` if a second use has appeared | iris_v3/adaptive_gain on a list setting; the page drafter's recipes (2.6) if the owner wants it | replays converge; the list setting draws as one setting on the Blocks view |

Each phase pushes on its own. Phases 2 and 3 are the ones that change what people can build; phase 4 is the one that
makes it safe to leave running.

## 6. Open questions for the owner

| # | Question | Recommendation |
|---|---|---|
| 1 | Build `seek:` and `tournament:` as built-in goal types? | Yes, both, `seek:` first: today it can only be written as a whole hand-built model (iris_v3/spsa, 158 lines of YAML and two programs), and it recurs in capacity, factories and farms. `tournament:` as an owner's goal-type file first, then built in |
| 2 | Call it `tournament:` or keep goal-types.md's `funnel:`? | `tournament:`: it says what the owner sees (candidates compete). Its goal page draws the funnel |
| 3 | Is an estimator a goal type (`estimate:`) or a sensor's section? | A sensor's: extend the observer (`observe:` on stocks and auxiliaries). A goal type says how a goal is held; an estimator holds nothing (invariant 2) |
| 4 | Should ergostat ship classifiers (naive Bayes, LDA) as built-in blocks? | No. A classifier is the owner's decision rule on a rung (invariant 12: nothing of its own accord). ergostat folds its statistics, measures its accuracy, shadows it and moves it down the ladder |
| 5 | Is a learned setting going live a world action that waits for the owner? | No: a setting is inside the model, so under `accept: all` it goes live by policy through the change pipeline (G6), recorded and reverted on regression. What acts on the world is still the inner loop's valve, within limits the owner wrote; those limits are never learned |
| 6 | May a learning loop's objective be scored by an AI judge? | As a sensor, yes; as the only judge, no. Pair it with a live signal the owner produces (kept, corrected, asked again) and let that signal's `drift:` revert what the AI judge chose (G12 says when it is missing) |
| 7 | Per-item learning: allowed? | As a list-valued setting under one goal (G1), yes; as a goal and a loop per item, no (the per-object anti-pattern) |
| 8 | Which gallery systems should become examples in `examples/`? | Three, each with a recording for replay: the support router (2.2, with a small ticket simulator), capacity on aws-sim (2.3), and the render farm tournament (2.5). Together they exercise active learning and the ladder, a cascade with an estimator and a seeker, and a race on replays |
| 9 | Should the factory (2.1) adopt these loops before the factory v2 model of FACTORY.md exists? | No: FACTORY.md's phases 1 and 2 first (record the real factory, the first two declared loops); the learning loops are its phase 4, after the handover |
