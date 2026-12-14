# The factory, revised: ergostat on ergostat

Status: design note for the owner, 2026-12-03. Nothing here is built. It revises how ergostat's own development (the
factory) could be organised as an ergostat control system, now that modelling can infer stocks, flows and loops from a
record, and goals have the new primitives (level triggers, `stall:`, `fresh:`, `adapt:`, `drift:`, `champion:`, the
change pipeline). Each claim says whether it is **measured** (with where) or **proposed**.

The earlier design is [dev/README.md](../dev/README.md) (the factory as built, from 2026-11-19),
[factory-decisions-2026-11-22.md](roadmap/factory-decisions-2026-11-22.md) and
[factory-lessons.md](roadmap/factory-lessons.md). The coordinator's control architecture is
[proposals/coordinator/](proposals/coordinator/11-summary.md).

## In one page

- **The factory that actually ran this week is not the one in `dev/`.** Since 26 November, 647 commits reached main.
  As far as the history shows, they came from a coordinator session that briefs background agents in worktrees,
  which rebase and push to GitHub main after their targeted tests pass. None of them names a gap or a `factory/`
  branch, so the merge queue, the reviewer and the pipeline manager in `ergostat.yaml` were not in that path (the
  last change to `dev/bin` or `dev/model` was on 1 December). The new design
  starts from the factory as it runs, not as it was drawn.
- **Model the real factory, observe it first, then hand its informal loops over one at a time.** This is the aws-sim
  handover experiment, applied to ourselves. Each loop the coordinator runs in its head ("main went red, so I spawn a
  fixer") becomes a declared ergostat loop: one aggregate stock, one goal and a small script.
- **Use aggregates, events and level triggers.** Track the count of failing tests on main and the commits not yet
  covered by a full suite, not a 0/1 "main is green". Start work when a count moves, not on a clock. The current
  factory model has 221 `every:` timers in `dev/model/`.
- **Let modelling3 infer the factory from its own record**, on a copy, read-only, and score what it finds against a
  hand-written truth file, as `examples/aws-sim/loops.yaml` does for the simulator. Its weak points are real: it is
  slow to reach a first stock and a loop, the factory decides rarely, and it cannot yet read logs.
- **No approvals.** Under `accept: all`, only actions on the world wait: a push to GitHub main and anything that spends
  money. Everything else is answered by policy, recorded and undoable.

## 1. The factory as a control system

### 1.1 The boundary

| Endogenous (inside, moved by the factory's loops) | Exogenous (inputs no factory valve controls) | Excluded (left out, and why) |
|---|---|---|
| requests waiting, changes in progress, commits on main not yet covered by a full suite, failing tests on main, disabled tests, regressions found after merge, the owner's open decisions, the day's AI spend | what the owner asks for and when, the owner's attention, the AI provider's limits and outages, Docker being up, other load on the Mac, flaky tests' luck | the owner's own work model and its record (private); the content of conversations (kept by Claude Code, never in git); quality as the owner judges it by using the product (seen only through new requests and regressions they report) |

The disturbances are modelled (invariant 7): the owner's requests are the inflow nobody here controls, and so are the
provider's usage limit and a Docker outage. Both already pause runs rather than fail them (dev/README.md, *A usage-limit
stop is a pause*; *An outage is a pause*). Those two lessons are kept as they are.

### 1.2 Stocks

Each stock is a count across many objects, never one object's state (MODELLING-WELL.md, *Aggregate, not per object*).

| Stock | Unit | Counted from | Why it is a stock |
|---|---|---|---|
| `requests-waiting` | requests | a `request` materialization: the owner's asks, not yet started | the backlog: it fills at the owner's pace and empties at the factory's |
| `changes-in-progress` | changes | a `change` materialization: an agent briefed, not yet pushed or given up | work in progress; Little's law ties it to lead time |
| `commits-unverified` | commits | commits on main newer than the last full unit-suite pass | the debt that merge-then-test creates on purpose; the full suite drains it |
| `failing-tests-main` | tests | the newest full run's failures on main, by test id | the inner loop's error. It is not 0/1: three failures are worse than one |
| `tests-disabled` | tests | `tests/broken_by_redesign.txt` and quarantine | measured: 174 today. A stock that only grows under merge-then-test unless something drains it |
| `regressions-open` | regressions | defects the owner or a suite found after the change that caused them was pushed | escaped defects: the outer quality measure |
| `decisions-open` | decisions | the Inbox entries waiting for the owner | the owner's attention is the scarcest resource; this is its queue |
| `suites-running` | runs | suite processes on the host (the watchdog's tag) | protection, not production: held at most 1 |
| `ai-spend-today` | dollars | the cost ledger | a budget stock, already modelled (`dev/model/budget.yaml`) |

A **dormant stock** is kept: `regressions-open` sits at 0 for days and fills only when a valve fails (the suite did not
run, or the fixer stalled). It earns its place through the extreme-conditions tests, not through day-to-day variation
(joint-structure-search.md §6.1).

### 1.3 Flows

```
owner asks ──► requests-waiting ──briefed──► changes-in-progress ──pushed──► commits-unverified ──covered by a full run──► (cloud)
                                                     │                               │
                                                     └──given up──► (cloud)          └──run found failures──► failing-tests-main ──fixed──► (cloud)
redesign ──disabled──► tests-disabled ──re-enabled or deleted──► (cloud)
```

Every flow is an event in the record (`request.made`, `change.briefed`, `change.pushed`, `suite.passed`,
`suite.failed`, `test.disabled`). Nothing is a timer reading.

### 1.4 Goals

| Goal | Holds | Tolerance | Stall | What it says when it stays off |
|---|---|---|---|---|
| `main-healthy` | `failing-tests-main <= 0` | 0 | `{by: 1, within: {runs: 3, time: 4h}}` | the fixer ran three times and nothing improved: stuck, and the reason |
| `main-covered` | `commits-unverified <= 20` | 5 | | "no full run since 14:20: the suite slot is held by ..." |
| `disabled-tests-falling` | `tests-disabled <= 0` | 10 | `{by: 5, within: 3d}` | a slow goal: weeks, not hours |
| `requests-moving` | the age of the oldest waiting request `<= 1d` | | | which request, and why it waits |
| `owner-attention` | `decisions-open <= 3` | | | only real decisions count (the Inbox rule) |
| `one-suite` | `suites-running <= 1` | 0 | | a protection goal (an interlock), not a loop |
| `ai-budget` | `ai-spend-today <= cap` | | | kept as it is |

### 1.5 Controllers, valves and their rungs

Invariant 4: every agent shows its rung. The table below lists who fills each role today, measured from the
repository's history and `ergostat.yaml`.

| Role | Senses | Decides | Acts through (valve) | Agent today | Rung today |
|---|---|---|---|---|---|
| Coordinator | the owner's words, main, the suites, the agents' reports | which change next, who builds it, when to run a suite, when to spawn a fixer | briefs (spawns an agent), runs a suite, pushes | a Claude Code session for the owner | AI (`ergostat.yaml` says `kind: person`: wrong, see §2) |
| Builder | its brief, its worktree, its targeted tests | how to make the change | commits, rebase, push to main | a background agent in a worktree | AI |
| Fixer | the failing tests | the fix | commits, push | a background agent the coordinator spawns by hand | AI |
| Reviewer | a diff | approve, fix or park | a verdict event | `dev/` reviewer session | AI (mostly bypassed this week) |
| Pipeline manager | every standing trigger | continue, reapprove, file, ask | `manage.py` tools | `dev/` AI block, every 2 h or on a break | AI |
| Full-suite run | main's head | nothing: it measures | (none: a sensor) | `suite_watch.py` in the container | program |
| Targeted tests | a branch's diff | which tests to run | (none: a sensor) | `scripts/affected_tests.py` | program |
| Flake classifier | a failure run twice | flaky or real | a `flake` item | `dev/bin/flakes.py` | rule |
| Park resumer | parks and what they wait for | resume | `gap.resumed` | `dev/bin/parks.py` | program |
| Upgrader and switcher | a green main | switch, revert on bad health | the instance's `current` | `dev/bin/live.py`, `drain.py` | program |
| The owner | the product in use, the Inbox | what to build, what is good | requests, decisions | the owner | person |

Two things stand out. Every *decision* this week was made by one AI session, and most *measurement* is already done by
programs. So the refactor path (invariant 5) has a clear target: the coordinator's decisions.

### 1.6 Cascades and hierarchy

**A cascade** is an outer loop that sets the setpoint of a faster inner loop. The factory has two worth declaring.

1. **Quality cascade.** The outer loop holds `regressions-open` near 0 over days. It sets how broad each change's
   targeted test selection must be: the inner loop's setpoint. The inner loop, per change, holds "the selected tests
   pass" before the push. When regressions escape, the outer loop widens the selection (for example, add the tests of
   every module that imports a changed one). When none escape for a week, it narrows it again, which buys speed. This
   is LP1 inside LP2 of the coordinator notes (proposals/coordinator/07-loops.md), and it is `adapt:` with `sets:`.
2. **Coverage cascade.** The outer loop holds `main-healthy`. It sets `main-covered`'s setpoint: while main has failed
   tests this week, at most 5 unverified commits; while it has been clean, at most 30. The inner loop runs the full
   suite when that count is reached.

The rule from CONTROL-PATTERNS (*Cascade loops*) applies: the inner loop must be several times faster than the outer
one. That holds here: a targeted run takes minutes, while escaped regressions are counted over days.

**Hierarchy.** The coordinator supervises builders. In control terms that is supervisory control, not a cascade:
the coordinator gives each builder a goal (the brief and its definition of done) and a budget, and each builder runs
its own inner loop (edit, run the targeted tests, fix) until the goal is met or `stall:` says it is stuck. The
coordinator sees each builder only through its events (`change.briefed`, `change.pushed`, `change.stuck`), never by
reading its context. That is what makes the coordinator's role replaceable (§5).

```mermaid
%%{init: {"theme": "neutral"}}%%
flowchart LR
    R["owner's requests (disturbance)"] --> RW["requests-waiting"]
    RW --> CO["coordinator (AI)"]
    CO -- "brief + done-when" --> B["builders (AI): inner loop on targeted tests"]
    B -- "change.pushed" --> CU["commits-unverified"]
    CU -- "on: rises-by 5, at-most 2h" --> FS["full suite (program)"]
    FS -- "suite.failed" --> FT["failing-tests-main"]
    FT -- "on: rises-by 1" --> FX["fixer (AI)"]
    FX -- "change.pushed" --> CU
    RG["regressions-open (outer)"] -- "adapt: sets test breadth" --> B
```

## 2. What changed since the earlier design, and what to revise

The factory in `dev/` was designed on 2026-11-19 to 22, for a world where every change was a gap. Each gap was
defined, built, reviewed by a disagreeable AI, landed by a merge queue behind four suites, and installed with a
revert. Since then, five things changed.

1. **The owner chose merge-then-test** (2026-11-26). Push after the targeted tests pass; run the full suite after, on a
   worktree; fix on main. The merge queue's gate was the opposite policy.
2. **No approvals** (2026-11-30). Under `accept: all` everything is answered by policy. Only actions on the world wait.
3. **Modelling can now infer dynamics.** modelling3 drafts stocks, flows, observed loops and cascades through the
   judge and the change pipeline. The joint structure search exists as a library.
4. **Goals have primitives** that the factory's hand-written programs (`watch.py`, `parks.py`, `pools.py`, the kept
   slot) re-implement: level triggers, `after:` with backoff, `stall:`, `fresh:`, `adapt:`, `drift:`, `champion:`.
5. **Isolation became a hard rule.** One suite at a time, in the container, under the watchdog. Tests can no longer
   write the owner's `~/.ergostat` (the home guard, dbc63d24f). Agents work in their own worktrees.

### Keep

| What | Why |
|---|---|
| Sessions in containers behind the egress proxy (`dev/agent/`) | the strongest isolation the factory has; fixers and builders should use it too |
| A usage-limit stop and an outage are pauses, not failures | measured useful; they became defaults for every user (factory-lessons.md) |
| Parks say what they wait for, and are resumed when it clears (`parked_for`) | a goal that stays off says where it is stuck |
| Runs outlive the engine; a switch with a health check and an automatic revert | right for a factory that upgrades itself |
| `measure-runs` for loaded, repeated measurements | the only honest way to judge a timing claim |
| The record as items: request, change, session, intervention, lesson | what the owner cares about is an object |
| Lessons carried into briefs (`dev/knowledge/`) | the cheapest quality loop there is |
| The daily cap that fails closed | an AI spend that cannot be read stops the runs |

### Change

| What | From | To |
|---|---|---|
| The gate before main | merge queue behind four suites, then push | targeted tests, then push; the full suite drains `commits-unverified` after (the coverage cascade) |
| Review | every gap, before merge | sampled, after merge, as a sensor of escaped defects; per feature, not per change (proposals/review-at-the-feature.md) |
| The coordinator's agent | `kind: person` (ergostat.yaml, while its description says it is a Claude session) | `kind: ai`. Invariant 4: show the real rung |
| Pacing | 221 `every:` timers in `dev/model/`; the pipeline manager on `every: 5m` and a 2 h schedule | `on:` level and event triggers with an `at-most:` heartbeat; `pacing: auto` once its default is measured |
| Suite slots | up to 6 at once (`machine-quiet`: `suites-running <= 6`), a kept slot for the queue | one at a time across the host (`one-suite`), requests coalesced |
| Modelling of the factory | `uses: modelling` (the old AI improver on haiku) | `use: modelling3`, on a copy of the record first (§3) |
| Inbox asks | push, switch, `close`, `park`, `pool`, `change` all asked | answered by policy under `accept: all`; only the push to GitHub and spending above the cap wait (open question 1) |
| Where the record lives | the factory's instance home | its own `ERGOSTAT_HOME`, never `~/.ergostat`; modelling and experiments on a copy |

### Drop

| What | Why |
|---|---|
| The merge queue as a gate, batches, bisected batches, the kept slot | merge-then-test replaces them; the full suite still runs, but as a sensor after the push |
| Stacked branches (`stack.py`, `deps.py stacked`) | they existed to raise the queue's throughput; with no queue, builders rebase onto main |
| Per-gap AI review as a gate | the owner decided against it for routine changes; review becomes a sensor |
| The pipeline manager's schedule-driven routine review | replaced by level triggers on the stocks above; the manager is kept only for what no rule decides yet (§5) |

The old model should not be edited in place. Build the new one beside it, then retire the old parts one at a time:
the **staged migration** of joint-structure-search.md §8, applied to our own model.

## 3. Modelling the factory from its own events

### 3.1 What goes in the record

Today the factory's real decisions leave almost nothing in an ergostat record. They live in a Claude Code
conversation and in git. The first job is to record them as events, with their keys (keys are the core: the one thing
asked of a record is that events carry their keys).

| Event | Key | Source | Collector |
|---|---|---|---|
| `request.made`, `request.started`, `request.done` | `request` | the coordinator, when the owner asks | one line the coordinator writes per ask |
| `change.briefed`, `change.pushed`, `change.given-up` | `change` (the worktree branch) | the coordinator's spawn; git | a git collector: commits reaching `github/main`, with their branch |
| `suite.started`, `suite.passed`, `suite.failed` | `run` | `suite_watch.py`'s final JSON line | a collector over the watchdog's logs |
| `test.failed`, `test.fixed` | `test` (pytest id) | the suite's report | the same collector |
| `test.disabled`, `test.enabled` | `test` | `tests/broken_by_redesign.txt` diffs | the git collector |
| `fixer.spawned`, `fixer.ended` | `change` | the coordinator | the same line as `change.briefed`, with `purpose: fix` |
| `guard.tripped` | `guard` | the home guard, the watchdog's kills | the collector |

These are generic events about a software project. Nothing in them is ergostat-specific, so the same collectors serve
any owner who develops software this way (invariant 1: the owner builds the units of work; `request` and `change` are
ours, not ergostat's).

### 3.2 Declared and inferred, kept apart

Invariant 11 says everything in the model must say whether it was declared or inferred. For the factory:

- **Declared by us:** the materializations `request`, `change`, `run` and `test`. We know their keys, and modelling2 should
  not have to rediscover them. Also the protection goals (`one-suite`, `ai-budget`) and every loop we hand over (§3.4).
- **Inferred by modelling3:** the stocks and flows of those materializations (which states work waits in), the loops it
  sees in the record (the coordinator spawning a fixer when tests fail; the coordinator running a full suite after a
  run of pushes), and their lags and setpoints. Each is marked `inferred:` and goes through the judge and the change
  pipeline.
- **The truth file.** Like `examples/aws-sim/loops.yaml`, we write down the factory's real loops (what each senses, its
  setpoint, what it acts on, its period and lag, the events that show it) in `dev/factory-loops.yaml`. It is never
  loaded; it scores what inference finds. This is how we will know that modelling works on us.

### 3.3 Run it on a copy

```sh
cp -r <factory instance folder> /tmp/factory-copy           # never the live one, never ~/.ergostat
ERGOSTAT_HOME=/tmp/factory-home ergostat -C /tmp/factory-copy run --foreground
```

```yaml
uses:
  modelling:
    use: modelling3
    with:
      accept: all              # on the copy: write whatever the judge passes, and watch what it does
      dynamics-events: 50000   # the newest events only: cost must not grow with the record
```

What to expect, honestly:

- **Materializations** within minutes. They are mostly declared already, so little is new here.
- **Stocks and flows** after the judge's 10-minute hold-out, if the stocks move in that time. Measured on the render
  farm: the first stock was written at 16 minutes (examples/modelling3-farm/README.md). The factory moves slowly
  (dozens of pushes a day, a few suite runs). The judge says "it waits for record in which it moves", so expect hours.
- **Loops**: a loop is written only after 12 held-out decisions follow the stock (`loopjudge.LEAST`) and fails only
  after 48. The coordinator spawns a fixer a few times a day, so an observed fixer loop needs days of record. If the
  pace is slower still, it may never be judged. Replaying past record (git history and the watchdog's logs back to
  26 November) should be tried first, since it gives about 8 days at once.
- **Not explained yet:** suite output is a log, and token use is a metric stream. modelling3 reads events, not logs or
  metric series. A test's failure must be made an event by the collector, not left in a log.
- **Not wired yet:** modelling3 calls the stage-1 layered inference. The joint search (stage 3), which found the
  workqueue's staffing loop where stage 1 did not, is a library modelling3 does not call
  (joint-structure-search.md §16).

### 3.4 The handover pattern, applied to us

The aws-sim handover went in three steps. Phase A: inference sees the simulator's own controllers, read-only. Then the
handover itself: the controller is switched off and re-implemented as a small ergostat loop. That loop is an aggregate
stock (`deployments-short`), a goal, `stall:`, and a 10-line valve script (`replace_pods.py`). It held 93.0%
availability against the simulator's own 94.5%, with a recovery median of 54 s against 35 s (measured, 2026-12-03,
examples/aws-sim/README.md). Phase C: inference sees the declared loop as ergostat's own.

For the factory, the "simulator's controller" is the coordinator's informal habit. Take the fixer:

| Phase | What happens | How we know |
|---|---|---|
| A: observe | the coordinator spawns fixers as now, and records `fixer.spawned` against `failing-tests-main` | modelling3 proposes an observed loop: `external` block, agent `kind: ai`, sensing `failing-tests-main`, acting on `tests-fixed`; it matches the truth file's lag and sign |
| B: hand over | the coordinator stops spawning fixers by hand, and a declared loop does it | `failing-tests-main`'s time above 0 is no worse than in phase A (the 93 vs 94.5 comparison, for us) |
| C: seen as declared | inference finds the loop and links it to the declared block instead of proposing a new one | no duplicate `inferred:` loop is drafted |

The declared loop, phase B:

```yaml
stocks:
  failing-tests-main:
    unit: tests
    description: tests failing on main's newest full run, across all tests (never 0/1 for "main is red")
    sensor: {materialization: test, state: failing}

goals:
  main-healthy:
    stock: failing-tests-main
    hold: "<= 0"
    stall: {by: 1, within: {runs: 3, time: 4h}}   # three fixers and not one test better: stuck, stop spending

blocks:
  spawn-fixer:
    type: program                       # the trigger is a rule; the fixer it starts is an AI session
    agent: fixer
    goal: {name: main-healthy, fresh: true}   # never a second fixer on a failure the first has not been measured on
    on: {stock: failing-tests-main, rises-by: 1, at-most: 2h}
    run: python3 dev/bin/spawn_fixer.py      # about 10 lines: the failing ids, one container session, its worktree
    out: flow.tests-fixed
```

## 4. The primitives that fit the factory

### 4.1 Level triggers instead of polling

| Today (a timer, or the coordinator remembering) | As a level trigger |
|---|---|
| "run the full suite now and then" | `on: {stock: commits-unverified, rises-by: 5, at-most: 2h}` |
| "a fixer when main goes red" | `on: {stock: failing-tests-main, rises-by: 1}` with `fresh: true` |
| the pipeline manager every 2 h, or after 30 min broken | `on: {stock: triggers-unanswered, rises-by: 1, at-most: 1d}`, a count of standing triggers no rule answered: it wakes only when a rule could not decide |
| "retry the push" | `on: {event: change.push-failed, after: 1m, backoff: {factor: 2, cap: 1h}}` |
| `gaps-ready` read `every: 1m` | a materialization stock counted from events is seen as events are recorded; no `every:` at all |

The heartbeat (`at-most:`) is the only clock left. It keeps a trickle from starving: one commit still gets a full run
within 2 hours. It is not a schedule.

**Measured caveat.** `pacing: auto` stays off by default. Its first measurement (aws-sim, 15 minutes each) was lower on
CPU and halved one gate's latency, but two runs differed as much on blocks it does not touch (NOTES.md, 2026-12-03).
For the factory, use explicit `on:` triggers now, where the behaviour is exactly what is written, and leave
`pacing: auto` for after repeated runs.

### 4.2 `stall:` and `fresh:`

- `stall:` on every goal an AI acts for. A fixer that does not fix and a builder that does not converge are the
  factory's integral windup: they spend money against a setpoint that cannot be reached. Stuck closes the gate and
  says why. It opens again only when the data changes (a new commit, a test fixed by someone else).
- `fresh: true` on every block whose effect is measured by a suite. Without it, a second fixer starts on the failure
  the first has already fixed but no suite has re-measured yet. That is dead time, and it overshoots by one fixer.

### 4.3 `drift:` on flakiness

A flaky test makes `failing-tests-main` noisy. The goal should not reopen, and spawn a fixer, on one bad run.

```yaml
goals:
  suite-stable:
    auxiliary: flaky-share            # failures that passed on an immediate rerun, over the last 20 runs
    hold: "<= 0.02"
    tolerance: 0.01
    drift: {threshold: 0.05, least: 3, each: suite.finished}   # reopened only on a sustained rise
```

When it drifts, the response is quarantine and a fix request, never a retry loop.

### 4.4 `champion:` for strategies

The factory chooses between strategies all the time: which targeted test selection to use (`affected_tests.py` or
a wider import-graph selection), which brief template, which model for a fixer. `champion:` keeps one winner and
replaces it only when a challenger scored better *on the same data*:

```yaml
goals:
  best-selection:
    hold: ">= 0.95"                   # share of later full-suite failures the selection would have caught
    champion:
      scored: selection.scored        # each strategy replayed on the same pushed commits
      of: data.strategy
      data: data.commits              # the commit range it was scored on
      score: data.caught
      better: higher
```

The data already exists. Every pushed commit has a targeted run and, later, a full run, so a strategy can be replayed
on history at no AI cost.

### 4.5 `adapt:` for budgets

- **The builder pool.** Hold the share of changes pushed without a fix-after at or above 0.9 by stepping the number of
  builders at once. More builders while quality holds, fewer when it drops.
  `adapt: {setting: builders, gain: 1, limits: [1, 6], each: change.pushed}`
- **The test breadth** (the quality cascade, §1.6): `adapt: {sets: goal.targeted-pass, ...}` on `regressions-open`.
- **The daily AI cap** stays the owner's alone. `adapt:` may move spending *within* it, never the cap itself.

### 4.6 The churn budget for factory-made changes

The change pipeline caps what modelling writes to a model: 20 points a day, costing additive 1, modify 2, split,
merge and re-key 3, delete 5, each change shadowed, dry-run, verified and reverted by policy if it regresses
(`changepipe.py`). Apply the same discipline to what the factory writes to **its own model**: `dev/model/`, the
prompts, the settings. When a loop tunes itself (a pool size, a test breadth, a brief template), that change goes
through the same pipeline, and is reverted by policy when `main-healthy` or `regressions-open` regress in the verify
windows. Changes to code on main are not model changes. They are governed by the coverage cascade, not by churn.

## 5. The rung ladder for factory roles

Roles move down in phases between neighbouring rungs: the candidate assists or shadows, then acts with the
incumbent's approval, then alone (`moving: {to, phase, sample}`, docs/bible/proposals/ladder-moves.md). Many AI roles
do several things, so moving one down usually means splitting it first (proposals/role-decomposition.md).

| Role, or part of one | Rung today | Target rung | The step, made visible |
|---|---|---|---|
| Run the full suite after N commits | AI (the coordinator remembers) | **rule** | `on: rises-by 5, at-most 2h`. It needs no shadow: the rule is exactly what the coordinator says it does |
| Spawn a fixer when tests fail | AI (the coordinator) | **rule** that starts an AI fixer | handover phases A to C (§3.4) |
| Classify a failure: flaky, environment or real | AI (the coordinator reads the log) | **program** with a narrow-AI fallback | rerun twice by id (flakes.py already does), the Docker check (outage.py already does); narrow AI only for a log that neither recognises |
| Bisect a failure to a commit | AI (fixers do it by reading) | **program**, AI fallback | `git bisect run` over the failing ids; AI only when the bisect is ambiguous (flaky on both sides) |
| Fix the failing test | AI | AI (stays) | measured: first-try fix rate. It stays AI until a program candidate exists |
| Rebase and push | AI (each builder) | **program** | a script with a fixed recovery: on a conflict, give it back to the builder |
| Disabled-test cleanup | nobody | AI (narrow), at low priority | a new role, gated by `disabled-tests-falling` and the budget |
| Review | AI (disagreeable reviewer) | **rules** plus a sampled narrow AI | the mechanical checks first (an employer-name grep, writes under the owner's home, a new `.tsx` under `components/`), then a sampled AI review after merge |
| The pipeline manager's triggers | AI | **rules**, the manager kept for what is left | each trigger it answers the same way three times becomes a rule (`reapprove` after an environment failure is one) |
| Choose the next change | AI (the coordinator) | AI, assisted by a program | a program ranks requests by age and dependencies; the coordinator chooses. Its agreement is the evidence for the next step |
| The coordinator, as a whole | AI | **decomposed** | it shrinks to what is left once the rows above have moved |

Each move is an object with a page and a history (`ladder.moved`, `ladder.compared`). A retired role is shown as a
success (invariant 4). The first two rows need no shadow phase, because the rule *is* the stated policy. They are a
day's work and remove the two decisions the coordinator forgets most.

## 6. Safety and isolation: this week's lessons as goals and sensors

| Lesson | As it is now | In the factory model |
|---|---|---|
| One suite at a time; the Mac has kernel-panicked three times (two thread exhaustions, one sandbox profile) | a rule in CLAUDE.md; the watchdog (`suite_watch.py`) kills a run past 1,500 threads or 6 GB | stock `suites-running` from the watchdog's tag; goal `one-suite` (`<= 1`) as an **interlock**: a suite request waits, and is coalesced with the next rather than queued twice |
| Heavy work inside the container, under kernel limits (4096 threads, 12 GB, half the CPUs) | `scripts/in_container.sh` | a permissive: the suite valve refuses to start on the host while Docker is up. A Docker outage is a pause, as now |
| Tests never write the owner's `~/.ergostat` | the home guard: `FORBIDDEN_ERGOSTAT_HOME`, `ForbiddenHome` (dbc63d24f) | each trip is a `guard.tripped` event; stock `guard-trips` with goal `<= 0`; a trip is a **regression**, and starts a fixer at once |
| Agents never touch another agent's worktree, and never prune one | each agent works in its own worktree; said in every brief | a sensor: a change's commits touch only its own branch, and `git worktree list` loses no entry it did not make. A violation is a `guard.tripped`. Better still, mount only the agent's own worktree (`ERGOSTAT_WORK`) |
| SQLite on a folder mounted into the container failed in long runs | reported in this week's sessions; I found no write-up of it in the repository | long runs keep their `ERGOSTAT_HOME` on the container's own disk, never a bind mount; a `store.error` event counted, goal `<= 0`. It needs a short write-up and a reproduction first |
| Cost that grows with the record is a bug (ergostats slow down after 10 hours) | the owner's rule | goal on the factory's own engine: request p95 and fold time held flat as the record grows (a `drift:` on latency). modelling3 reads at most `dynamics-events`, never the whole record |
| No employer names in tracked files | CLAUDE.md | a rule in the pre-push check (a grep against a private list kept outside the repository) |
| The owner's work model stays private | never read | outside the boundary (§1.1); no collector reads outside the repository and the factory's home |

These are protection (layer 1 of the coordinator notes), not control loops. They sit outside the blocks they guard,
trip rather than regulate, and are never adapted by the factory itself. Loosening one is the owner's decision alone.

## 7. A phased plan

Each phase gives a sensor and a goal that say whether it works, and names its risks. Each is small enough to push on
its own.

### Phase 1: record the real factory (half a day)

- **What.** A new small model, `dev/v2/ergostat.yaml`, beside the old one. It holds the materializations `request`,
  `change`, `run` and `test`; a git collector (commits reaching `github/main`, by branch); a collector of the
  watchdog's final lines; the coordinator writing one event per ask and per spawn. It observes only, with no valves,
  and runs in its own `ERGOSTAT_HOME`.
- **Works when.** The stocks `commits-unverified`, `failing-tests-main`, `tests-disabled` and `changes-in-progress`
  read the same numbers the coordinator would give by hand. Goal `main-covered` reads off with a reason when no full
  run has happened.
- **Risks.** The coordinator forgets to write its events (mitigate: the git collector finds most changes on its
  own). Collectors that re-read whole logs grow in cost (read from a saved offset).

### Phase 2: the first two loops (the same day)

- **What.** `run-full-suite` (a rule: `on: rises-by 5, at-most 2h`, one at a time, in the container) and
  `spawn-fixer` (§3.4), with `stall:` and `fresh:`. The fixer is a container session as in `dev/agent/`.
- **Works when.** `commits-unverified` stays under its setpoint with no reminder from the owner or the coordinator.
  Time with `failing-tests-main > 0` is no worse than in the week before (measured from git and the logs).
- **Risks.** A fixer that pushes a wrong fix (the next full run catches it, and `stall:` stops a third try). A suite
  run that collides with an agent's own suite (the `one-suite` interlock).

### Phase 3: modelling3 on a copy (a day to set up, days to judge)

- **What.** Write the truth file `dev/factory-loops.yaml`. Replay 8 days of git and watchdog history into a copy, with
  `use: modelling3`, `accept: all`, and score what it finds.
- **Works when.** It finds the declared materializations' stocks and flows (precision and recall against the truth file).
  It finds the coordinator's "full suite after a run of pushes" loop with the right sign. It drafts nothing per
  object (no `one-object-stock` notes).
- **Risks.** Too few decisions to judge a loop (12 needed). The coordinator's habits are irregular and may read as no
  loop at all. Logs are not explained. That is a finding, not a failure, and it is the honest test of modelling3 on a
  real, slow, human-and-AI system.

### Phase 4: wire the search and the cascades (a week)

- **What.** Call the joint search from modelling3 (joint-structure-search.md §16 says the two calls). Declare the
  quality cascade (`adapt:` on test breadth from `regressions-open`) and the coverage cascade. Add `drift:` on
  flakiness and `champion:` on test selection, replayed on history.
- **Works when.** The search beats stage 1 on the factory's copy, as it did on `workqueue` and `lagged`.
  `regressions-open` stays at 0 while the selection narrows. Phase C of the handover: the fixer loop is recognised as
  declared.
- **Risks.** The search's materialization precision falls where it adds kinds (workqueue's stocks P 0.94 to 0.82). The
  cascade's outer loop is slow, so its tuning is noisy.

### Phase 5: move roles down and retire the old factory (weeks)

- **What.** The ladder moves of §5, one at a time, each with its comparison. The old `ergostat.yaml` parts that the
  new model replaced are retired by staged migration: each step a valid model, spread over days.
- **Works when.** The coordinator's decisions per day fall while throughput (changes pushed) and quality
  (`regressions-open`) hold. Each retired role shows as a success.
- **Risks.** Losing a lesson the old factory encoded in a program nobody reads. Mitigate by checking each retired
  program against factory-lessons.md's table first.

## 8. Open questions for the owner

| # | Question | My recommendation |
|---|---|---|
| 1 | Is a push to GitHub main an action on the world that waits, or a granted valve under `accept: all`? | A granted valve (that is how it works today), with the targeted tests as its permissive and the coverage cascade behind it. Never a force-push, never to `origin`. An alarm if main has stayed unhealthy for 4 hours |
| 2 | Build v2 beside the old factory model, or edit `ergostat.yaml` in place? | Beside it, in `dev/v2/`, then retire the old parts by staged migration. The old one encodes lessons that are easy to lose in an edit |
| 3 | Should fixers push without review? | Yes, under the same rule as builders. Review becomes a sampled sensor after merge, per feature |
| 4 | Should `tests-disabled` (174) be a goal that must fall? | Yes, slowly (`stall:` over days), drained by a low-priority narrow AI. Otherwise merge-then-test leaves the coverage debt permanent |
| 5 | Where does the factory's record live? | Its own `ERGOSTAT_HOME` under `~/ergostat-live/`, never `~/.ergostat`. All modelling and experiments on copies |
| 6 | Should the coordinator stay an AI session at the top? | Yes, for now, but it writes its decisions as events, so they can be modelled and moved down. Its role should shrink every week, measured as decisions per day |
| 7 | One suite at a time across the host, including the factory's own runs? | Yes. One slot, requests coalesced. The panics cost far more than the waiting |
| 8 | Is the factory's diagram (Dynamics, Blocks, Process) a page the owner wants? | Yes, as a default dashboard of existing panel kinds, built story then mockup then configuration, and nothing hand-built. Its first story: "is main healthy, and if not, where is its loop stuck?" |

## Where modelling is still weak (said plainly)

- **Slow to the first structure.** About 16 minutes to a first stock on a busy simulated system. Loops need 12
  held-out decisions, which is days for the factory.
- **Events only.** Logs and metric streams are not explained. A suite's output must be turned into events by a
  collector.
- **The search is a library.** modelling3 does not call it yet.
- **Sparse, irregular controllers.** A person's or the coordinator's habits are the hard case. aws-sim's on-call
  person (`incident-response` in its `loops.yaml`) acts 10 to 50 minutes late and rarely, and inference has not yet
  been scored on it.
- **One measurement of pacing.** `pacing: auto` is not proven yet. Use explicit `on:` triggers.
- **The factory decides rarely, so the evidence for each ladder move accumulates slowly.** Plan for weeks, not days,
  per move.
