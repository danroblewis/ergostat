# Proposal: CI/CD as a control model, with bisection native to it

Status: **proposal** (2026-12-04), for the owner to read. Nothing here is built. Each YAML sketch says whether it is
**today** (checked against docs/SPEC.md, with the section) or **proposed**.

The owner: *"A lot of things in CI/CD could be modeled and carried out by ergostat. We would want to let it support
both: a model that can be used to track an external, non-ergostat CI/CD control system, but if we are building our own
CI/CD within ergostat, and use ergostat for control, then we could do that."* And: *"We used to try adding things like
git commit bisection, or 'work unit' bisection, to find out which commit broke it. This sounds like something that
could exist in ergostat as well, instead of in programs or scripts. Native to the control model, in the control
model."*

Scope: CI/CD itself. That is the merge gate, landing, verification, bisection, revert, release and deploy. Intake,
implementation and review (where changes come from and how they are judged before they land) are the factory
proposal's: [software-factory-control-model.md](software-factory-control-model.md), being written beside this one. This
document takes a change at the point it asks to land.

Read with: [docs/FACTORY.md](../FACTORY.md) (the factory revised), [dev/README.md](../../dev/README.md) (the old
factory as built), [CONTROL-PATTERNS.md](../CONTROL-PATTERNS.md), [goal-types.md](goal-types.md),
[learning-systems.md](learning-systems.md), [resident-agents.md](resident-agents.md), [supervisor.md](supervisor.md),
and examples/aws-sim/README.md, *The handover experiment*.

## In one page

- **The old factory's CI/CD is about 2,800 lines of Python** (`dev/bin/queue.py` 1,437, `verify.py` 741, `batches.py`
  318, `landing.py` 152, `halves.py` 137). Almost all of it is *control*: when to test, what to test together, how to
  find the change that broke it, when to give up, what to revert. Only a small part *acts*: build a tree, run the
  tests on it, merge, revert, move a ref, push. In ergostat the control goes into the model (stocks, goals, triggers,
  item states, a new goal type) and the acting stays in six small programs, each a valve of about 5 to 40 lines with no
  decision in it (§1).
- **Bisection becomes a goal type, `bisect:`** (§2). It attaches to the goal whose miss it explains ("the tip's tests
  pass", "p95 latency under 300 ms"). It takes the suspects as the items of a materialization in a state, in order, between
  the last known-good point and the first known-bad one. It probes them through a valve the owner names, several
  prefixes a round as `halves.py` does, with repeats and a quorum for noisy probes. It marks the culprit as an item
  state, and a revert valve takes it from there. An unknown probe result never counts as a pass. It works the same for
  commits, deploys and config changes; only the probe differs.
- **Merge first, verify after** is goals and level triggers over aggregate stocks: lines landed and not verified, and
  the age of the oldest. "Verified" is an item state, and the verified ref is the newest change in it (§3).
- **Two modes, one model** (§4). *Observe* an outside CI (GitHub Actions, Jenkins): its runs are a materialization, its
  gates and retries are `external` blocks, read-only. *Own* it: the same stocks and goals, with ergostat's valves. In
  between, the **handover**: one controller at a time, compared against the outside system on the same measures, as
  the aws-sim handover compared ergostat's ReplicaSet loop with the simulator's (93.0% against 94.5% availability).
- **Judgement calls go to a resident integrator** (§5): an ambiguous culprit, a revert that conflicts, two fixes for
  one failure. Rules first, the AI for what the rules leave, and each answer it gives is evidence for the next rule.
- **The honest part** (§8): this is harder than it looks. Bisection assumes a failure that stays once it starts, a
  probe that is repeatable, and a history that holds still. Real CI breaks all three. The old Python learned its edge
  cases from incidents (main red for 2.5 hours on 2026-11-22; five full runs in 75 minutes for one batch). The plan
  starts with `bisect:` alone, on a simulated history in replay, where every one of those cases can be planted and
  scored, before any real git is touched.

## 0. The words

| Word here | In ergostat's terms |
|---|---|
| **change** | an item: one unit of work that lands on the mainline (a commit, a merge, a pull request: the owner's materialization decides). Not a "task": ergostat ships no unit of work (invariant 1); the CI/CD model names one because it needs one, as any owner's model does |
| **tree** | the files at one point, built from a base and a list of changes. Never an item of its own: a tree is what a probe is run on, named by its base and its list |
| **the mainline** | the branch everyone builds on (`main`) |
| **probe** | one check on one tree: a test run, a replay, a canary. A valve: it acts (it builds and runs), and its result is measured |
| **verified** | a state of a change: a full check passed on a tree that holds it |
| **culprit** | a state of a change: bisection found it to be the first change in order whose tree fails |
| **escape** | a culprit found after it landed: a regression that reached the mainline |
| **flake** | a test whose result on one tree varies from run to run. A disturbance (invariant 7): no valve controls it, and it is measured |

## 1. What the old factory's CI/CD did, as control mechanisms

The table reads each mechanism in `dev/bin` as a control part. The right-hand column is what is left as a program: a
valve that acts and decides nothing.

| # | The mechanism (where) | What it is in control terms | In the model | What stays a program (valve) |
|---|---|---|---|---|
| 1 | Take a batch: approved gaps in rank order, each dry-merged onto the batch so far; conflicts skipped (queue.py `picks()`) | a dispatcher taking queued work, with a feasibility check | `takes: {materialization: change, at: approved, order: rank}` (today, §9.5); the batch size a `pool:` | `ci-tree`: build base + changes with `git merge-tree`, print the tree or the conflicting change |
| 2 | Stacks land whole, bottom-up (queue.py `stack()`) | precedence; an all-or-nothing group | a precedence relation `stacked_on` and `unblocked: true` (today); "take a whole stack" is missing (§7, G5) | none |
| 3 | Batch size halved after a run that settled nothing; cap cleared once one is (run/queue.json `cap`) | an adaptive setting on a success rate | `adapt:` on `share: batch.first_green` stepping the pool (today, §8 *Goal types*) | none |
| 4 | Quick check before landing (verify.py `quick`: imports, changed tests, a smoke set) | the inner, fast gate | a probe valve run on the batch's tree, its result an event | `ci-test`: run named tests, or a named suite, on a tree, in the container; print pass, fail or unknown with counts |
| 5 | Red with 1 to 3 named tests that pass alone twice: lands as a flake (`excusable()`, `excused()`) | a disturbance filter: a noisy measurement repeated before it is believed | `bisect:`'s `repeat:` and `quorum:`, and the `flake` materialization's fold (§3.4) | `ci-test` again |
| 6 | Before blaming a gap, run the failing tests on main itself (`on_main()`, bisect-tests-main-itself) | check the reference before blaming the input | `bisect:`'s `check-good: true`; a red good end ends the bisection `base-red` | none |
| 7 | Main red holds the queue until its tests pass there (`main_red()`) | an interlock | an operating state `freeze` tripped by a goal (today, §9.5 *Operating states*) | none |
| 8 | Failing tests run on every prefix at once; first red prefix is the culprit (`land()`, `halves.run_all`) | a parallel search | `bisect:` with `width: 4` | none: the search is the goal type's; each probe is `ci-test` |
| 9 | No named test: split in two halves, stacks kept whole, each run in full on half the CPUs (`halves.split`, `share`) | the same search with a costlier probe | `bisect:` with `width: 1` (halves) and `keep-whole: stacked_on` | none |
| 10 | A time allowance; past it, only what a green run proved lands (`allowance()`, `Late`) | a budget on the search | `bisect:`'s `budget:`; an exhausted search ends `undecided` and the goal reads stuck | none |
| 11 | Verify when the lines merged since `verified` reach 1,500, or the oldest is 2 h old, or after a revert, or when asked (verify.py `due()`) | a send-on-delta trigger with a heartbeat | two aggregate stocks and two goals (§3.1); `on: {event: change.reverted}` for "after a revert" (today) | none |
| 12 | Wait for the load interlock before a round (`verify.room`) | an interlock | the goal `machine-quiet` as a gate (`goal: {all: [...]}`, today); compute pools (§12k) | none |
| 13 | Green moves `refs/heads/verified` by compare-and-swap; each gap gets `verified_sha` (verify.py `green()`) | a state change, and the one act that publishes it | changes move to `verified` (an item state, §3.2) | `git-move-ref`: `git update-ref REF NEW OLD`, about 5 lines |
| 14 | Red: bisect the window, built without merges reverted later in it (`first_red`) | the search, on a window | `bisect:` with `exclude: {state: reverted}` | none |
| 15 | Try the culprit alone on the verified commit (`verify_confirmed`) | confirm before acting | `bisect:`'s `confirm: alone`; the result is a field on the culprit | none |
| 16 | Revert it and every merge stacked on it, newest first, under the queue's lock (verify.py `revert()`) | the corrective action, with a closure over dependents | the revert valve takes culprit items; dependents by the relation (§3.3) | `git-revert`: revert the named merges newest first with trailers, as one commit each; print the new tip |
| 17 | Push the reverts as the queue's own; denied, put main back and hold (verify.py `ask`, `denied`) | an act on the world, and its failure | a gated action `git-push` (today, §12k); `ergostat.action.denied` trips `freeze` | `git-push`: a fast-forward push, the action's command |
| 18 | A gap coming back has its reverts undone first (`reapplied()`) | the inverse of a correction | a step of the land valve, not a decision | inside `ci-tree` (about 10 lines) |
| 19 | Reverts found in history are escapes (escapes.py over `This reverts commit`) | a sensor | a collector over the first-parent history, saying `change.landed` and `change.reverted` | `git-log` collector, about 40 lines (§7, G1) |
| 20 | Flake fixed after 5 consecutive green runs naming it PASSED (flakes.py `green()`) | a debounced state change | the `flake` materialization's fold: `green_passes: add(1)`, reset on `flake.seen`, state worked out at 5 | none |
| 21 | The error budget sets the check level (block `error-budget`) | an outer loop on how much checking | the `error-budget` block (today, §9.2) or the cascade in §3.5 | none |
| 22 | The landing measures: main-still-minutes, batch-first-green, gaps-landed-per-hour (landing.py) | sensors | stocks and auxiliaries from materializations: `measure: oldest`, `share:`, `entering: ... over: 1d` (today) | none |
| 23 | Held with an intervention when it cannot tell (`hold()`) | a stuck loop asking a person | `bisect:` ends `undecided`; the goal reads stuck with its why; a judgement goes to the resident (§5) | none |

Six valves, together about 150 lines: `ci-tree`, `ci-test`, `git-move-ref`, `git-revert`, `git-push` (an action) and
the `git-log` collector. None of them chooses what to test, when to test, or what to blame. That is the whole point of
the move: today a reader must read 2,800 lines of Python to know why main was reverted; in the model, the reason is a
goal's miss, a bisection item with its rounds, and a culprit with its evidence, each on a page.

**What does not fit the model, said plainly.** Some of that Python is not control and should not pretend to be:
cleaning up worktrees a killed run left (`halves.sweep`), naming containers so a stop can kill them, the allowlists
that keep a delete inside its folder. These are the valves' own hygiene and stay in the valves. A valve that leaves a
mess is a broken valve, not a control problem.

## 2. Bisection as a native primitive: `bisect:`

### 2.1 Goal type, template or block: the choice

| Option | For | Against |
|---|---|---|
| a `uses:` template | exists today | a template is a whole subsystem instanced under a name (goal-types.md, *Goal types as plugins*). Bisection is not a subsystem: it is how one goal is restored |
| a new block type alone | small | it has no place to keep the search's items, and nothing ties it to the goal whose miss it explains |
| **a goal type, `bisect:`** | it attaches to the goal it serves, lives in that goal's system, and may add materializations, stocks and blocks (SPEC §8, *Goal types*), each marked `made-by: goal.G (bisect)` (invariant 11) | it needs one new built-in block type for the narrowing |

**Decision: a goal type.** A bisection answers one goal's question: *this goal was met at the last good point and is
missed now; which change made it so?* That is "how the goal is held" in exactly the sense `adapt:` and `drift:` are.
The type adds one built-in block, `bisect` (a rule: computed by ergostat from the model alone, as `integral` and
`cusum` are), and two materializations. It can be prototyped first as an **owner's goal type** (`goal-types: {bisect:
./goal-types/bisect.yaml}`), with the narrowing as a small program, before it is a built-in (§8, stage 1).

### 2.2 The YAML

```yaml
# proposed: the bisect section and the bisect block type are not in SPEC; the rest exists today
goals:
  tip-tests-pass:
    stock: failing-tests-tip                 # tests failing on the newest full run: a count, never 0/1
    hold: "<= 0"
    bisect:
      suspects:                              # what may have broken it: items of a materialization, in order
        materialization: change
        state: [landed]                      # changes in these states are suspects
        order: seq                           # the order they took effect (a field; first-parent position)
        good: verified                       # the last known-good point: the newest item in this state
      exclude: {state: [reverted]}           # built without these (verify.py: a second culprit, never the first again)
      probe: ci-probe                        # the owner's valve block: takes a probe item, says its result
      check: {from: failing}                 # what the probe runs: the goal's own failing ids, else the full check
      width: 4                               # probes a round (prefixes at once); 1 is plain halving
      keep-whole: stacked_on                 # a relation whose members are never split (stacks)
      check-good: true                       # first probe the good end itself: red there is not a suspect's fault
      confirm: alone                         # the culprit tried alone on the good end; said on it, never required
      repeat: {times: 2, quorum: 2}          # a probe is believed when 2 of 2 agree; else it is flaky
      continue: true                         # after a culprit, bisect again without it until the tip is good
      budget: {probes: 24, rounds: 6, time: 2h}
      culprit: {to: culprit}                 # the state the culprit's item is moved to
```

For a deploy that broke latency, only the suspects and the probe change:

```yaml
# proposed
goals:
  checkout-fast:
    auxiliary: checkout-p95-ms
    hold: "<= 300"
    drift: {threshold: 200, least: 3}        # today: reopened only on a sustained rise
    bisect:
      suspects: {materialization: deploy, state: [live, rolled-out], order: finished_at, good: soaked}
      probe: replay-at-version               # replays the recorded load against version i in a staging copy
      mode: prefix
      width: 3
      repeat: {times: 3, quorum: 2}          # latency is noisy: 2 of 3 runs must agree
      budget: {probes: 12, time: 1h}
```

### 2.3 What it adds (the plugin's `adds:`)

- **The materialization `GOAL-bisection`**: one item per search, keyed `GOAL/N`. Fields: `lo` (the last index known good),
  `hi` (the first known bad), `suspects` (the ordered ids, fixed when it opens), `excluded`, `rounds`, `probes`,
  `culprits`, `why`. States: `open`, `probing`, `found`, `base-red`, `undecided`, `cleared` (the goal met again with no
  culprit: the failure went away, a flake), `abandoned` (the budget, or the window changed under it).
- **The materialization `GOAL-probe`**: one item per probe, keyed `GOAL/N/r.i.k` (round, pick, repeat). Fields: `upto` (the
  index of the last suspect in its tree), `base`, `changes` (the ids applied), `excluded`, `check` (the ids it runs),
  `result` (`pass`, `fail`, `unknown`), `counts`, `took`. States: `queued`, `running`, `passed`, `failed`, `unknown`.
- **The stocks** `GOAL-probes-queued` and `GOAL-suspects` (both counts from items, today's sensors), and the cumulative
  `GOAL-culprits-found`.
- **The block `GOAL.bisect`**, of the new built-in type `bisect` (a rule). It opens a search on the goal's miss and
  reads each probe's result as it settles. Each round it says the next probe items (`GOAL-probe.queued`), and at the end
  the culprit (`bisect.blamed` about the suspect's item, moving it to `culprit.to`).
- **The owner's probe block** is wired to take `GOAL-probe` items at `queued` (`to: [passed, failed, unknown]`). It is
  the owner's: ergostat ships no probe.

### 2.4 Semantics

**When it opens.** At the goal's miss (`loop.off`), when the window between `good` and the newest suspect holds at
least one suspect, and no search for the goal is open. It fixes the window then: `suspects` are the ordered ids in the
window at that moment, so changes that land during the search are not in it (they are judged by the next one). With
`drift:` on the goal, it opens on `goal.drifted`, not on one noisy reading.

**Round 0 (optional).** With `check-good: true`, the good end alone is probed first. Red there ends the search
`base-red`. That is the old queue's lesson: a test that fails on main itself is never blamed on a change
(dev/records/bisect-tests-main-itself.md: 2.5 hours on 2026-11-22 when this was missing). With a full check of the tip
already red (the goal's own reading), the tip is not probed again.

**A round.** With `lo` known good and `hi` known bad (`hi - lo > 1`), it picks `k = min(width, hi - lo - 1)` indices
spread evenly between them (`lo + (hi - lo)(j + 1)/(k + 1)`, as `verify.first_red` does) and says one probe item for
each: the tree is the good end plus the suspects up to that index, less `exclude` and any culprit already found. The
probes run at once, up to the probe block's `pool:`.

**Reading a round.** When every probe of the round has settled, the picks are read in order:

- a **pass** moves `lo` up to it, and reading goes on;
- a **fail** moves `hi` down to it, and reading stops (the picks above it are not needed);
- an **unknown** stops reading *without* moving `lo` past it. **An unknown is never a pass** (dev/records lesson-3,
  the old queue's rule: "a check that raised: said, and never a pass"). If the round moved neither end, the round is
  run once more. If it still moves neither, the search ends `undecided` and the goal reads stuck with the why (*a probe
  of round 3 could not tell: its run timed out*).

`keep-whole:` moves each pick to the nearest index that does not split a group the relation joins (a stack's base and
what is stacked on it are probed together or not at all, as `halves.split` keeps stacks whole).

**Found.** When `hi - lo == 1`, the suspect at `hi` is the culprit. With `confirm: alone`, one more probe tries it
alone on the good end; its result is recorded on the culprit (`confirmed: true | false`) and never changes the verdict.
A culprit that passes alone is an *interaction* (it fails only beside an earlier change), which is the resident's to
judge (§5). The search records `bisect.blamed` about the culprit's item, with the search, the rounds, the probes and
their results as evidence. Its item moves to `culprit`.

**Continue.** With `continue: true`, the search goes on with the culprit excluded, from `lo` to the window's end, until
a probe of the whole window less the culprits passes (`found`) or the budget is spent. That is how two independent
breaks in one window are found in two searches' worth of rounds, not in two full windows
(dev/records/merge-pipeline-bisect-in-parallel-rounds.md).

**Noise: repeat and quorum.** With `repeat: {times: N, quorum: Q}`, each pick is probed N times (as N probe items, run
at once when the pool allows). It is a pass or a fail when at least Q agree, and unknown otherwise. A pick whose
repeats disagree also records `probe.flaky` about each check id that flipped, which feeds the flake loop (§3.4). The
quorum is a measured setting, not a guess: `adapt:` on the measured flake rate may step `times` (§3.4).

**Budget.** `probes:` (the most probe items), `rounds:`, `time:` (wall time since it opened). The first reached ends the
search `abandoned`, with the best window it had (`lo`, `hi`): "the culprit is one of these 3". A probe that costs AI
counts against the day's budget as any run does (SPEC §9.9).

**Each probe is a run with its trace** (SPEC §9.1, *What a block did, and why*). Its `woke` is the search and the round;
its `did` is the tree it built and the tests it ran; its `produced` is the result. So the bisection's page is a list
of runs you can open, not a log to read.

**The window changing under it.** If a suspect in the window is reverted by someone else, or the good end is no longer
an ancestor of the mainline (a force-push), the search ends `abandoned` and says so. A new one opens on the next miss.

**Modes.** `mode: prefix` (the default) needs a probe that can build any prefix: commits, config files, anything whose
state can be rebuilt from a base and a list of changes. Production work is often not like that: you cannot run
yesterday's production with three of today's deploys. Two other modes are honest about that:

| Mode | The probe | Cost and risk | Use |
|---|---|---|---|
| `prefix` | builds base + suspects up to i, off to the side | cheap to repeat, runs in parallel, acts on nothing live | commits; config replayed in a copy; deploys replayed against recorded load |
| `undo` | undoes suspects on the live system, newest first or in halves, and measures the goal | serial (one live state at a time), slow (waits for the goal to read again), each probe an act on the world through a gated valve | a deploy or flag change that only shows its harm live |
| `correlate` | none: the suspects are ranked by how well their times line up with the goal's change | free, but only evidence | the first look, before any probe is spent; its ranking orders the `undo` probes |

`correlate` never makes a culprit. It writes the ranking on the search, and a person or the resident decides. That
keeps "the deploy that went out at 14:02, just before latency rose" as a hypothesis, not a verdict.

### 2.5 How it draws

**Dynamics.** The goal's stock (`failing-tests-tip`) with its inflow (changes that break, a disturbance until a culprit
names one) and its outflow (the revert valve's flow, and fixes). The added stocks `GOAL-suspects` and
`GOAL-probes-queued` sit in the goal's system as a small chain: suspects → probes queued → probes settled (a cloud).
The culprit is not a stock: it is a change in the state `culprit`, counted by the stock `culprits-unreverted` that the
owner declares if a goal needs it.

**Blocks.** Bisection is a search, not a continuous law, so it is drawn as what a control engineer would call a
supervisory, discrete-event controller beside the loop. The goal's error enters `GOAL.bisect · bisect · rule`; its
output goes to the probe valve (`ci-probe · program`), whose result comes back to it, a loop closed through a test
bench, not through the plant, drawn dashed as an inner search. Its other output, the culprit, goes to the revert valve,
which acts on the plant (the mainline), and the plant's measurement closes the outer loop at the goal's summing
junction. One block, two loops, both textbook: a sequential test with its own measurement, and a regulator.

**Process.** The `change` items' flow through `landed → verified` or `landed → culprit → reverted`; the `GOAL-probe`
items through `queued → running → passed | failed | unknown`, one bar a probe on the Timeline, grouped by round. A
search is legible at a glance as a staircase: each round narrower than the last.

**The model query** reads it with no new step: `all | where kind = block and name = "tip-tests-pass.bisect" | runs`,
and the search's items as any materialization's.

## 3. Landing and verification

### 3.1 Merge first, verify after: two stocks and two goals

The rule (dev/records/merge-first-verify-after.md): verify when the lines landed since the verified point reach a
threshold, or the oldest unverified change is too old, whichever is first; always after a revert and before a publish.
In the model these are two aggregate stocks and two goals; nothing is a timer except the heartbeat.

```yaml
# today, except where marked (SPEC §5a, §6, §8, §9.3)
materializations:
  change:
    query: key.startswith('change/')
    description: one change on the mainline (one first-parent commit), from the git-log collector
    fields:
      state:
        values: [landed, verified, culprit, reverted, reapplied]
      seq: integer                         # its first-parent position: the order bisect reads
      lines: integer                       # its own net lines, as an absolute value
    relations:
      stacked_on: {materialization: change, inverse: stacked_under}   # what it was built on
    events:
      landed:   {when: "type == 'change.landed'",   '...': data, state: set('landed')}
      verified: {when: "type == 'change.verified'", '...': data, state: set('verified')}
      blamed:   {when: "type == 'bisect.blamed'",   '...': data, state: set('culprit')}      # proposed event type
      reverted: {when: "type == 'change.reverted'", '...': data, state: set('reverted')}
      other:    {when: true, '...': data}

stocks:
  changes-unverified:
    unit: changes
    sensor: {materialization: change, state: landed}
  unverified-hours:
    unit: hours
    sensor: {materialization: change, state: landed, measure: oldest}
  lines-unverified:                        # proposed: a sum over items' field (G3); today an SQL query over item_fields
    unit: lines
    sensor: {materialization: change, state: landed, measure: sum, field: lines}

goals:
  main-covered:
    stock: lines-unverified
    hold: "<= 1500"                        # verify-lines; the cascade in §3.5 moves it
  main-fresh:
    stock: unverified-hours
    hold: "<= 2"                           # verify-hours

blocks:
  verify:
    type: program
    agent: ci                              # an agent of kind program: its rung is shown
    goal: {any: [main-covered, main-fresh]}   # runs while either is missed ...
    run: python3 valves/ci_test.py --full --tree mainline
    timeout: 45m
```

With `fresh: true` on each goal named it would not run twice before the stocks read again; `goal: {any: [...]}` of
two gates is today's form (SPEC §9.3, *Its goals*). The block's output is the event `ci.full-passed` or
`ci.full-failed`, with the tip it ran on. Two small event rules turn that into item states:

```yaml
# today (type: emit, SPEC §9.3, Saying an event); the 'each change up to the tip' fan-out is proposed (G4)
  mark-verified:
    type: emit
    on: {event: ci.full-passed}
    emit: {event: change.verified, item: data.tip, data: {verified_at: time, run: data.run}}
```

"After a revert" is `on: {event: change.reverted}` on a second block that runs the same valve; "before a publish" is
the release block asking for it (§6).

**Why not a level trigger?** `on: {stock: lines-unverified, rises-by: 1500, at-most: 2h}` (today, SPEC §9.3, *Started
by a level*) says the same in one line, and FACTORY.md §4.1 uses that form. It cannot be moved by a cascade: a trigger's
threshold is a number in the YAML, while a goal's setpoint is a signal an outer loop may set. So the trigger is right for
a first model; the goals are right once §3.5's cascade is wanted. A trigger whose `rises-by:` reads a setting
(`rises-by: ${verify-lines}`) would give both (G6, small).

### 3.2 The verified ref as an item state

The mainline's verified point is not an object of its own. It is **the newest change in `verified`**. Each change moves
to `verified` when a full check passed on a tree that holds it; a culprit's revert moves the culprit to `reverted`;
later changes stay `landed` until the next full pass. So:

- "how much is unverified" is a stock (`changes-unverified`, `lines-unverified`);
- "which commit may be published" is a query: the newest `verified` change's sha;
- the git ref `refs/heads/verified` is written by a valve (`git-move-ref`, compare-and-swap) as a *consequence* of the
  state, for tools outside ergostat that want a ref. The state is the truth; the ref is a copy.

This is the "fold of events by id" invariant 10 asks for. The old factory kept the verified point in a git ref and in
run/verify.json, and the gaps' `verified_sha` beside it, three places to agree.

### 3.3 Red: bisect, revert with dependents, verify again

```
  ci.full-failed ─▶ failing-tests-tip > 0 ─▶ tip-tests-pass missed ─▶ bisect (rounds of probes)
        ▲                                                                   │
        │                                          culprit ◀────────────────┘
        │                                             │
        └── verify (on change.reverted) ◀── git-revert (culprit + stacked_under, newest first)
```

```yaml
# today, except the bisect section above and the relation closure (G4)
blocks:
  revert:
    type: program
    agent: ci
    takes: {materialization: change, at: culprit, to: [reverted]}
    pool: 1                                # one writer of the mainline at a time (G5 for a lock shared with landing)
    actions: [git-push]
    run: python3 valves/git_revert.py --with stacked_under   # the culprit and what stacks on it, newest first
```

The valve reverts the culprit and every change the relation `stacked_under` reaches from it, newest first, each as a
commit with `This reverts commit <sha>` and a `Reverted-tip:` trailer (as verify.py writes them), then asks the action
`git-push`. Its output is `change.reverted` for each, read by the collector from the history in any case. The culprit's
revert is an escape; a stacked change's is not (escapes.py's rule): the flow `escapes-14d` counts the changes
`entering: reverted` from `culprit` over 14 days (`sensor: {materialization: change, entering: reverted, from: culprit,
over: 14d}`, today).

Then `on: {event: change.reverted}` runs `verify` again: re-verification is a trigger, not a promise kept in code.

**Where the culprit goes next** is the factory proposal's: its change item is sent back with the failing tests and the
search as evidence. When it comes back, `ci-tree` reapplies it over its own revert (`Reapply ...`, as `reapplied()`
does), which is a step of the valve, not a decision.

### 3.4 Flakes: a measured disturbance with its own loop

A flake is an input no valve controls (invariant 7). It shows up in three places, and the model keeps them apart:

1. **In a probe**, as disagreement between repeats. `bisect:` reads it as unknown, never as pass, and says
   `probe.flaky`.
2. **In a full run**, as 1 to 3 failures that pass alone twice (the queue's `excusable()` rule). An event rule on
   `ci.full-failed` with `data.failed <= 3` asks `ci-test` to run each alone twice, and says `flake.seen` or lets the
   failure stand.
3. **On the mainline itself**, as a test that fails on the good end (`base-red`). That is main's own, held apart:
   `flake.main-broken`.

```yaml
# today, except probe.flaky as an event type of the bisect section
materializations:
  flake:
    query: key.startswith('flake/')
    fields:
      state: {values: [seen, main-broken, quarantined, fixed]}
      green_passes: integer
    events:
      seen:   {when: "type == 'flake.seen' or type == 'probe.flaky'", '...': data, state: set('seen'), green_passes: set(0)}
      passed: {when: "type == 'flake.passed'", green_passes: add(1)}
      fixed:  {when: "type == 'flake.fixed'", state: set('fixed')}
      other:  {when: true, '...': data}

auxiliaries:
  flake-share:
    unit: share
    description: the share of the last 50 probes whose repeats disagreed
goals:
  flakes-few:
    stock: flakes-open                       # flakes in seen (a count)
    hold: "<= 3"
    drift: {threshold: 4, least: 3}         # reopened on a sustained rise, never on one bad run
  probes-believed:
    auxiliary: flake-share
    hold: "<= 0.02"
    adapt: {setting: probe-repeats, start: 2, gain: 50, limits: [1, 5], resolution: 1}   # more repeats as flakiness rises
```

`probe-repeats` is a setting, read by the bisect section as `repeat: {times: ${probe-repeats}, quorum: ...}`
(proposed: a goal type's param reading a setting; adapt's own blocks read `${NAME}` today). That closes a real loop:
noise rises, probes repeat more, bisection costs more but stays right; noise falls, it gets cheaper again. The flake
loop itself (quarantine, a fix requested) is the old factory's guarantees, unchanged in substance: dev/model/
guarantees-flakes.yaml already declares it, with its goals unserved.

### 3.5 The cascade: escape rate sets the verify threshold

The old factory had this as the `error-budget` block setting a check level (dev/README.md, *The error budget sets the
check level*; today, SPEC §9.2). As a cascade it is one `adapt:`:

```yaml
# today (adapt with sets:, SPEC §8 Goal types; §9.2 integral)
goals:
  escapes-few:
    flow: escapes-14d                      # culprits reverted after landing, over 14 days (§3.3)
    hold: "<= 2"
    adapt:
      sets: goal.main-covered              # the inner goal's setpoint: lines allowed unverified
      start: 1500
      gain: -300                           # each escape over the budget: 300 lines fewer
      limits: [200, 3000]
      each: change.reverted
```

The inner loop (verify every N lines) runs in minutes to hours; the outer one (escapes over two weeks) in days, so the
rule of CONTROL-PATTERNS, *Cascade loops* (the inner loop several times faster) holds. Escapes rising tighten the
verification; a clean fortnight loosens it, which buys suite time. Either form may be used; the `error-budget` block is
the better one when the levels change *what* is checked, not only how often.

## 4. The two modes: observe, own, and the handover

### 4.1 Observe an outside CI

The owner's repository runs on someone else's CI: GitHub Actions, Jenkins, a hosted merge queue. Ergostat does not run
it, and must not pretend to. It models it.

```yaml
# today, except the collector program (G9); the flows the external blocks name are cut here
daemons:
  ci-feed:
    run: python3 collectors/gh_runs.py live --repo OWNER/REPO --every 60    # the public API, read-only, stdlib urllib
materializations:
  ci-run:
    query: key.startswith('ci-run/')
    fields:
      state: {values: [queued, running, passed, failed, cancelled]}
    events:
      queued:  {when: "type == 'ci.run-queued'",  '...': data, state: set('queued')}
      started: {when: "type == 'ci.run-started'", '...': data, state: set('running')}
      passed:  {when: "type == 'ci.run-ended' and data.conclusion == 'success'", '...': data, state: set('passed')}
      failed:  {when: "type == 'ci.run-ended' and data.conclusion == 'failure'", '...': data, state: set('failed')}
      cancelled: {when: "type == 'ci.run-ended'", '...': data, state: set('cancelled')}   # any other conclusion
      other:   {when: true, '...': data}
stocks:
  ci-runs-waiting:  {unit: runs, sensor: {materialization: ci-run, state: queued}}
  main-red-checks:  {unit: checks, sensor: {materialization: ci-run, state: failed, where: {branch: main}}}

agents:
  gh-actions: {kind: program, external: true, description: the hosted CI's own scheduler and rules}

blocks:
  required-checks:                         # the branch protection rule: a gate ergostat does not run
    type: external
    agent: gh-actions
    in: [stock.main-red-checks]
    out: flow.changes-merged
    description: a pull request merges only when its required checks pass
  auto-retry:                              # a workflow's "re-run failed jobs once"
    type: external
    agent: gh-actions
    in: [flow.ci-runs-failed]
    out: flow.ci-runs-requeued
```

- **Runs and statuses are a materialization**, one item a workflow run (or a check run). Its states come from the API's
  `status` and `conclusion`. Nothing is polled into a 0/1: stocks count runs in states.
- **Gates and retries are `external` blocks** (SPEC §9.3), each with an agent `external: true` of a declared kind, so
  its rung is shown (invariant 4). They are declared when the owner knows them (the branch protection rule is
  readable), and inferred when not: modelling3 proposes an observed loop when `ci.run-requeued` follows
  `ci.run-ended(failed)` within a minute, nine times in ten (FACTORY.md §3.4, phase A).
- **Read-only.** The collector is granted no action. The model has no valve on the outside CI, so nothing ergostat
  decides changes it (invariant 2). The merge itself, the retry, the deploy are all `external`.
- **What observing buys** before any handover: the stocks and goals of §3 over the outside system. *How long main stays
  red*, *CI minutes per merged change*, *how often a retry hides a real failure*, *escapes*, each charted and held by a
  goal that, while ergostat owns no valve, reads **stuck: nothing acts for it** and says where the loop is (outside).
  That is already useful: the owner sees the CI as a control system, with its rungs and its delays.

### 4.2 Own it

Owning is the same model with ergostat's valves in place of the `external` blocks: `ci-tree`, `ci-test`, `git-revert`,
the action `git-push`, and the `verify` and `revert` blocks of §3. The stocks and goals do not change. That is the
design's test: if a goal must be rewritten to move from observing to owning, the model described the outside tool,
not the control problem.

Owning does not mean running the tests on this machine. A probe valve may *start* a run on the outside CI
(`gh workflow run ... --ref TREE`) and wait for its result: ergostat owns the decision (what to test, when, what to
blame), and the outside CI stays the test bench. That is the cheapest first step of owning, and often the last one
needed.

### 4.3 The handover, one controller at a time

The aws-sim pattern (examples/aws-sim/README.md): observe the outside controller, switch it off for a subset, run
ergostat's loop in its place, and compare on the same measures. For CI/CD the controllers, in the order they should be
taken over (least risk first):

| Order | Controller | Outside today | Ergostat's in its place | Compared on |
|---|---|---|---|---|
| 1 | **Verify scheduling**: when the full suite runs on main | a cron or "on every push" workflow | `verify` gated by `main-covered`, `main-fresh` | CI minutes per merged change; hours a break stays undetected |
| 2 | **Flake retry**: re-run a failed job | the workflow's auto-retry | the flake rule (§3.4): alone twice, quorum | breaks hidden by a retry (a retry that passed, later found real); time to green |
| 3 | **Bisection**: which change broke it | a person, or nothing | `bisect:` | hours main stays red; probes per culprit; wrong blames (a revert later undone as innocent) |
| 4 | **Revert** | a person | the revert block, push gated | the same, plus reverts denied or reverted back |
| 5 | **The merge gate**: what must pass before landing | branch protection's required checks | the factory proposal's landing, quick check only | escapes; time from approved to landed |
| 6 | **Deploy**: rollout and rollback | the CD tool | §6 | the deploy goal's misses; rollback time |

Each step runs in three phases, as FACTORY.md §3.4 lays out: **A**, observe (the outside controller acts; ergostat
infers or declares it); **B**, shadow (ergostat's loop runs with its valves in `mode: advise` or answering into a
log, and its decisions are compared with the outside one's on the same events: "ergostat would have reverted c41a at
14:20; the person reverted it at 16:05"); **C**, hand over (the outside controller is switched off for that duty, and
ergostat's valve acts). A step moves on only when phase B shows ergostat's loop no worse on the measures in the table,
over a window the owner names. The 93.0% against 94.5% of the aws-sim handover is the shape of the answer wanted:
close, measured, with the difference explained (its lag was the watch's, not the loop's).

**Bisection has no outside counterpart** in most CI. Phase B for it compares against what the people did: the
culprits they reverted by hand, from the history. That comparison can be run on the past (§8, stage 2) before
ergostat ever probes.

## 5. Judgement calls: a resident integrator, rules first

Some outcomes are not for a rule to decide alone:

| Case | The rule first | Then the resident |
|---|---|---|
| **An interaction**: the culprit passes alone (`confirmed: false`) | revert the culprit anyway (it is the first change after which the tip fails), and say it is an interaction | which of the two to send back, or both; whether the earlier change is the one at fault |
| **A revert that conflicts** (a later change edited the same lines) | revert the culprit and every change the conflict names, newest first, when they are all `landed` | when a conflicting change is verified or released: revert less, or write a fix forward |
| **Two fixes for one failure** (two changes, each making the same failing test pass) | the first to land stands; the second's diff is probed against the first | whether the second is a duplicate (send back), a better fix (keep and revert the first), or both needed |
| **An undecided search** (budget spent, unknowns) | stop, freeze landing if the tip is red (§6), say the narrowed window | probe more, revert the whole window, or ask the owner |
| **`base-red`** | hold, as main's own; quarantine the tests if they flake | a fix request with the evidence, or a revert of something before the window |

The resident (SPEC §9.3, *A resident*; examples/resident-integrator) takes these as its items:

```yaml
# today (resident:, SPEC §9.3); the states are this proposal's
blocks:
  ci-integrator:
    type: ai
    agent: integrator-ai                   # kind ai: its rung shown
    prompt: prompts/ci-integrator.md
    resident:
      items: {materialization: change, states: [culprit]}       # and the searches undecided, by a second materialization
      turns-an-hour: 20
    on: {event: [bisect.blamed, bisect.undecided, change.revert-conflicted], emits: []}
    actions: [revert, send-back, freeze, unfreeze, message]
    affects: goal.tip-tests-pass
```

**The ladder** (invariant 5). Each resident decision is recorded with its case and its inputs. When a kind of case has
been answered the same way N times (the owner picks N), the answer becomes a rule in the table above, proposed through
the change path and shadowed against the resident before it replaces it (proposals/role-decomposition.md; learning-
systems.md §1.5). The goal is a resident woken rarely: in a quiet week, never.

## 6. Release and deploy, briefly

- **Canary as champion and challenger.** The version in production is the champion; a new release is a challenger
  served to a slice. `champion:` (today, SPEC §8) replaces the winner only on the same data, which for a canary means
  the same time window and the same traffic: the canary and the baseline are scored on `data.window`, so a quiet hour
  never flatters the new version against a busy one.

  ```yaml
  # today: the champion section; the canary valve and its scorer are the owner's
  goals:
    best-release:
      hold: "<= 0.005"                       # the winner's error share
      champion: {scored: canary.scored, of: data.version, data: data.window, score: data.error_share, better: lower}
  ```

  A challenger that wins is promoted by the deploy valve (`deploy VERSION`, gated); one that loses is rolled back by the
  same valve. Promotion and rollback are both acts on the world, and both are actions with gates.
- **Rollback is revert.** A deploy is a change item of the materialization `deploy`; a bad one is a culprit (by `bisect:`
  in `undo` or `prefix` mode, §2.4) and the rollback valve takes it as the revert valve takes a commit.
- **A deploy freeze is an operating state** (today, SPEC §9.5, *Operating states*): `freeze` with `pool: 0`, tripped by
  `tip-tests-pass` and by `main-covered` going unread for 2 h (`unknown-after: 2h`). Every block that takes items (the
  deploy block among them) starts nothing while it is entered; running work finishes. A holiday freeze is the owner's
  typed act, `ergostat operating enter freeze`, the same state.
- **Only verified changes are released.** The release block takes the newest `verified` change, never the tip.

## 7. What ergostat lacks today

Sizes: S (a day or less), M (a few days), L (a week or more).

| | Gap | Size | Notes |
|---|---|---|---|
| G1 | **A git-log collector**: first-parent history as `change.landed` and `change.reverted` events (with `seq`, `lines`, trailers), idempotent by sha | S | stdlib `subprocess git`; a daemon (SPEC §9.7). Rebased or squashed history is G8's problem |
| G2 | **The git valves**: `ci-tree` (base + changes, less some, reapplying reverted ones), `ci-test` (named or full, in the container, pass/fail/unknown), `git-revert`, `git-move-ref` | M | ported from queue.py and verify.py, without their decisions; each with the tests the old code had for its edge cases (worktree cleanup, a killed run) |
| G3 | **`measure: sum, field: F`** on a materialization sensor | S | lines unverified; today an SQL query over `item_fields` does it |
| G4 | **Event rules over a set**: one event about many items (each change up to the tip `verified`), and a relation's closure (`stacked_under` at any depth) | M | today an emit block says one event about one item; a program can do the fan-out meanwhile |
| G5 | **A lock shared by blocks**: one writer of the mainline (landing and revert) | S to M | today `pool: 1` is per block; a lease on a shared item (`ref/main`) is the natural form, if leases can be taken by two blocks on one item |
| G6 | **Triggers and goal-type params that read a setting** (`rises-by: ${verify-lines}`, `times: ${probe-repeats}`) | S | settings are read by blocks as `${NAME}` today; triggers and sections are compiled to numbers |
| G7 | **The `bisect:` goal type and the `bisect` block type** | L | §2; prototype first as an owner's goal type with a ~60-line narrowing program |
| G8 | **Change identity across rebases and squashes**: a change item that survives a rebase (patch-id, or a trailer the factory writes) | M | without it, a rebased change is a new suspect and its old self a phantom |
| G9 | **An outside CI collector** (GitHub Actions runs and checks; then Jenkins) | M | stdlib `urllib`, no runtime installs (the owner's rule); pagination, rate limits, webhooks optional |
| G10 | **Shadow for valves that act on the world** (phase B): a valve's decision recorded without acting, and compared with what the outside controller did | M | `mode: advise` holds commands for a person; this wants them recorded and *not* asked |
| G11 | **A simulated history for tests** (an aws-sim for CI: a repository of N changes with planted culprits, interactions, flakes, a probe whose cost and noise are set) | M | the only way to test bisection's edge cases in replay, deterministically |
| — | **Per-item goals** | none | not needed. Every goal here is on an aggregate: failing tests, lines unverified, culprits unreverted, escapes. `per: item` (today) serves "no change unverified for more than 2 h" if wanted |

## 8. The honest difficulty, and a staged plan

The owner warned that an example "may be a harder task than you are giving it credit for". For CI/CD it is, in these
ways:

1. **Bisection's assumption is monotone failure**: once the window's prefix fails, every longer prefix fails. Real
   windows break it: a change fixes the break and a later one breaks it again; a revert inside the window; a test that
   only fails on Tuesdays. The old code handled reverts by building prefixes *without* reverted merges; the others it
   handled by giving up. `bisect:` must say when its answer cannot be trusted, which is harder than finding an answer.
2. **Interactions.** Two changes each fine alone, broken together. Bisection names the second; `confirm: alone` says
   it passes alone. Deciding what to revert is judgement (§5).
3. **Noise.** A 1% flake rate on a suite of 2,000 tests makes most full runs disagree with themselves. Repeats cost
   suite time, and suite time on this machine is the scarce, dangerous resource (three kernel panics from development
   work; CLAUDE.md). The quorum must be measured, not set.
4. **Probes are slow and heavy.** A full run is 2 minutes for unit, longer with the browser suite; four at once is the
   most the machine allows (the worker counts in CLAUDE.md). A model that is right but starts eight probes kills the
   host. The probe pool must sit under the same interlock goals as every suite.
5. **The history moves during the search.** Landing goes on while a window is bisected; someone reverts by hand; a
   force-push rewrites the good end. The search must notice and stop, not blame a change that is no longer there.
6. **Identity.** What is "a change" when the coordinator's agents rebase and push straight to main, with no merge
   commits and no gap ids (FACTORY.md: 647 commits since 26 November, none naming a gap)? First-parent commits are the
   honest unit today; a change that was rebased is a different commit, and G8 is real work.
7. **Acting on the world.** A revert pushed to GitHub main is seen by everyone who installs from it (CLAUDE.md: "main
   must always work, since people install from it"). A wrong revert is a regression too. The first handover steps must
   be ones whose mistakes are cheap.
8. **The edge cases are already paid for.** The 2,800 lines exist because each incident added a rule. Moving them to a
   model is only a win if the model says each rule more plainly; if `bisect:` grows twenty options, it has become the
   Python in YAML. Each option above is justified by a record in dev/records; anything without one is left out.
9. **Drawing a search textbook-style.** A bisection is a sequential test, not a regulator. §2.5 is a proposal for how
   it draws; it has to be seen on the page beside the mockup before it is believed.

### The stages

Each stage is small, testable, and leaves something working. None pushes to GitHub until stage 5.

| Stage | What | Tested by | What makes it hard |
|---|---|---|---|
| **1. `bisect:` alone, on a simulated history, in replay** | G11 (a `ci-sim` like aws-sim: N changes, planted culprits, interactions, flake rate, probe minutes) and G7 as an owner's goal type with a narrowing program | replay (`ergostat run --replay`, virtual clock, deterministic for a seed): one culprit in 64 found in ⌈log₅ 64⌉ = 3 rounds at width 4; two culprits; an interaction flagged; an unknown never a pass (planted timeouts); a flaky probe resolved by quorum; the budget ending `abandoned` with its window; `base-red`. Each a test on a fixed seed | the round's state between probes (all settled? one lost to a lease expiry?) carried as events, not in a program's memory; vclock with parallel probes |
| **2. Observe ergostat's own history** | G1 and the `change` materialization, run read-only over the last month of this repository on a copy; the stocks of §3.1; the culprits the coordinator reverted by hand, as a truth file | the stocks against what happened (how long main was red, from the record); `bisect:` run on the past with `ci-test` on historical trees, in the container, compared with the hand reverts | 647 commits a week with no gap ids (identity, G8); historical trees whose tests need a different environment |
| **3. Real git valves on a fixture repository** | G2, G5 on a throwaway repo with a planted failing test, pushing to a local bare remote | the old factory's acceptance tests, ported: a batch of 8 with one culprit; stacks reverted with their base; a push denied puts main back; a killed run leaves no worktree | the valves' hygiene (worktrees, containers, stops); the lock on the mainline |
| **4. Shadow on the real repository** | the `verify`, flake and bisect loops running beside the coordinator's practice, valves recording what they would do (G10) | ergostat's decisions against what the coordinator did, per §4.3's measures, over two weeks | counterfactuals: "would have reverted at 14:20" cannot be proven to have been right; scored only where the hand revert agrees or disagrees |
| **5. Hand over, one controller at a time** | §4.3's order: verify scheduling, flake retry, bisection, revert (push gated) | each step's measure no worse than in stage 4 over the owner's window, as aws-sim's 93.0 against 94.5 | the first real revert on main; the owner's trust |
| **6. Observe an outside CI; release and deploy** | G9 on a repository that uses GitHub Actions; the canary champion and the freeze on a simulated deploy stream (aws-sim's deploys) | modelling3 infers the auto-retry and the required-checks gate against a truth file; a planted bad deploy found by `bisect:` in `correlate` then `undo` mode | API limits; a deploy probe that acts on the world; the outside CI's own controllers we cannot see |

Stage 1 is the right first step because everything that makes bisection hard (noise, interactions, unknowns, a moving
window, the budget) can be planted in a simulation and scored exactly, in seconds, with no git, no suites and no risk
to the host. If `bisect:` cannot be made clean there, nothing later will save it.

## 9. Open questions, each with a recommendation

1. **A goal type, or a built-in block and materializations the owner wires?** *Recommended: a goal type* (§2.1), prototyped
   as an owner's goal type file in stage 1, made built-in only once stage 2 has run it on real history.
2. **One search per goal, or shared across goals?** Two goals missed by one bad change would bisect twice.
   *Recommended: one per goal, with a probe-result cache keyed by (tree, check)*, so the second search reuses the first's
   probes and costs almost nothing. Merging searches is harder to explain on a page than a cache.
3. **Revert by policy, or wait for the owner?** Under *no approvals* (2026-11-30), only acts on the world wait, and a
   push to GitHub main is one. *Recommended: gate `git-push` at `approve` through stage 5; once a step has been handed
   over and measured, a confirmed culprit's revert (`confirmed: true`) is pushed by a second action, `git-push-revert`,
   at `auto` with a class of its own (so it is counted apart), and an unconfirmed one stays on `git-push` at
   `approve`.*
4. **What is a change in this repository?** *Recommended: a first-parent commit on main*, today, since the coordinator's
   agents push commits, not merges. A trailer written at push time (`Change: ...`) would let a rebased change keep its
   identity (G8); ask the factory proposal to write it.
5. **Which CI to observe first?** This repository has no outside CI (no `.github/`). *Recommended: own ergostat's own
   CI first (stages 1 to 5) and observe an outside one only in stage 6*, on a public repository that uses GitHub
   Actions, read-only.
6. **Should `correlate` mode exist at all?** It produces suspicion, not a culprit, and suspicion shown on a page tends to
   be read as a verdict. *Recommended: keep it, never let it move an item to `culprit`*, and show its ranking as
   evidence on the search's page only.
7. **Where do probes run?** *Recommended: in the container, under compute pools (SPEC §12k) and the `machine-quiet`
   gate*, the probe pool counted with every other suite. A probe that would start an outside CI run (§4.2) is the
   later, cheaper option once one is observed.
8. **Does the old `dev/` CI/CD get revived?** It has not been in the path since 26 November (FACTORY.md). *Recommended:
   no; port its edge cases as acceptance tests for the valves and for `bisect:` (stage 3), and let the old code go* once
   stage 5 has handed over what it did.
9. **Per-item goals?** *Recommended: none.* Every goal here is on an aggregate; a per-change age, if wanted, is
   `per: item` on `unverified-hours`, which exists.
