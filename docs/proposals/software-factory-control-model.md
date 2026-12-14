# The software factory as one control model

Status: **proposal, revision 2** (2026-12-04), for the owner. Nothing here is built.

Revision 1 was rejected, in the owner's words: *"this software factory proposal is very minimalistic. I wanted to see if
things like running unit tests could be modeled as a unique block in a feedback loop, because sometimes we need to
re-run the failing tests to make sure they could pass, and that's a feedback loop. We could try to track the retries in
pytest or jstest or whatever, or we could export the initial unit test suite to a junit/xunit file and retry the failing
ones. We could use the result of the test suite as a valve to transition a lot of tests. There are commits, we could
build in a control loop that modifies projections to determine which commits can be merged, and if a build attempt
fails we can start bisecting, and that logic can live in the ergostat model instead of in Python scripts."*

Revision 1 stayed abstract: asks, an integrator, a registry. This revision models the factory's **mechanics**: tests,
suite runs, retries, flakes, quarantine, commits, merge eligibility, builds, bisection, verification, batches and test
selection, each as materializations, states, relations, stocks, flows, goals, blocks with their rungs, and valves that are
small programs with their size in lines. What revision 1 got right (the ask as the unit, WIP limits, the duplicate
registry, test-edit agreement, the integrator) is kept in §15, wired to these mechanics.

**How to read the YAML.** Every key is SPEC's as of today unless marked `# proposed`. Each was checked by reading
docs/SPEC.md (the section is named where it matters), not yet by `ergostat check`. In prose, **(today)** and
**(proposed)** say the same. The bisection mechanics are [cicd-control-model.md](cicd-control-model.md)'s (`bisect:`,
§2 there); this document wires them to the factory's own materializations and does not repeat them.

Read with: [cicd-control-model.md](cicd-control-model.md), [docs/FACTORY.md](../FACTORY.md),
[resident-agents.md](resident-agents.md), [supervisor.md](supervisor.md), [learning-systems.md](learning-systems.md)
§2.1, [docs/CONTROL-PATTERNS.md](../CONTROL-PATTERNS.md), [docs/MODELLING-WELL.md](../MODELLING-WELL.md) (*Aggregate,
not per object*), and the old factory's code and records (dev/bin/queue.py, verify.py, halves.py, batches.py,
flakes.py, escapes.py, landing.py; dev/model/guarantees-*.yaml; dev/records/merge-pipeline-*.md, regression-*.md,
flake-*.md).

## In one page

- **Tests are items; a suite run is a valve that moves thousands of them at once.** Every test case is an item of the
  materialization `test` (never-run, passed, failed, retrying, flaky, quarantined, fixed, skipped, removed). A suite run
  writes JUnit XML (pytest's built-in `--junitxml`; jest-junit; most runners have one), and a 110-line ingest turns it
  into a few events, each folded into many test items by today's `each()` key (SPEC §5a, *The key*). Stocks count tests
  in states: failing, retrying, flaky, quarantined. No stock is about one test.
- **The retry loop is in the model.** A run that ends with failures is queued again, for just those tests, 30 seconds
  later and then 60, at most twice: one event rule with `after:` and `backoff:` (today, SPEC §9.3). A test that passes
  on retry on the same commit becomes `flaky`, its count kept; one that fails again stays `failed`, and only then does
  it count against the mainline. A chronic flake is quarantined by a rule, released by a rule once a commit that
  touched it is followed by five green runs, and the quarantine is a list the owner sees, held small by a goal.
- **Commits are items, and merge eligibility is computed in the model.** A commit moves pushed, built, testing,
  tested, mergeable, merged, verified (or sent-back, culprit, reverted). Whether it may merge is a computed field that
  reads its selected run, its stack, its conflicts and its test-expectation agreements, through relations
  (today, SPEC §5a, *A computed field that reads another item*), and says *why not* in words. An event rule moves the
  eligible ones on; a 40-line merge valve acts, and only while main is green after retries.
- **A red mainline starts a bisection in the model.** The goal `tests-green` (tests failing on main, after retries,
  `<= 0`) carries the CI/CD proposal's `bisect:` section over this model's `commit` items: suspects are the merged,
  unverified commits in order; the culprit is a state; a revert valve takes it and every commit stacked on it; a full
  run verifies again. Bisection never starts on a test the retry loop has not yet believed.
- **Merge first, verify after; batch size is a loop.** Verification runs when the commits merged since the verified
  point pass a setpoint or the oldest passes two hours (two goals and one gated valve, today). The setpoint is the
  batch size, moved by `adapt:` on the share of verify runs that come back green (today).
- **Test selection is a cascade.** A commit runs the tests that cover what it touched (a test→file relation), at a
  breadth set by a setting; `adapt:` widens it when culprits get past their selected tests and narrows it when they do
  not. The full suite runs on every verification regardless.
- **Every decision is in the model; the programs only act.** Twelve programs, about 520 lines together (§12), against
  16,409 in `dev/bin/` today. Each is listed with what it does and why it decides nothing. The judgement calls rules
  cannot make (an ambiguous culprit, a duplicate solution, a changed test expectation) go to the resident integrator,
  and each of its answers is evidence for a future rule.
- **Stage 1 is concrete and testable on replays**: tests as items and the retry loop, on this repository's own pytest
  suite exported to JUnit, read-only beside today's workflow (§14). It needs no new ergostat feature.

### The loops, in one line each

| # | Loop | Senses | Decides (in the model) | Acts through | § |
|---|---|---|---|---|---|
| 1 | **Retry** | a run ended with failures | rule `retry`: again, just those, after 30 s × 2ⁿ, at most 2 times | `run-tests` | 4 |
| 2 | **Flake** | tests that passed on retry on the same commit | the fold makes them `flaky`; `flakes-few` with `drift:` reopens on a sustained rise | the fixer (a builder) | 4 |
| 3 | **Quarantine** | chronic flakes; the list's size and age | rule `quarantine` in, rule `release` out | `run-tests` deselects them | 4 |
| 4 | **Merge eligibility** | each tested commit's run, stack, build, conflicts, agreements | computed `blocker`; rules `mergeable`, `send-back` | `merge` | 5 |
| 5 | **Verify** (merge first, verify after) | commits merged and not verified, and their age | `main-covered`, `main-fresh`; rules on their misses queue a full run | `run-tests` | 7 |
| 6 | **Bisect and revert** | tests failing on main after retries | `bisect:` on `tests-green` | `probe`, `revert` | 6 |
| 7 | **Batch size** | share of verify runs green | `adapt: sets: goal.main-covered` | the setpoint of loop 5 | 7 |
| 8 | **Selection breadth** | share of commits whose selected run caught what broke | `adapt:` on the setting `selection-breadth` | `select` | 8 |
| 9 | **Escapes** | verified commits later reverted (the full suite missed them) | rule `test-gap` opens a change for the missing test; `escapes-few` reads stuck if they recur | a builder writes the test | 6 |
| 10 | **Build failures** | a build failed | rules: infrastructure (retry with backoff, no attempt spent) or code (send back) | `build` | 9 |
| 11 | **Interlock** | tests failing on main after retries | `merge`'s gate `goal: {name: tests-green, when: met}` | `merge` stops; probes and reverts go on | 5 |
| 12 | **Builders at once** (revision 1) | share of changes landing clean | `adapt:` on `builders-at-once` | the builder pool | 15 |
| 13 | **Test expectations** (revision 1) | a commit weakening a test | the integrator agrees or refuses, with a reason | eligibility (loop 4) | 15 |

## 0. What the old factory did, and where each piece goes

The old factory's CI/CD was about 2,800 lines of Python (`queue.py` 1,437, `verify.py` 741, `batches.py` 318,
`landing.py` 152, `halves.py` 137) and its flake and escape bookkeeping another 270 (`flakes.py`, `escapes.py`). The
CI/CD proposal's §1 reads each mechanism as a control part. The factory-specific ones, and where they go here:

| Old mechanism (where) | What it is in control terms | Here | § |
|---|---|---|---|
| A red run's named tests rerun alone twice; 1 to 3 that pass are excused as flakes (`queue.excusable()`, `excused()`) | a noise filter: a measurement repeated before it is believed | the retry rule and the `test` fold | 4 |
| `flakes.py`: one writer of a flake's state under a lock; fixed after `flake_fixed_after` green runs naming it PASSED | a debounced state machine kept in a program | the `test` materialization's computed state; no program, no lock (the fold is the one writer) | 2, 4 |
| `tests/quarantine.txt`, added and released by hand; `held.py` counts it | a list kept in a file, a stock read by a script | `quarantined` is a state; rules add and release; the stock counts items | 4 |
| `guarantees-flakes.yaml`, `guarantees-quarantine.yaml`: goals declared, "unserved until wired" | goals with no actuator | the same goals, served by the retry, quarantine and fixer loops | 4 |
| `queue.picks()`, `stack()`: approved gaps in rank order, dry-merged, stacks whole and bottom-up | a dispatcher with a feasibility check and precedence | `takes:` with `unblocked: true` over the `stacked_on` relation (`starts_at`), the merge valve's dry merge | 5 |
| `queue.browser_wanted()`: the browser suite only when a batch touches its paths | test selection by path | the `select` valve at a breadth the model sets | 8 |
| `verify.due()`: 1,500 lines or 2 hours since `verified` | send-on-delta with a heartbeat | `main-covered`, `main-fresh` | 7 |
| `run/pools.json` `batch` halved after a run that settled nothing | an adaptive setting | `adapt:` on the verify green share | 7 |
| `halves.py`, `first_red`, parallel rounds of prefixes | a search | `bisect:` | 6 |
| `verify.revert()` with `Stacked-on:` descendants, newest first | correction with a closure | the `revert` valve; dependents found by today's broadcast `every()` | 6 |
| `escapes.py` over `This reverts commit` | a sensor | the git-log collector's `commit.reverted`; the flow `escapes-14d` | 5, 6 |
| `batches.py`: each batch an item, its runs as events | the right instinct: runs as items | `suite-run` items, and each run's trace | 3 |

## 1. The whole picture

```
                 ┌──────────────────── selection-breadth ◄── adapt ◄── selection-catches ◄─────────────┐
                 ▼                                                                                      │
 builder ──► commit pushed ──build──► built ──select──► testing ──run-tests──► tested ──rule──► mergeable ──merge──► merged ──verify──► verified
  (AI)          │ (program)                (program)          ▲ │  (program)      │ eligible?       (program)    │  (full run)
                │                                             │ │                 │ (computed)                    │
                ▼                                             │ ▼                 ▼                               ▼
           build failed ──rules──► infra: retry, backoff      │ suite run failed  sent-back ◄── why_not      tests-green missed
                           └────► code: sent back             │   │                                              │
                                                              │   └─ retry rule (30 s, 60 s; ≤ 2) ─┐             ▼
                                                              └────────────────────────────────────┘        bisect: probes ──► culprit
                                                                                                                   │
       test items ◄── each(): one run moves thousands ── junit-ingest ◄── JUnit XML                    revert (+ stacked) ──► reverted
         never-run → passed → retrying → failed | flaky → (quarantined) → fixed                        │
                                                                                                      verify again ◄──┘
```

Three kinds of item carry the factory's state, and each has its own page (CLAUDE.md, *What the owner cares about is an
object*): a **test**, a **suite run**, a **commit**. Builds and bisections are items too. Asks and changes (revision
1) sit above commits: a change is built as one or more commits.

**Which tests' states describe what.** A test's state describes **the mainline**: what it does on main's tip. Runs on
a builder's commit before it merges (selected runs) and bisection probes on past trees fold into the commit and the
probe, never into the test's state, except as flake evidence (§2.4). That one rule keeps "tests failing" meaning
"main is red", which is what bisection and the merge interlock need.

## 2. Tests as items

### 2.1 Where the results come from: JUnit XML, and retries outside the runner

| | Retries inside the runner | JUnit XML out, retries by ergostat |
|---|---|---|
| How | pytest-rerunfailures (`--reruns 2`), jest's `jest.retryTimes(2)`, Maven Surefire's `rerunFailingTestsCount`, `go test` wrapped by gotestsum `--rerun-fails` | the runner runs once and writes JUnit XML: pytest `--junitxml=PATH` (built in, no install; works under pytest-xdist, the controller writes one file), jest with the jest-junit reporter, gotestsum `--junitfile`, cargo-nextest's JUnit output, Surefire's own reports. ergostat queues a second run of just the failed ids |
| What the record sees | one verdict per test per run; whether it took retries is in a runner-specific report, when at all (Surefire writes `<flakyFailure>` and `<rerunFailure>` elements; most reporters write nothing) | every attempt is a run of its own, with its trace, its tree, its time and its result; a flip is a fact in the record |
| Who decides how many retries, when, alone or in parallel | the runner's flag, the same for every test, every time | the model: a parameter now, a setting an outer loop moves later (§4.5) |
| Cost on this machine | retries inside the suite's own workers, under its load | a second run of a few tests, in the container, after a pause, one suite at a time (CLAUDE.md) |
| Can it tell flaky from order-dependent? | no | yes: retried first in the suite's own mode, then alone (§4.2) |

**Recommended: export JUnit and retry outside the runner, with the runner's own retries off.** Retries inside the
runner hide the very thing the loop is for. Keep them only where ergostat **observes** a CI it does not run (the CI/CD
proposal's §4.1): there the ingest reads Surefire-style `<flakyFailure>` elements when the reporter writes them, and
otherwise sees only the final verdict.

JUnit XML is a family of dialects, not a standard. What the ingest reads is the common core: `<testsuite>` and
`<testcase classname name file? time>` with `<failure message type>`, `<error>`, `<skipped>`, and `<system-out>`. The
test id is made from what the runner gives (pytest's `classname` is the dotted module path; `file` when present), and a
runner whose ids differ gets a small id rule in the ingest's options, never a code change in ergostat.

### 2.2 The ingest valve: `junit_ingest.py` (about 110 lines)

It reads one JUnit file and prints events. It decides nothing: which outcome a case had is the XML's; what that means
for the test is the materialization's fold.

- **One `suite.finished` event about the run** (`suite-run/N`): the outcome (`passed`, `failed`, or `unknown` when the
  file is missing, unreadable or holds a collection error), the counts, the minutes, the first 50 failed ids, how many
  cases flipped (failed on this commit before, passed now), the JUnit path; for a run on main, its tip's sha and
  first-parent position (`tip`, `tip_seq`: `git rev-list --count --first-parent`), which verification reads (§5.1).
- **`suite.cases` events, about the run, in chunks of 500 cases**: `ids` (the cases' test ids) and `r`, a map from id
  to `{n: name, o: outcome, d: seconds, m: message (300 characters), s: signature, f: file}`; plus the run's `kind`,
  `commit`, `tree`, `mode`, `attempt` and `failed` (its total), so the test materialization's rules can read them (§2.4); on a
  retry of a commit's own tree, `passed_after_fail`, the ids that failed at attempt 0 and pass now.
- **The failure signature** is the exception's type and the deepest frame in the repository's own files, normalised
  (line numbers and addresses dropped), hashed to 12 characters. Two tests failing with one signature are probably one
  cause. It is a fingerprint, not a judgement.
- **Delta mode** (the default once stage 1 has measured it, §14). A passing test that was passing is not written: the
  ingest reads the tests not in `passed` with one `$ERGOSTAT_READ` call (a few hundred at most) and writes every case
  whose outcome differs from the test's `last_outcome`, every failure, and every case of a test in a watched state
  (failed, retrying, flaky, quarantined, never-run). A full run that no longer has a test the materialization holds says
  `test.gone` for it (deleted or renamed). This is a filter on what to say, the way a send-on-delta sensor is; the
  fold still decides every state.

**Why chunks of many cases, not one event a case.** This suite is about 6,300 test functions, more cases after
parametrisation. One event a case is about 6,000 events a full run; at twenty full runs a day, 120,000 events a day
for mostly "still passing". The owner's ergostats already slow down with the record (MEMORY: *long-run slowdown*), so
the record must grow with what changed, not with what ran. One chunk event folded into 500 items costs one fold per
item, as 500 events would, but one row in the record.

### 2.3 Batch transitions of many items by one run: already possible

The owner asked whether the suite's result can be the valve that transitions many tests. It can, today, with no new
feature:

- **`each(LIST)` in a key field** (SPEC §5a, *The key*): one event applies to every object its list names, `test:
  each(data.ids)`. Each object folds the event once.
- **`id` in a value** (SPEC §5a, *Expressions*): "the object the event folds into: with `each(...)` ..., the one this
  fold is for, so `w: data.grad[id]` gives each its own value". So `last_outcome: data.r[id].o` gives each test its own
  outcome from one event.
- **`item` in a value**: the object's fields before this event, so a fold can compare what was with what is
  (`item.last_outcome`, `item.commit`) without a program reading it first.
- **`every(STATE, ...)`** (*The key*, the broadcast): one event to every object in some states, used below to tell the
  failing and flaky tests that a commit touched their files.

What is **not** possible, and not needed: `takes:` is one run per item (SPEC §9.5), so a block cannot lease 6,000 tests.
The suite run is the leased item; the tests are moved by the events its run prints. That is the right shape anyway:
the run is the unit of work, and a test is a thing the work observes.

### 2.4 The `test` materialization

```yaml
# today, every key (SPEC §5a: fields, computed fields, kinds of event, each(), every(), item, id, final; §7b param)
materializations:
  test:
    query: type in ['suite.cases', 'commit.landed', 'test.quarantined', 'test.released', 'test.gone', 'probe.flaky', 'test.expectation-changed', 'test.expectation-agreed']
    key: test
    name: name
    description: one test case, as the mainline sees it; flake evidence from any run
    fields:
      test:          text                         # its id: SUITE:file::name[param], the ingest's id rule
      name:          text
      suite:         text                         # unit, browser, demo
      file:          {type: text, fold: first}
      last_outcome:  {values: [passed, failed, error, skipped]}
      commit:        text                         # the commit of the main run that last ran it
      duration:      number
      message:       text                         # the last failure's message, 300 characters
      signature:     text                         # the last failure's fingerprint
      last_failed_at: time
      passes_in_row: integer
      failures:      {type: integer, fold: add}
      flips:         {type: integer, fold: add}   # passed on retry on the same commit: ever
      flips_since_fix: integer
      last_flip_at:  time
      flake_kind:    {values: [retry, alone]}     # passed on a retry in the suite's mode, or only alone
      retry_pending: boolean
      fix_commit:    text                         # the newest commit that touched its file while it was failing or flaky
      fix_at:        time
      quarantined:   boolean
      expectation:   {values: [unchanged, changed, agreed, refused]}
      gone:          boolean
      chronic:       {type: boolean, from: "flips_since_fix != None and flips_since_fix >= param['chronic-flips']"}
      fix_ready:     {type: boolean, from: "fix_at != None and (last_failed_at == None or fix_at > last_failed_at) and passes_in_row != None and passes_in_row >= param['fixed-after']"}
      state:
        values: [never-run, passed, failed, retrying, flaky, quarantined, fixed, skipped, removed]
        from: |
          'removed'     if gone else
          'quarantined' if quarantined else
          'never-run'   if last_outcome == None else
          'skipped'     if last_outcome == 'skipped' else
          'retrying'    if last_outcome in ['failed', 'error'] and retry_pending else
          'failed'      if last_outcome in ['failed', 'error'] else
          'fixed'       if fix_ready else
          'flaky'       if last_flip_at != None and (fix_at == None or last_flip_at > fix_at) else
          'passed'
    relations:
      run:    {materialization: suite-run, cardinality: N:1}
      covers: {materialization: source-file, cardinality: N:M, inverse: covered_by}   # §8; filled by coverage-map
    final: [removed]
    events:
      main-case:                                  # a run on main's tip (full, or a retry of one)
        when: "type == 'suite.cases' and data.tree == 'main' and data.failed <= param['infra-failed-most']"
        test: each(data.ids)
        name: data.r[id].n
        suite: data.suite
        file: data.r[id].f
        last_outcome: data.r[id].o
        commit: data.commit
        run: data.run
        duration: data.r[id].d
        message: "data.r[id].m if data.r[id].o in ['failed', 'error'] else current"
        signature: "data.r[id].s if data.r[id].o in ['failed', 'error'] else current"
        last_failed_at: "time if data.r[id].o in ['failed', 'error'] else current"
        passes_in_row: "(current or 0) + 1 if data.r[id].o == 'passed' else 0"
        failures: "1 if data.r[id].o in ['failed', 'error'] else 0"
        flips: "1 if data.r[id].o == 'passed' and item.last_outcome in ['failed', 'error'] and item.commit == data.commit else 0"
        flips_since_fix: "(current or 0) + 1 if data.r[id].o == 'passed' and item.last_outcome in ['failed', 'error'] and item.commit == data.commit else current"
        last_flip_at: "time if data.r[id].o == 'passed' and item.last_outcome in ['failed', 'error'] and item.commit == data.commit else current"
        flake_kind: "data.mode if data.r[id].o == 'passed' and item.last_outcome in ['failed', 'error'] and item.commit == data.commit else current"
        retry_pending: "data.r[id].o in ['failed', 'error'] and data.attempt < param['retries-most']"   # the retry rule will run it again
      branch-flip:                                # a selected run on a commit's own tree: only its flips count here
        when: "type == 'suite.cases' and data.tree != 'main' and data.attempt > 0"
        test: each(data.passed_after_fail)        # the ingest lists the ids that failed at attempt 0 and passed now
        flips: 1
        flips_since_fix: "(current or 0) + 1"
        last_flip_at: time
      touched:                                    # a commit landed: each failing or flaky test whose file it touched
        when: "type == 'commit.landed'"
        test: "every('failed', 'retrying', 'flaky', 'quarantined')"
        fix_commit: "data.sha if item.file in data.files else current"
        fix_at: "time if item.file in data.files else current"
        flips_since_fix: "0 if item.file in data.files else current"
        passes_in_row: "0 if item.file in data.files else current"
      probe-flaky:                                # a bisection probe whose repeats disagreed (CI/CD §2.4)
        when: "type == 'probe.flaky'"
        test: each(data.ids)
        flips: 1
      quarantined:  {when: "type == 'test.quarantined'", test: data.test, quarantined: true}
      released:     {when: "type == 'test.released'",    test: data.test, quarantined: false}
      gone:         {when: "type == 'test.gone'",        test: each(data.ids), gone: true}
      expectation-changed: {when: "type == 'test.expectation-changed'", test: data.test, expectation: set('changed')}
      expectation-agreed:  {when: "type == 'test.expectation-agreed'",  test: data.test, expectation: data.verdict}
    show: [suite, last_outcome, failures, flips, signature, commit]
```

Notes on what was checked and what is uncertain:

- Every construct is SPEC's: a computed `state` with `values:` and `from:` (its moves are counted like an event-written
  state's); computed booleans read `param[...]` (the hyphen form for materialization expressions, §7b); `each()` and
  `every()` in the key; `id`, `item`, `current` and `time` in values; a plain value folded by its field's rule (`flips:
  1` with `fold: add`).
- **`touched` checks the commit's files against the test's own file.** That is the cheap fix signal: a commit that
  edits the test or the file it lives in. A fix elsewhere (in the code the test exercises) is seen through `covers`
  once coverage is mapped (§8), as `item.covers` against `data.files`; until then the integrator or a builder may say
  `test.fix-attempted` naming the commit, folded the same way (one more kind, and one more type in `query:`).
- **`run` is a relation, not a field**: a relation's field needs no `fields:` entry (SPEC §5a), and the main case's
  `run: data.run` fills it.
- **To confirm by `check`:** that `message: "... else current"` keeps the value when the case passed (it should: `current`
  is the field's value now), and that `every()` with states filters by a computed state (it filters by "those in
  these states", and a computed state is a state).
- **The infrastructure guard** is the `when:` of `main-case`: a run with more than `infra-failed-most` failures (50)
  moves no test. A whole run red at once is the machine (an out-of-memory kill, a full disk), not 300 tests; it is
  the run's `unknown` (§3.1) and the retry loop's to try again.

### 2.5 The states, and what moves each

| From | To | Moved by | Meaning |
|---|---|---|---|
| (arrival) | never-run | the first event naming it | a test the record knows of but no main run has run |
| never-run, passed, fixed, flaky | failed | a main run's case `failed`/`error` with no retries left (`retries-most: 0`) | broke on main |
| never-run, passed, fixed, flaky | retrying | a main run's case `failed`/`error` with retries left (`retry_pending`) | not yet believed |
| retrying | failed | the last retry's case failed again | believed: main is red |
| retrying | flaky | the retry passed on the same commit | a flip, counted |
| flaky | quarantined | the quarantine rule (`chronic`) | its flips are too many to keep blocking |
| failed, flaky | fixed | `fix_ready`: a commit touched it, then `fixed-after` (5) passes in a row | a fix, measured, never declared |
| quarantined | fixed | the release rule (`fix_ready`) | released from the quarantine |
| fixed | retrying | a later failure: judged afresh (its `last_failed_at` is now after the fix) | `fixed` reads as green until then |
| any | skipped | a case `skipped` | the runner skipped it |
| any | removed (final) | a full run without it | deleted or renamed |

### 2.6 Relations

| Relation | From → to | Made by | Used for |
|---|---|---|---|
| `run` | test → suite-run (N:1) | the main case's `run` | open the run (and its trace) that set the test's state |
| `covers` | test → source-file (N:M), inverse `covered_by` | coverage-map (§8) | test selection; the fix signal |
| (on suite-run) `commit` | suite-run → commit (N:1) | the run's `commit` | a commit's runs; a run's commit |
| (on commit) `selected_run` | commit → suite-run (N:1) | `select` | eligibility reads the run's state |
| (on commit) `stacked_on` | commit → commit, precedence, `starts_at: [merged]` (verified is finished, so never blocks) | the builder | stacks merge bottom-up |
| (on commit) `change` | commit → change (N:1) | the builder | the ask and change a commit serves (§15) |

A test's file is a field, not a relation: one test has one file, and the file need not be an item. `source-file`
items exist only once coverage is mapped (§8).

### 2.7 Stocks and flows of tests

```yaml
# today (SPEC §5, §6: materialization sensors, measure, from, entering, leaving; §7a)
stocks:
  tests-failing:     {unit: tests, sensor: {materialization: test, state: failed},      description: tests failing on main after their retries}
  tests-retrying:    {unit: tests, sensor: {materialization: test, state: retrying},    description: the retry backlog: failed once, retry queued}
  tests-flaky:       {unit: tests, sensor: {materialization: test, state: flaky}}
  tests-quarantined: {unit: tests, sensor: {materialization: test, state: quarantined}}
  quarantine-age:    {unit: hours, sensor: {materialization: test, state: quarantined, measure: oldest}}
  tests-never-run:   {unit: tests, sensor: {materialization: test, state: never-run}}

flows:
  tests-broke:       {to: tests-retrying,    sensor: {materialization: test, entering: retrying, over: 1d}}
  tests-believed:    {from: tests-retrying, to: tests-failing, sensor: {materialization: test, entering: failed, from: retrying, over: 1d}}
  tests-flaked:      {from: tests-retrying, to: tests-flaky,   sensor: {materialization: test, entering: flaky, from: retrying, over: 1d}}
  tests-quarantined-in: {from: tests-flaky, to: tests-quarantined, sensor: {materialization: test, entering: quarantined, over: 1d}}
  tests-fixed:       {from: tests-failing,  sensor: {materialization: test, entering: fixed, from: failed, over: 1d}}
  flakes-fixed:      {from: tests-flaky,    sensor: {materialization: test, entering: fixed, from: flaky, over: 1d}}
  tests-released:    {from: tests-quarantined, sensor: {materialization: test, entering: fixed, from: quarantined, over: 1d}}
```

That is a chain, material all the way (MODELLING-WELL, *Material links*): a test leaves `passed`, waits in
`retrying`, and goes on to `failed` or `flaky`; flakes go on to `quarantined`; all three drain to `fixed`. Every stock
counts many tests; `per: item` on `quarantine-age` holds each quarantined test by its own age (§4.4).

## 3. The suite run: a block whose result is a valve

### 3.1 The `suite-run` materialization

```yaml
# today (SPEC §5a, §9.5: a materialization taken by a block gains leased and dead)
materializations:
  suite-run:
    query: key.startswith('suite-run/')
    description: one run of a suite (or a subset of it) on one tree
    fields:
      state: {values: [queued, passed, failed, unknown]}
      kind:    {values: [selected, full, retry, probe], fold: first}   # what it was first queued as
      tree:    text          # main, or the commit's own tree (main + the commit)
      ids:     list          # the tests to run; empty: the whole suite
      mode:    {values: [retry, alone]}   # its last attempt: in the suite's own parallel mode, or each test alone
      attempt: integer
      passed:  integer
      failed:  integer
      errors:  integer
      skipped: integer
      minutes: number
      failed_ids: list
      flipped: integer       # cases that passed now after failing on this commit before
      junit:   text          # the file, kept with the run
      green:   boolean       # passed with nothing left failing after its retries: the batch-size loop reads it
      flaked:  {type: boolean, from: "flipped != None and flipped > 0"}   # flake-rate reads it (§4.3)
    relations:
      commit: {materialization: commit, cardinality: N:1}
    moves-from:
      retry: [failed, unknown]          # only a settled run is queued again
    events:
      queued:   {when: "type == 'suite-run.queued'", '...': data, state: set('queued'), attempt: set(0)}
      retry:    {when: "type == 'suite-run.retry'",  ids: data.ids, mode: data.mode, attempt: data.attempt, state: set('queued')}
      finished:
        when: "type == 'suite.finished'"
        '...': data
        state: "'unknown' if data.outcome == 'unknown' or data.failed > param['infra-failed-most'] else data.outcome"
        green: "data.outcome == 'passed'"
      other:    {when: true, '...': data}
```

### 3.2 The block, and the flow it is the valve of

```yaml
# today (SPEC §9.3 program; §9.5 takes, pool, faults; §12k runs-on)
blocks:
  run-tests:
    type: program
    agent: factory-programs
    takes: {materialization: suite-run, at: queued, to: [passed, failed, unknown]}
    pool: 1                                   # one suite at a time on this machine (CLAUDE.md)
    runs-on: suites                           # the compute pool: the container, under the watchdog
    timeout: 45m
    faults: {healthy: goal.machine-quiet}     # no attempt spent while the machine is busy or the container is down
    run: python3 dev/v2/valves/run_tests.py   # builds the command from the run item; pipes its JUnit through junit_ingest.py
    out: flow.tests-broke
    affects: [goal.tests-green, goal.retries-settle, goal.flakes-few]
```

`run_tests.py` (about 45 lines) reads its run item (`$ERGOSTAT_READ item $ERGOSTAT_ITEM --json`), makes the tree (main,
or the commit's branch in a workspace; a probe's tree is `ci_tree.py`'s, §6), and runs exactly one command: `uv run
python scripts/suite_watch.py -- uv run python -m pytest -q -n 8 --dist worksteal --junitxml=$OUT [IDS]` (or `-p
no:xdist` and one id at a time for `mode: alone`), deselecting the quarantined ids it reads from the record (`--deselect`,
as `tests/quarantine.txt` does today). Then it runs `junit_ingest.py` on the file. It chooses nothing: the ids, the
mode, the tree and the deselection are all read.

**One run, many tests moved.** On the Dynamics view, `run-tests` is the valve on the flow out of `passed` (`tests-broke`)
and, by `affects:`, the actuator of the goals the other test flows serve. At most one block may output to a flow (SPEC
§9.4), so the run's other effects are declared with `affects:` rather than drawn as more `out:`s: honest, since the
run's single act (running the suite) is what moves every one of them.

```
                         ┌──────────────── run-tests · program ───────────────┐
 suite-run queued ─────► │ tree ▸ pytest --junitxml ▸ junit_ingest            │ ─────► suite.finished (run: passed | failed | unknown)
                         └───────────────────────────────┬────────────────────┘
                                                         │ suite.cases × ⌈cases / 500⌉, each folded by each(data.ids)
                                                         ▼
       never-run ─┐      passed ══════ tests-broke ═════► retrying ══ tests-believed ══► failed
                  └────► passed          ▲ (valve: run-tests)     ╚══ tests-flaked ════► flaky
```

### 3.3 A run's trace

Every run is an `ergostat.run` item with SPEC §9.1's five parts, read from the records it already writes. A retry run,
as its page would say it:

| Part | What it holds for `run-tests`, run of `suite-run/418` (attempt 1) |
|---|---|
| **woke** | the item it took: `suite-run/418`, queued by `suite-run.retry` (caused by `retry`'s run, caused by `suite.finished` of attempt 0, 30 s earlier) |
| **saw** | the item's fields: `kind: full`, `tree: main`, `commit: 9c1e…`, `ids: [3 tests]`, `mode: retry`, `attempt: 1`; the goals it serves: `tests-green` (3, missed), `retries-settle` (3) |
| **did** | its output's head and tail: `3 passed in 4.1s`; the command it ran |
| **produced** | `suite.cases` × 1 (naming 3 tests), `suite.finished` (passed); the flow `tests-flaked` moved by 3 |
| **effect** | `tests-green`: 3 → 0 before the next reading, met; `retries-settle`: 3 → 0 |

The test's page then answers *why is it flaky?* by its lineage (SPEC §9.1: per field, `set in`, the run whose event
last set it): `last_flip_at` set in `run-tests` run R, which opens this trace.

## 4. The retry loop, and the flake and quarantine loops on top of it

### 4.1 The loop, drawn

```
                    setpoint: 0 tests failing on main
                          │
                          ▼  e
   ┌──────────────► ( Σ ) ──────► retry · emit · rule ──► run-tests · program ──► [ test items ] ──┐
   │                  ▲ −         after 30 s × 2ⁿ, n ≤ 2      just the failed ids       fold: flaky │ or failed
   │                  │                                                                              │
   │                  └────────────── tests-failing + tests-retrying (counted from the items) ◄──────┘
   │
   │   outer, slower:  tests-flaky ──► flakes-few (drift) ──► quarantine · emit · rule ──► quarantined (deselected)
   │                   tests-quarantined, quarantine-age ──► ask-fix · emit · rule ──► fixer (builder · AI) ──► fix commit
   └─────────────────  test fixed (fix_ready: a touching commit, then 5 passes) ◄─────────────────────────────────┘
```

The inner loop is fast (seconds to minutes) and cheap (a few tests); the outer one is slow (days) and costly (a
builder's run). Each inner loop is several times faster than the one around it (CONTROL-PATTERNS, *Cascade loops*).

### 4.2 The retry rule

```yaml
# today (SPEC §9.3: type: emit, on: an event with where:, after:, backoff:; emit's when:, item:, data:)
parameters:
  retries-most:      {value: 2,  description: the most retries of a run's failed tests before they are believed}
  infra-failed-most: {value: 50, description: more failures than this in one run is the machine, not the tests}
  fixed-after:       {value: 5,  description: passes in a row after a touching commit that make a test fixed (flakes.py's flake_fixed_after)}
  chronic-flips:     {value: 3,  description: flips since its last fix attempt that quarantine a flaky test}

blocks:
  retry:
    type: emit
    agent: factory-rules
    on:
      event: suite.finished
      where: {outcome: failed, kind: [full, selected]}   # never a probe: bisect: repeats its own
      after: 30s                    # dead time before the retry: let a load spike pass
      backoff: {factor: 2, cap: 10m}   # keyed by the run item: 30 s, then 60 s for the same run
    emit:
      event: suite-run.retry
      item: key                     # the same run item, queued again
      when: "data.attempt < param['retries-most'] and data.failed <= param['infra-failed-most']"
      data:
        ids: data.failed_ids
        tree: data.tree
        attempt: data.attempt + 1
        mode: "'alone' if data.attempt + 1 == param['retries-most'] else 'retry'"
    affects: goal.retries-settle    # its effect reaches the tests through run-tests' events

  retry-unknown:                    # a run that could not tell (timeout, crash, no JUnit): run it again whole, once
    type: emit
    agent: factory-rules
    on: {event: suite.finished, where: {outcome: unknown, kind: [full, selected]}, after: 2m, backoff: {factor: 2, cap: 30m}}
    emit:
      event: suite-run.retry
      item: key
      when: "data.attempt < 1"
      data: {ids: data.ids, tree: data.tree, attempt: data.attempt + 1, mode: "'retry'"}
```

**No gap between failing and retrying.** The main case itself sets `retry_pending` when the run has retries left, so a
test goes from `passed` straight to `retrying`, never through `failed` while the 30 s wait runs. That matters: a test
in `failed` misses `tests-green`, which starts a bisection (§6). Both the fold and the rule read the one parameter
`retries-most`. If the rule cannot run (its breaker tripped, the engine stopped), the tests stay `retrying` and
`retries-settle` says so past its on-delay: a stuck loop is shown, never a silent red.

- **Just the failed ones, from the JUnit list.** `failed_ids` is what the ingest read from the XML (the first 50; a run
  with more is the infrastructure guard's).
- **Backoff and a cap.** The trigger's `backoff:` multiplies the wait for each event of the same item again (SPEC §9.3,
  *Put off*): the run item is reused, so the second retry of `suite-run/418` waits 60 s. The cap is `when:`. A restart
  resumes what was put off, nothing twice (`trigger.delayed` carries the attempt).
- **First in the suite's own mode, then alone.** Attempt 1 runs the failed ids under `-n 8` beside nothing else; the
  last attempt runs each alone. A pass at attempt 1 is a flake (`flake_kind: retry`); a pass only alone is an
  isolation fault, a test that fails beside others (`flake_kind: alone`): that was the old queue's "passes alone twice"
  rule, and the record that it needed (dev/records/flake-run-past-its-timeout.md: a test that "failed in 5 of the last 30
  merge runs and passes alone" was inspecting other tests' processes). The two kinds are fixed differently, so they are
  kept apart.
- **Unknown is never a pass.** A run that timed out or crashed is `unknown`; it moves no test (the main-case `when:`
  reads only runs that wrote cases), and is run again whole, once.
- **Bounded twice.** The cap, and the trigger budget: each retry's run is caused by the event before it, so a line of
  causes runs at most 8 triggered runs (SPEC §9.3, *A budget carried on the record*); a retry chain is at most 6 deep.
  The breaker (`most:`, 60 a minute) bounds a storm.

**A second rule settles a selected run for its commit** (the same event, the other branch):

```yaml
  settle:
    type: emit
    agent: factory-rules
    on: {event: suite.finished, where: {kind: selected}}
    emit:
      event: commit.tested
      item: "'commit/' + data.commit"
      when: "data.outcome == 'passed' or data.attempt >= param['retries-most']"   # passed, or out of retries
      data: {sha: data.commit, run: key, outcome: data.outcome, failed: data.failed, failed_ids: data.failed_ids, flipped: data.flipped}
```

### 4.3 The flake goals

```yaml
# today (SPEC §8: stock goals, share with over, drift, on-delay, per)
goals:
  retries-settle:
    stock: tests-retrying
    hold: "<= 0"
    on-delay: 15m                  # a retry backlog older than this: the suite machine is stuck
  flakes-few:
    stock: tests-flaky
    hold: "<= 5"
    drift: {threshold: 6, least: 3}   # reopened on a sustained rise, never on one bad day
  flake-rate:
    share: suite-run.flaked        # runs in which a retry flipped (a computed boolean: flipped > 0)
    over: {last: 50}
    hold: "<= 0.05"
    exogenous: true                # flakiness is a disturbance (invariant 7): measured, not driven by a part
    drift: {threshold: 0.1, least: 3, each: suite.finished}
```

`flake-rate` reads `suite-run`'s computed `flaked` (§3.1). It is a disturbance's measure, so the goal is `exogenous:
true`: no valve lowers flakiness directly; the fixer loop does, slowly. While it is missed, the fixers' pool is what
acts (§4.4).

### 4.4 Quarantine and the fix

```yaml
# today (SPEC §9.5 takes with where on a computed field; §9.3 emit)
blocks:
  quarantine:
    type: emit
    agent: factory-rules
    takes: {materialization: test, at: flaky, to: [quarantined], where: {chronic: true}}
    emit: {event: test.quarantined, data: {test: key, signature: data.signature, why: "'flipped ' + str(data.flips_since_fix) + ' times since its last fix attempt'"}}
    out: flow.tests-quarantined-in
  release:
    type: emit
    agent: factory-rules
    takes: {materialization: test, at: quarantined, to: [fixed], where: {fix_ready: true}}
    emit: {event: test.released, data: {test: key, fix: data.fix_commit}}
    out: flow.tests-released
  ask-fix:                         # revision 1's named exception: a fix change made from a test, never an ask
    type: emit
    agent: factory-rules
    on: {event: test.quarantined}
    emit:
      event: change.planned
      item: "'change/fix-' + data.test"
      data: {kind: "'fix'", test: data.test, signature: data.signature, why: data.why}

goals:
  quarantine-small:
    stock: tests-quarantined
    hold: "<= 8"                   # the count on main on 2026-11-23 (guarantees-quarantine.yaml), lowered by the owner
    stall: {by: 1, within: 3d}     # a quarantine that does not drain while fixers act reads stuck, and says where
  quarantine-young:
    stock: quarantine-age
    hold: "<= 336"                 # 14 days a test; the owner's open question in regression-quarantine-goals.md
    per: item                      # each quarantined test by its own age; off names the oldest
    on-delay: 1d
```

- **The list the owner sees** is the item list of `test` in `quarantined` (§11), each with its flips, its signature,
  its last message, when it went in and why (the `quarantine` run's `produced`, through lineage). `tests/quarantine.txt`
  becomes a copy the valve writes for runs outside ergostat, if any remain, never the truth.
- **Quarantined tests still run** after the suite, not blocking, as `fac.beside()` does today: `run_tests.py`
  deselects them from the main command and runs them alone after it, as cases with `tree: main`. So `passes_in_row`
  keeps counting while a test is quarantined, and `release` can see a fix.
- **The fixer** is a builder (§10.1) taking `change` items of `kind: fix`, with the test's history in its brief. Its
  pool is set by `flake-rate`: while that goal is missed the pool is 2, otherwise 1 (`pool: {now: block.fixers, most:
  2}`, from an `expr` on the goal's `.off`: today).
- **A fix is measured, never declared.** `fixed` comes from the fold: a commit touched the test (or, with coverage, what
  it covers), then five passes in a row. A builder that says "fixed" makes a claim (SPEC §12g) the record checks.

### 4.5 Later: the retry count as a setting

How many retries are worth their cost depends on how flaky the suite is now. An `adapt:` on `flake-rate` could step
`retries-most` (more retries while flakes are many, fewer when rare), as the CI/CD proposal does for probe repeats.
**Proposed:** an emit rule's `when:` reads `param.*` (compiled) but not a setting's live value; reading `${retries-most}`
there is the CI/CD proposal's G6 (S). Until then it is a parameter the owner or the Supervisor changes.

## 5. Commits as items, and merge eligibility in the model

### 5.1 The `commit` materialization

A commit is the unit that lands. The CI/CD proposal's `change` (one first-parent commit on main) is this materialization
from the moment it merges; before that it is a builder's commit on its branch. Revision 1's `change` (§15) is the
work a builder was given, built as one or more commits.

```yaml
# today, except where marked (SPEC §5a: key, computed fields reading relations, every(), relations with starts_at,
# emit:, final; messages: done:)
materializations:
  commit:
    query: type in ['commit.pushed', 'commit.built', 'commit.build-failed', 'commit.selected', 'commit.tested', 'commit.mergeable', 'commit.conflicted', 'commit.merged', 'commit.landed', 'suite.finished', 'bisect.blamed', 'commit.reverted', 'commit.sent-back', 'commit.expectations']
    key: sha
    name: title
    fields:
      sha:      text
      change_id: text                      # the `Change:` trailer the builder writes: identity across a rebase (§13, L5)
      title:    text
      branch:   text
      agent:    text                       # the builder run that made it
      files:    list
      lines:    integer
      seq:      integer                    # its first-parent position, once merged
      build_ok: boolean
      conflict: text                       # what the merge valve's dry merge conflicted with
      expectations_open: integer           # test expectations it changes that are not yet agreed (§15.4)
      caught:   boolean                    # true when verified; false when blamed: did its selected run catch it?
      base_reverted: boolean               # a commit it is stacked on was reverted
      state:
        values: [pushed, built, testing, tested, mergeable, merged, verified, sent-back, culprit, reverted]
      blocker:                             # why a tested commit may not merge: read through its relations, never folded
        values: [none, tests, conflict, expectation, stack, unknown]
        from: |
          'unknown'     if selected_run == None or selected_run.state in ['queued', 'leased'] else
          'tests'       if selected_run.state in ['failed', 'unknown'] else
          'conflict'    if conflict != None and conflict != '' else
          'expectation' if expectations_open != None and expectations_open > 0 else
          'stack'       if stacked_on != None and stacked_on.state not in ['merged', 'verified'] else
          'none'
      why_not:
        type: text
        from: |
          None if blocker == 'none' else
          str(selected_run.failed) + ' tests failed in ' + selected_run.key + ' (first: ' + str(selected_run.failed_ids) + ')' if blocker == 'tests' else
          'conflicts with ' + conflict if blocker == 'conflict' else
          str(expectations_open) + ' test expectations changed and not agreed' if blocker == 'expectation' else
          'stacked on ' + stacked_on.key + ', which is ' + stacked_on.state if blocker == 'stack' else
          'its selected run has not finished'
    relations:
      change:       {materialization: change, cardinality: N:1}
      stacked_on:   {materialization: commit, cardinality: N:1, precedence: true, starts_at: [merged], inverse: stacked_under}
      selected_run: {materialization: suite-run, cardinality: N:1}
    final: [reverted]
    emit:
      judged: caught != None                # publishes commit.judged once: the selection loop steps on it (§8)
      state: transitions                    # publishes commit.state-changed {from, to}: the test-gap rule reads it (§8)
    events:
      pushed:    {when: "type == 'commit.pushed'",  sha: data.sha, '...': data, state: set('pushed')}
      built:     {when: "type == 'commit.built'",   sha: data.sha, build_ok: true, state: set('built')}
      build-failed: {when: "type == 'commit.build-failed'", sha: data.sha, build_ok: false}
      selected:  {when: "type == 'commit.selected'", sha: data.sha, selected_run: data.run, state: set('testing')}
      tested:    {when: "type == 'commit.tested'",  sha: data.sha, state: set('tested')}
      mergeable: {when: "type == 'commit.mergeable'", sha: data.sha, state: set('mergeable')}
      conflicted: {when: "type == 'commit.conflicted'", sha: data.sha, conflict: data.with, state: set('tested')}
      merged:    {when: "type in ['commit.merged', 'commit.landed']", sha: data.sha, seq: data.seq, files: data.files, lines: data.lines, state: set('merged')}
      verified:                            # one full run on main passed: every merged commit up to its tip (today's broadcast)
        when: "type == 'suite.finished' and data.kind == 'full' and data.tree == 'main' and data.outcome == 'passed'"
        sha: "every('merged')"
        state: "'verified' if item.seq != None and item.seq <= data.tip_seq else item.state"
        caught: "True if item.seq != None and item.seq <= data.tip_seq else current"
      blamed:    {when: "type == 'bisect.blamed'", sha: data.sha, caught: false, state: set('culprit')}   # proposed event type (CI/CD §2.3)
      reverted:  {when: "type == 'commit.reverted'", sha: data.sha, state: set('reverted')}
      base-reverted:                       # a revert reaches the commits stacked on it, at any depth, one level a revert
        when: "type == 'commit.reverted'"
        sha: "every('merged', 'mergeable', 'tested', 'testing', 'built', 'pushed')"
        base_reverted: "True if item.stacked_on == data.sha else current"
      sent-back: {when: "type == 'commit.sent-back'", sha: data.sha, '...': data, state: set('sent-back')}
      expectations: {when: "type == 'commit.expectations'", sha: data.sha, expectations_open: data.open}
messages:
  done: {commit: [verified, reverted, sent-back]}
```

What this shows, and what to check:

- **Eligibility is a computed field that reads other items** (SPEC §5a, F4, 2026-12-02): `selected_run.state` and
  `stacked_on.state` through the relations. Such a field is never folded; it is worked out at each read, and "the
  dispatcher works it out again at each look, so a block's `takes: where:` on it follows the item it reads". That is
  exactly what the merge rule needs: the moment the selected run passes, or the base merges, the next look sees it. A
  sensor cannot count it (sensors read stored fields), so the counted state is moved by a rule (§5.2), and the
  blocker itself is shown on the item, not counted.
- **The verified broadcast is today's `every()`**, which CI/CD's G4 asked for as "one event about many items": one
  `suite.finished` moves every merged commit up to the run's tip to `verified`, each by its own `item.seq`. It costs a
  fold per merged commit (tens), once per verification.
- **The revert closure is today's broadcast, iterated**: a revert says `base_reverted` on each commit whose
  `stacked_on` is the reverted sha; the revert valve takes those (§6.3), reverts them, and their own `commit.reverted`
  reaches the next level. A stack of depth d takes d rounds, each a second or two. CI/CD's G4 ("a relation's closure")
  is therefore not needed for reverts; it stays wanted for a page that draws a whole stack.
- **To check:** `str()` of a list (`failed_ids`) is text JSON, fine for `why_not`; `stacked_on.key` (a related item's
  key is readable: "`item('ID')` is the item ID's fields (with its `key` and `state`)").

### 5.2 The eligibility loop

```yaml
# today (SPEC §9.3 emit with takes; §9.5 takes where on a computed field, unblocked, pool; §12k actions, fenced)
blocks:
  mergeable:
    type: emit
    agent: factory-rules
    takes: {materialization: commit, at: tested, to: [mergeable], where: {blocker: none}}
    emit: {event: commit.mergeable, data: {sha: key}}
    out: flow.commits-mergeable
  send-back:
    type: emit
    agent: factory-rules
    takes: {materialization: commit, at: tested, to: [sent-back], where: {blocker: [tests, conflict]}}
    emit:
      event: commit.sent-back
      data: {sha: key, why: data.why_not, change: data.change, run: data.selected_run}
    out: flow.commits-sent-back
  merge:
    type: program
    agent: factory-programs
    takes: {materialization: commit, at: mergeable, to: [merged, tested], unblocked: true, order: seq}
    pool: 1                                       # one writer of main at a time (with revert: §13, L8)
    goal: {name: tests-green, when: met}          # merges only while main is green after retries (the old main_red())
    actions: [push-main]
    run: python3 dev/v2/valves/merge.py           # dry merge; fast-forward main; ask push-main; or say commit.conflicted
    out: flow.commits-merged

actions:
  push-main:
    run: git push github {sha}:refs/heads/main    # fast-forward only: the remote refuses anything else
    gate: auto
    fenced: false                                 # safe whenever it runs: one exact commit, fast-forward or refused
    class: push
    args: {sha: the commit to publish as main}

stocks:
  commits-waiting:   {unit: commits, sensor: {materialization: commit, state: [tested, mergeable]}}
  commit-wait-hours: {unit: hours, sensor: {materialization: commit, state: [tested, mergeable], measure: oldest}}
  commits-unverified: {unit: commits, sensor: {materialization: commit, state: merged}}
  unverified-hours:  {unit: hours, sensor: {materialization: commit, state: merged, measure: oldest}}
  culprits-open:     {unit: commits, sensor: {materialization: commit, state: culprit}}

flows:
  commits-mergeable: {from: commits-waiting, sensor: {materialization: commit, entering: mergeable, over: 1d}}
  commits-sent-back: {from: commits-waiting, sensor: {materialization: commit, entering: sent-back, from: tested, over: 1d}}
  commits-merged:    {to: commits-unverified, sensor: {materialization: commit, entering: merged, over: 1d}}
  commits-verified:  {from: commits-unverified, sensor: {materialization: commit, entering: verified, over: 1d}}

goals:
  merges-flow:
    stock: commit-wait-hours
    hold: "<= 1"
    per: item                                     # each waiting commit by its own wait; off names the oldest, with its why_not
    stall: {by: 0.25, within: 2h}
```

The loop: a commit's selected run settles (§4.2's `settle` says `commit.tested`) → `blocker` is worked out from the
run, the stack, the conflicts and the agreements → `mergeable` (a rule) or `send-back` (a rule) moves it → `merge` (a
program) acts. The goal `merges-flow` holds each waiting commit's wait; while it is off it names the oldest commits,
and each one's `why_not` says where it waits ("stacked on 3f2a…, which is testing"; "2 test expectations changed and
not agreed"), which is the *where it stops* line the owner reads (SPEC §8).

**Who decides what.** Every condition is in the model: the blocker's expression, the rules' `where:`, the precedence of
stacks (`unblocked: true` with `starts_at: [merged]`, so a stack merges bottom-up and a stacked commit may merge once
its base has), the interlock (`goal: {name: tests-green, when: met}`), one writer of main (`pool: 1`). The valve does a
dry merge (`git merge-tree`), a fast-forward, and asks the push action; a conflict it reports as a fact
(`commit.conflicted`), and the rule `send-back` decides what follows.

**The change goes back with its commit.** The `change` materialization (revision 1, §15) folds `commit.sent-back` by its
`data.change` into `change.sent-back`: the change returns to `building` with the commit's `why_not` as its reason, and
the builder that takes it next sees the failed tests' messages in its brief (§10.1). One event, two materializations, no
program between them.

**Why a gate, not the `freeze` operating state.** A declared operating state caps the pool of every block that takes
items (SPEC §9.5, *Operating states*), which would stop the probes and reverts that repair main. The merge block's
own goal gate stops merging alone. `freeze` stays the owner's typed act ("hold everything"), and a deploy's.

**Flakes and eligibility.** A selected run that failed and then passed on retry is `passed`; its flips are recorded on
the tests (§2.4, `branch-flip`) and on the run (`flipped`), and do not block the commit. A test already `flaky` or
`quarantined` that fails in a selected run is retried like any other; a quarantined one is not run in the main command
at all. So "is this red real?" is answered once, by the retry loop, and eligibility reads the answer.

### 5.3 What the "control loop that modifies projections" is

The owner asked for "a control loop that modifies projections to determine which commits can be merged". In these
terms it is two things, both in the model:

1. **The inner loop writes the materialization**: the rules move commit items between `tested`, `mergeable` and `sent-back`
   from what their relations say, at each look, and the merge valve moves them to `merged`. Nothing outside the model
   holds a commit's eligibility.
2. **The outer loops change what the materialization's rule requires**: how wide the selected run is (§8, `selection-breadth`,
   stepped by `adapt:`), how big a verification batch is (§7), whether merging is allowed at all (the gate on
   `tests-green`). Changing the blocker's own expression is a model change: the Supervisor's, on the change path (§10.3).

## 6. A red mainline: bisect, revert with dependents, verify again

### 6.1 The goal and its `bisect:` section, wired to this model

```yaml
# proposed: the bisect section (cicd-control-model.md §2, its G7); every other key today
goals:
  tests-green:
    stock: tests-failing                 # tests failing on main after their retries (§2.7)
    hold: "<= 0"
    on-delay: 30m                        # past it, goal.delayed: an alarm the owner sees
    stall: {by: 1, within: 2h}           # a red that bisection and reverts are not shrinking reads stuck
    bisect:                              # proposed
      suspects:
        materialization: commit
        state: [merged]                  # merged and not verified
        order: seq
        good: verified                   # the newest verified commit is the good end
      exclude: {state: [reverted, culprit]}
      probe: probe                       # the block below
      check: {from: failing}             # the ids of the tests in `failed`: the goal's own failing items
      width: 4                           # four prefixes a round (halves.py's parallel rounds)
      keep-whole: stacked_on             # a stack is never split (queue.stack())
      check-good: true                   # first probe the good end: red there is main's own (bisect-tests-main-itself)
      confirm: alone                     # the culprit tried alone on the good end; said on it
      repeat: {times: 2, quorum: 2}      # a probe believed when both agree, else probe.flaky (folded into the tests' flips)
      continue: true                     # then again without it, until the window is green
      budget: {probes: 24, rounds: 6, time: 2h}
      culprit: {to: culprit}
```

What it adds (CI/CD §2.3): the materializations `tests-green-bisection` (one item a search: `lo`, `hi`, the suspects, the
rounds, the culprits, the why; states open, probing, found, base-red, undecided, cleared, abandoned) and
`tests-green-probe` (one item a probe: its tree's upto, its check ids, its result), the stocks of suspects and probes
queued, and the built-in `bisect` block (a rule). It is drawn as CI/CD §2.5 says: a supervisory search beside the loop,
the probe valve its test bench, the revert valve its actuator on the plant.

**Why it never bisects noise.** The goal's stock counts tests in `failed`, which a test reaches only after its retries
(§4). A run that went red on a flake makes its tests `retrying`, then `flaky`; `tests-failing` never moves, the goal
stays met, and no probe is spent. This is the ordering the old queue reached by incident (excused flakes, then the
bisect); here it is the shape of the chain.

### 6.2 The probe valve

```yaml
# today, except the materialization it takes (made by the proposed bisect section)
blocks:
  probe:
    type: program
    agent: factory-programs
    takes: {materialization: tests-green-probe, at: queued, to: [passed, failed, unknown]}
    pool: 2                              # two probes at once, under the suites pool's own limit
    runs-on: suites
    faults: {healthy: goal.machine-quiet}
    timeout: 20m
    run: python3 dev/v2/valves/run_tests.py --probe   # tree from ci_tree.py (base + suspects up to i, less excluded); runs the check ids
```

A probe's JUnit is ingested with `kind: probe` and `tree: <the probe's tree>`, so it moves no test's state (§1: test
states describe main); its disagreement between repeats is said as `probe.flaky`, which the `test` materialization folds as
a flip.

### 6.3 Revert, with dependents, and verify again

```yaml
# today (SPEC §9.5 takes; §12k actions; §9.3 on: with after:)
blocks:
  revert:
    type: program
    agent: factory-programs
    takes: {materialization: commit, at: culprit, to: [reverted]}
    pool: 1
    actions: [push-main]
    run: python3 dev/v2/valves/revert.py          # git revert with a Reverted-by: bisection trailer; ask push-main
    out: flow.commits-reverted
  revert-stacked:                                 # the commits stacked on a reverted one, one level a pass
    type: program
    agent: factory-programs
    takes: {materialization: commit, at: [merged, mergeable, tested, testing, built, pushed], to: [reverted, sent-back], where: {base_reverted: true}}
    pool: 1
    actions: [push-main]
    run: python3 dev/v2/valves/revert.py --stacked   # merged ones reverted on main; unmerged ones only sent back
  reverify:                                       # queue a full run on main; run-tests runs it
    type: emit
    agent: factory-rules
    on: {event: commit.reverted, after: 2m}
    emit: {event: suite-run.queued, item: "'suite-run/full-' + str(int(time))", data: {kind: "'full'", tree: "'main'", ids: "[]"}}
  culprit-back:                                   # the culprit's change goes back to a builder with the evidence
    type: emit
    agent: factory-rules
    on: {event: bisect.blamed}
    emit:
      event: change.sent-back
      item: data.change
      data: {why: "'culprit of ' + data.search + ': ' + str(data.failing)", evidence: data.search, commit: data.sha}

flows:
  commits-reverted: {from: commits-unverified, sensor: {materialization: commit, entering: reverted, over: 1d}}
auxiliaries:
  escapes-14d:
    unit: commits
    description: verified commits later reverted (a break the full suite did not catch), over 14 days
    exogenous: true
    sensor: {materialization: commit, entering: reverted, from: verified, over: 14d}
```

- `revert` and `revert-stacked` both write main; `pool: 1` is per block, so a lock shared with `merge` is the CI/CD
  proposal's G5 (§13, L8). Until then the valves take git's own ref lock (`git push` of a fast-forward is refused when
  main moved) and a refused push is a nack, retried.
- **Re-verification is a trigger, not a promise**: `on: {event: commit.reverted, after: 2m}`. Two reverts within two
  minutes still start two runs, one at a time; the second finds little to do (a known cost, said).
- **Interactions** (`confirmed: false`), an **undecided** search and **base-red** go to the integrator (§10.2), as
  CI/CD §5 lists.
- **Escapes past verification** (a verified commit reverted later, by the owner's correction or a later find) are the
  measure the full suite is judged by. No setting fixes a test that does not exist, so its loop is not an `adapt:`: a
  rule opens a `change` of kind `test-gap` per escape (revision 1's named exceptions, §15.2), and the goal
  `escapes-few` (`escapes-14d <= 2`, `stall: {by: 1, within: 7d}`) reads stuck when they recur and the test-gap changes
  are not landing.

## 7. Merge first, verify after; batch size as a loop

The rule (dev/records/merge-first-verify-after.md): verify when the commits merged since the verified point pass a
threshold, or the oldest is too old; always after a revert. The verified point is a state (§5.1, `verified`); the
verified ref `refs/heads/verified` is written by a five-line valve as a copy, for tools outside ergostat (CI/CD §3.2).

```yaml
# today, except lines-unverified (CI/CD G3: measure: sum)
stocks:
  lines-unverified: {unit: lines, sensor: {materialization: commit, state: merged, measure: sum, field: lines}}   # proposed (G3)

materializations:
  verify-run:                           # a second materialization over the same events: only the full runs on main
    query: "type == 'suite.finished' and data.kind == 'full' and data.tree == 'main'"
    fields:
      outcome: {values: [passed, failed, unknown]}
      green:   {type: boolean, from: "outcome == 'passed'"}
    events:
      finished: {when: true, outcome: data.outcome, '...': data}

goals:
  main-covered:
    stock: commits-unverified           # the batch: lines-unverified once G3 exists (verify.py's 1,500 lines)
    hold: "<= 10"                       # moved by verify-runs-green below
  main-fresh:
    stock: unverified-hours
    hold: "<= 2"                        # verify.py's 2 hours
  verify-runs-green:
    share: verify-run.green
    over: {last: 20}
    hold: ">= 0.8"
    tolerance: 0.05
    driven-by: [-stock.commits-unverified]
    adapt:
      sets: goal.main-covered           # a cascade: the outer loop moves the inner one's setpoint
      start: 10
      gain: -40                         # 0.1 under 0.8: 4 commits fewer a batch; 0.15 over: 6 more
      limits: [2, 40]
      resolution: 1
      each: suite.finished

blocks:
  verify-covered:                       # the batch is full: queue a full run on main (run-tests runs it, §3.2)
    type: emit
    agent: factory-rules
    on: {missed: main-covered}
    emit: {event: suite-run.queued, item: "'suite-run/full-' + str(int(time))", data: {kind: "'full'", tree: "'main'", ids: "[]"}}
    affects: [goal.main-covered, goal.tests-green]
  verify-fresh:                         # the oldest unverified commit is two hours old: the same
    type: emit
    agent: factory-rules
    on: {missed: main-fresh}
    emit: {event: suite-run.queued, item: "'suite-run/full-' + str(int(time))", data: {kind: "'full'", tree: "'main'", ids: "[]"}}
    affects: goal.main-fresh
  verified-ref:                         # the copy for tools outside ergostat: compare-and-swap, five lines
    type: program
    agent: factory-programs
    on: {event: suite.finished, where: {kind: full, tree: main, outcome: passed}, emits: []}
    run: python3 dev/v2/valves/move_ref.py refs/heads/verified   # reads the event's tip from its input; git update-ref NEW OLD
```

**The batch-size loop, in control terms.** The inner loop is send-on-delta: verify once the batch reaches the
setpoint, or the oldest reaches two hours (a heartbeat, so a trickle is never starved). The outer loop holds the
share of verify runs that come back green: a red verify run costs a bisection (log₅ of the batch, rounds of four
probes), so when reds become common the batch shrinks and each bisection is cheaper; when nearly every run is green
the batch grows and buys suite time. It is the old `run/pools.json` `batch` rule ("halved after a run that settled
nothing") said as a goal, with its gain and limits written where the owner can read them. Inner (per merge, minutes)
and outer (per verify run, hours) are well apart (CONTROL-PATTERNS, *Cascade loops*).

**A level trigger would be shorter and cannot be moved.** `on: {stock: commits-unverified, rises-by: 10, at-most: 2h}`
says the inner loop in one line (today, SPEC §9.3, *Started by a level*), but its 10 is a literal, so the batch-size
loop could not move it. CI/CD's G6 (a trigger reading a setting) would give both; until then the goals are the form.

**Why started by the miss, not gated by it.** `on: {missed: GOAL}` (an emit block's, SPEC §9.3) queues one full run at
each crossing. A gated program (`goal: {any: [main-covered, main-fresh]}`) would run again on every fresh reading while
the goal stays missed, and a red tip keeps it missed until bisection and a revert have done their work: full runs of
a tip already known red, competing with the probes for the one suite slot. With the crossing, a red verification
queues nothing more; the revert's `reverify` queues the next. Both rules may cross within a minute of each other and
queue two runs; the second finds the tip verified already and costs one suite run (said, not fixed: rare).

## 8. Test selection: the affected tests first, the breadth a cascade

### 8.1 What a commit runs

`select` takes each built commit, writes one `suite-run` item (`kind: selected`, `tree: <its branch>`) naming the tests
to run, and moves the commit to `testing`. The tests, by `selection-breadth` (a setting, 0 to 3):

| Breadth | Runs | The old factory's nearest rule |
|---|---|---|
| 0 | tests in the files the commit touched; tests that `covers` a touched source file (§8.2); the browser suite only when it touches a browser path | `queue.browser_wanted()`'s path globs |
| 1 | + every test in the same test modules as those | the implementor's fast suite |
| 2 | + every test that failed, flaked or was fixed on main in the last week (the risky ones, read from the `test` items) | none: new |
| 3 | the full suite | the old queue's every batch |

The full suite still runs on every verification (§7). Selection decides only what runs before merging.

```yaml
# today (SPEC §9.3, §9.5; a setting read as ${NAME}: §8 Goal types, adapt)
blocks:
  select:
    type: program
    agent: factory-programs
    takes: {materialization: commit, at: built, to: [testing]}
    run: python3 dev/v2/valves/select_tests.py --breadth ${selection-breadth}
    out: flow.commits-selected
  test-gap:                                       # an escape past verification asks for the missing test (§6.3)
    type: emit
    agent: factory-rules
    on: {event: commit.state-changed, where: {from: verified, to: reverted}}
    emit: {event: change.planned, item: "'change/test-gap-' + data.id", data: {kind: "'test-gap'", commit: data.id}}

goals:
  selection-catches:
    share: commit.caught                 # verified: its selected run was enough; blamed: it was not (or a flake was)
    over: {last: 50}
    hold: ">= 0.95"
    tolerance: 0.02
    driven-by: [+stock.selection-breadth]
    adapt:
      setting: selection-breadth
      unit: level
      start: 1
      gain: 20                           # 0.05 under 0.95: one level wider; a clean run of 50: one narrower
      limits: [0, 3]
      resolution: 1
      each: commit.judged                # published by the commit materialization's emit: once per commit verified or blamed
```

`select_tests.py` (about 45 lines) reads the commit's files and the breadth, reads the tests through `covered_by` and
the test items' states (`$ERGOSTAT_READ`), and prints `suite-run.queued` with the ids and `commit.selected`. Of the
programs here it comes closest to deciding: the **policy** (which breadths exist, what each adds, the current breadth)
is in the model and in the table above; the program computes the set the policy names, the way a sensor computes a
count. Moving the breadth table itself into the model would need set queries in emit rules, which ergostat does not
have and this does not justify.

**Why not cascade escapes into selection.** Every culprit here merged with its selected run green, so `caught: false`
already measures the selection's misses, directly and per commit. Escapes past the full suite (§6.3) measure test
coverage, which no breadth fixes. Two measures, two loops, no outer loop pretending to tune what it cannot reach.

### 8.2 The test→file relation

`covers` is made by `coverage_map.py` (about 60 lines): once a day, on main, the unit suite runs under `coverage run
--context=test` (an optional dev extra, never a runtime install), and the program says, per test, the repository files
it executed, as `test.covers` events folded into the relation. Until it exists, breadth 0 is the test files touched
plus a naming rule (`ergostat/x/y.py` → `tests/test_y*.py`), honest about what it misses; `selection-catches` measures
how much.

**The cost to measure** (§13, L9): 6,300 tests each covering tens of files is a few hundred thousand links in the item
index. The relation may be better kept per test module than per test (a few hundred modules), at the price of breadth 0
being a module wide. Stage 6 measures it before choosing.

## 9. Builds and artifacts

For this repository a build is small: `uv sync --frozen`; and, when the commit touches `ergostat/web/ui/`, `npm ci`,
`npm run check` (tsc) and `npm run build`, then `git diff --exit-code ergostat/web/static/app` (the built page is
committed: a commit whose committed build differs from what its sources build is wrong). For other projects a build is
an image or a binary; the shape is the same.

```yaml
# today (SPEC §5a, §9.3 emit with when:, has(); §9.5 takes, faults; §9.3 on: with after: and backoff:)
materializations:
  build:
    query: key.startswith('build/')
    fields:
      state: {values: [queued, built, failed-infra, failed-code]}
      commit: text
      cache:  {values: [hit, miss]}       # the cache key: hash of uv.lock, package-lock.json and the ui sources
      minutes: number
      tail:   text                         # the log's last 2,000 characters
blocks:
  build:
    type: program
    agent: factory-programs
    takes: {materialization: commit, at: pushed, to: [built]}
    runs-on: builds
    faults: {healthy: goal.machine-quiet}
    timeout: 15m
    run: python3 dev/v2/valves/build.py    # prints build/N's events and commit.built or commit.build-failed
    out: flow.commits-built
  build-infra:                             # a build that failed for reasons outside the code
    type: emit
    agent: factory-rules
    on: {event: commit.build-failed}
    emit:
      event: build.infra
      item: data.build
      when: "has(data.tail, 'No space left') or has(data.tail, 'Could not resolve host') or has(data.tail, 'Cannot connect to the Docker daemon') or has(data.tail, 'ETIMEDOUT') or has(data.tail, 'Killed')"
      data: {commit: data.sha}
  build-code:                              # everything else is the code's: the commit goes back
    type: emit
    agent: factory-rules
    on: {event: commit.build-failed}
    emit:
      event: commit.sent-back
      item: "'commit/' + data.sha"
      when: "not (has(data.tail, 'No space left') or has(data.tail, 'Could not resolve host') or has(data.tail, 'Cannot connect to the Docker daemon') or has(data.tail, 'ETIMEDOUT') or has(data.tail, 'Killed'))"
      data: {sha: data.sha, why: "'its build failed: ' + data.tail"}
  rebuild:                                 # infrastructure: try again later, the same commit
    type: emit
    agent: factory-rules
    on: {event: build.infra, after: 1m, backoff: {factor: 2, cap: 30m}}
    emit: {event: commit.pushed, item: "'commit/' + data.commit", data: {sha: data.commit}}
auxiliaries:
  build-cache-hits: {unit: share, description: builds whose cache key was already built, over the last 50}
```

- **Rules first.** The classification is two `when:` expressions over the log's tail (`has()`, SPEC §5a, *Expressions*).
  They are written twice (as a condition and its negation) because an emit rule says one event; a `lookup` signal rule
  does not fit events. A shared list of patterns would be cleaner (a parameter that is a list: not in SPEC; §13, L12).
- **An infrastructure failure spends no attempt.** `faults: {healthy: goal.machine-quiet}` on the build block gives a
  run that fails while the machine is unhealthy back uncounted (SPEC §9.5, *Faults*); the rule above catches the
  failures the health goal did not see, and the backoff keeps a broken network from rebuilding every minute.
- **An unclassified failure goes to the code.** A builder is cheaper to bother than main is to break. When a code
  failure's tail matches no pattern and the builder's next push changes nothing near it, the integrator sees it (a
  claim contradicted, §10.2) and may add a pattern, which is a model change.
- **Later, down the ladder:** a narrow AI (haiku) classifying unmatched tails, with a naive Bayes program in shadow
  (`moving: {to: classify-nb, phase: shadow}`, today), as learning-systems.md §2.1 sketches for test failures.
- **The cache** is the build tool's own (uv's, npm's); the model only measures it (`cache: hit|miss`), so a cache that
  stops hitting is seen as a rise in build minutes, not guessed at.

## 10. The people and AI parts, kept concrete

```yaml
# today (SPEC §10 agents and their kinds; invariant 4: every agent shows its rung)
agents:
  owner:            {kind: person, description: the owner, who asks and decides}
  integrator-ai:    {kind: ai, model: sonnet, description: one resident session for the judgement calls rules cannot make}
  builder-ai:       {kind: ai, model: sonnet, description: one session per change, in its own worktree}
  supervisor-ai:    {kind: ai, model: sonnet, description: changes the factory's own model, on request}
  factory-rules:    {kind: rule, description: the factory's event rules (type emit)}
  factory-programs: {kind: program, description: the valves of section 12}
```

### 10.1 Builders: AI in worktrees, producing commits

| | |
|---|---|
| **Takes** | a `change` at `building` (revision 1's change, §15), one run each, under `takes: areas:` so two builders never touch the same paths at once |
| **Sees** | its context recipe (SPEC §12j): the change's brief, the owner's words, the confirmed decisions in scope; on a change sent back, the commit's `why_not`, its failed tests' messages and signatures, the bisection's evidence; on a `fix` change, the test's history (its flips, `flake_kind`, the runs that flipped it) |
| **Acts through** | its worktree (edits, commits, each commit with a `Change: <change id>` trailer); the action `ready`, which says `commit.pushed` for each commit it made (sha, branch, files, lines, `stacked_on` when it built on another unmerged commit); `preview` (revision 1) |
| **Never** | pushes (the sandbox has no network; `push-main` is the merge valve's); edits a test's expectation without it being seen (§15.4); kills a process it did not start (the deny list, §15.7) |
| **Rung, and down the ladder** | AI agent. A narrow AI for counted mechanical classes (a rename, a doc fix) once they are counted; a `fix` change for an `alone` flake (an isolation fault) is a likely early one |

```yaml
# today (SPEC §9.3 ai; §9.5 takes, areas, pool; §12j context; §12k workspace, tools, actions)
actions:
  ready:
    run: python3 dev/v2/valves/ready.py {change}  # says commit.pushed for each commit on the branch not yet said
    gate: auto
    args: {change: the change this branch builds}
blocks:
  builder:
    type: ai
    agent: builder-ai
    prompt: prompts/builder.md
    context: builder
    takes:
      materialization: change
      at: building
      to: [ready, blocked]
      areas: {touches: touches, holding: [building, ready], map: {code: {paths: ["ergostat/*", "tests/*", "docs/*", "dev/*"], owner: lane}}}
    pool: {now: block.clean-landings-adapt, most: 6}   # revision 1's WIP loop (§15.3)
    workspace: code
    tools: [Read, Edit, Write, Grep, Glob, "Bash(uv run python -m pytest:*)", "Bash(git add:*)", "Bash(git commit:*)"]
    actions: [ready, preview]
    timeout: 1h
    affects: goal.clean-landings
```

### 10.2 The resident integrator: the judgement calls

The rules decide every case they can. What is left, and the integrator's valves for each:

| Case | Rule first | Then the integrator | Its valve |
|---|---|---|---|
| **An interaction**: the culprit passes alone (`confirmed: false`) | the culprit is reverted anyway (it is the first commit after which main fails) | which change goes back with what words; whether an earlier commit is the one at fault | `send-back` (with evidence), `blame` (names another commit: `bisect.blamed` with `by: integrator`) |
| **An undecided bisection** (budget spent, unknowns) | merging is gated off (`tests-green` missed); the narrowed window is said | probe more, revert the whole window, or ask the owner | `rebisect` (opens a search with a larger budget), `revert-window`, `ask` |
| **`base-red`**: a test fails on the verified commit itself | held; tests that flip are quarantined by the rule | a `fix` change with the evidence, or a revert of something older | `open-fix`, `blame` |
| **A test expectation changed** (§15.4) | the commit waits (`blocker: expectation`) | agree with a reason citing the ask or decision, or refuse ("fix the code, not the test") | `agree` |
| **A duplicate solution** (§15.5) | the change waits; the solution is `contested` | choose one, send the change back, or ask the owner | `register`, `send-back`, `ask` |
| **A flake the rules cannot place**: `flake_kind: alone` repeatedly after fixes | quarantined by the rule | whether it is the test's fault or the code's (an isolation bug in ergostat is a product bug) | `open-fix` (kind fix or kind product) |
| **A build failure matching no pattern twice** | sent back as code | infrastructure or code; propose a pattern | `send-back`, or a model change through the Supervisor |

```yaml
# today, except resident items over several materializations (proposed, revision 1 §10)
blocks:
  integrator:
    type: ai
    agent: integrator-ai
    prompt: prompts/integrator.md
    resident:
      items: {materialization: commit, states: [culprit]}
      # proposed: [{materialization: commit, states: [culprit]}, {materialization: tests-green-bisection, states: [undecided, base-red]},
      #            {materialization: expectation, states: [changed]}, {materialization: solution, states: [contested]},
      #            {materialization: change, states: [blocked]}]
      handoff: 150000
      gap: 15s
      turns-an-hour: 30
    on: {event: [bisect.blamed, bisect.undecided, bisect.base-red, test.expectation-changed, solution.contested, change.blocked], emits: []}
    every: 10m
    actions: [send-back, blame, rebisect, revert-window, open-fix, agree, register, message, open-ask, shape]
    tools: [Read, Grep, Glob]                     # it reads the code to judge; it never edits
    affects: [goal.tests-green, goal.merges-flow, goal.no-second-solutions, goal.tests-kept]
```

**Its answers become rules** (invariant 5). Every turn's decisions are recorded with their case and inputs (the
resident's statuses and decisions, SPEC §9.3). When one kind of case has been answered the same way N times (the owner
picks N), the role drafter (SPEC §10, *A replacement drafted*) proposes an event rule for it through the change path,
shadowed against the integrator first (`moving: {to: RULE, phase: shadow}`). Likely early ones: "an interaction whose
culprit touched the failing test's file: send the culprit back"; "a build failure ending in `MemoryError`: infrastructure".
The goal is an integrator woken rarely by CI/CD: in a quiet week, never.

### 10.3 The Supervisor: changing the factory's model

The Supervisor (supervisor.md, built as a prototype) changes **the model**, never the code and never the world, on the
owner's words, through the change path (checked, dry-run, judged, written under `accept: all`, undoable). The changes
this model invites, each a one-line diff a person can read:

- a parameter: `retries-most: 3` for a week of heavy load; `chronic-flips: 2`;
- a pattern in `build-infra`'s `when:`;
- a goal's setpoint or limits: `quarantine-small: <= 5`; `selection-breadth` limits `[1, 3]`;
- a new suite (a `suite` value and its paths), or the blocker's expression (a new reason a commit may not merge);
- a rule the role drafter proposed from the integrator's answers.

It never changes its own block or the integrator's (`improve.governs`, supervisor.md).

### 10.4 The owner

The owner asks (revision 1's asks), answers the integrator's questions in the Inbox, and corrects. Nothing in this
model waits on the owner's approval (MEMORY: *no approvals*): `push-main` is `gate: auto` because it is a fast-forward
of a commit the model judged, and it is the one act on the world. Whether a revert pushed to GitHub main should be held
for the owner is open question 3.

## 11. What the owner sees

Every page is a dashboard of existing panel kinds, built from a user story and an approved mockup (CLAUDE.md, *The
page*). None is designed here. The stories to write, and the model queries their panels would start from (QUERYING.md):

| Story (to write) | Answers | Model queries |
|---|---|---|
| **Tests now** | what is failing on main, what is flaky, what is quarantined, and since when | `all \| materialization test \| items \| where state in (failed, retrying) \| show suite, message, signature, commit, failures \| sort -failures \| as table`; the same `where state = flaky \| show flips, flake_kind, last_flip_at, file \| sort -flips`; `where state = quarantined \| show flips, last_flip_at, fix_commit \| as table` (the quarantine list); `all \| materialization test \| states \| show items \| as series` (the stocks over time) |
| **A test** | its lifecycle, every run that moved it, why it is in its state | its item page (story 07: lifecycle, makers, neighbours) and `all \| item $item \| items \| lineage \| show field, value, set by, run, when` (each field's `set in`, opening the run's trace) |
| **Retries** | how many runs needed retries, how many flipped, what they cost | `all \| materialization suite-run \| items \| where attempt > 0 \| show kind, commit, attempt, mode, failed, flipped, minutes \| sort -last \| as table`; `goal flake-rate \| as control` |
| **Commits** | what is waiting to merge and why not | `all \| materialization commit \| items \| where state in (testing, tested, mergeable) \| show title, blocker, why_not, selected_run, stacked_on \| as table`; a commit's `lineage` for its `set in` |
| **Main** | verified point, unverified batch, red or green, the bisection under way | `all \| goal tests-green \| as control`; `all \| materialization tests-green-bisection \| items \| where state in (open, probing) \| show lo, hi, rounds, probes, why`; its probes `\| follow ... \| as spans`, one bar a probe, grouped by round (CI/CD §2.5's staircase) |
| **The factory's loops** | every loop above, met, correcting or stuck, and where each stuck one stops | `all \| where kind = goal \| show state, how far, stuck at, who acts \| as table`; `all \| as control` (the Blocks diagram: each loop's row, with its controller's rung) |
| **Evidence for a manager** | per week: commits merged, culprits, escapes past verification, flake rate, quarantine size, retry minutes, selection catches, cost per change | model queries on the goals' parts over the week; one dashboard |

The Blocks diagram (story 10's loop row) is where the loops of §1 are seen as loops: `tests-green` with `bisect`
beside it and `revert` on the plant; `retries-settle` with `retry · emit · rule` and `run-tests · program`;
`merges-flow` with `mergeable · emit · rule` and `merge · program`; the two cascades (`verify-runs-green` over
`main-covered`, `selection-catches` over `select`). Each block's box says its rung; each goal says met, correcting or
stuck.

## 12. All the programs, and everything that decides

### 12.1 The programs

| Program | Lines (estimate) | Acts | Why it decides nothing | Replaces |
|---|---|---|---|---|
| `junit_ingest.py` | 110 | reads a JUnit file; prints `suite.cases` chunks and `suite.finished` | outcomes are the XML's; states are the fold's; the delta filter is a send-on-delta | `flakes.py`'s writes, `batches.py`'s run events, `queue.excused()`'s bookkeeping |
| `run_tests.py` | 45 | makes the tree; runs one pytest command in the container under the watchdog; calls the ingest | ids, mode, tree, deselection are read from the run item and the record | `queue.suites()`, `rerun`, `fac.beside()` |
| `select_tests.py` | 45 | computes the ids a breadth names; queues the run | the breadth and its table are the model's (§8.1) | `queue.browser_wanted()` |
| `build.py` | 35 | runs the build; prints its outcome and tail | classification is the rules' (§9) | nothing (no build step today) |
| `merge.py` | 40 | dry merge, fast-forward, asks `push-main`; reports a conflict | which commit, when, and what a conflict means are the model's | `queue.picks()`, `land()`, `stack()` |
| `revert.py` | 45 | `git revert` with trailers, newest first; asks `push-main`; `--stacked` sends unmerged dependents back | which commits are reverted is `bisect:`'s and the relation's | `verify.revert()`, `reapplied()` |
| `ci_tree.py` | 40 | builds base + suspects up to i, less excluded (CI/CD G2) | the tree is named by the probe item | `halves.py`'s trees, `verify.first_red`'s builds |
| `move_ref.py` | 5 | `git update-ref REF NEW OLD` | the state is the truth; the ref is a copy | `verify.green()`'s ref |
| `gitlog.py` (a daemon, collector) | 70 | first-parent history as `commit.landed` and `commit.reverted`, with seq, files, lines, trailers; idempotent by sha | it only records (a collector, SPEC §9.4) | `escapes.py`, `landing.py`, `onmain.py` |
| `coverage_map.py` | 60 | a daily coverage run on main; `test.covers` events | the relation it fills is read by `select` | nothing |
| `ready.py` | 25 | a builder's commits as `commit.pushed` | it says what the branch holds | `implement.py`'s bookkeeping |
| `push-main` | 1 (an action's `run:`) | `git push github SHA:refs/heads/main` | fast-forward only; the remote refuses anything else | the queue's push |
| **total** | **about 520** | | | **dev/bin: 16,409** |

Revision 1's `nearest.py` (80), `expectations.py` (60), `preview.py` (50) and its transcript collector (120, stages 0
to 2 only) come on top (§15): about 830 in all. Every one is a valve or a sensor.

### 12.2 Every decision, and where it is

| Decision | Where | Rung |
|---|---|---|
| Is this test failing, flaky, fixed, quarantined? | the `test` materialization's computed state | rule (the fold) |
| Retry? How many times, how soon, alone or not? | `retry` (`on:` with `after:`, `backoff:`, `when:`), `retries-most` | rule |
| Is a whole red run the machine? | `infra-failed-most`, in the `main-case` and `suite-run` folds | rule |
| Quarantine, release | `quarantine`, `release` (`takes: where:` on computed fields) | rule |
| Ask for a fix | `ask-fix`; the fixers' pool from `flake-rate` | rule |
| May this commit merge? Why not? | `blocker`, `why_not` (computed, through relations); `mergeable`, `send-back` | rule |
| In what order; stacks bottom-up | `takes: order: seq, unblocked: true`; `stacked_on` with `starts_at` | rule (the dispatcher) |
| Merge while main is red? | `goal: {name: tests-green, when: met}` on `merge` | rule (an implied onoff) |
| When to verify | `main-covered`, `main-fresh`; `verify-covered`, `verify-fresh`, `reverify` (`on: {missed: ...}`, `on: commit.reverted`) | rule |
| How big a batch | `verify-runs-green`'s `adapt:` | rule (integral) |
| Which commit broke main | `bisect:` | rule (the bisect block) |
| What to revert | the culprit state; `base_reverted` by broadcast | rule |
| How wide a commit's tests | `selection-catches`'s `adapt:` on `selection-breadth` | rule (integral) |
| Infrastructure or code? | `build-infra`, `build-code` | rule |
| How many builders | `clean-landings`' `adapt:` (§15.3) | rule (integral) |
| Ambiguous culprit, duplicate, expectation, undecided search | the integrator | AI (resident) |
| How to make the change | a builder | AI |
| What the factory should be | the owner, and the Supervisor on their words | person, AI |

Nothing in §12.1 appears in the right-hand column. That is the test of the design: a reader who wants to know why main
was reverted reads a goal's miss, a bisection item and a culprit's evidence, each on a page, and never a Python file.

## 13. What ergostat lacks, mechanism by mechanism

S is a day or less, M a few days, L a week or more.

| # | Mechanism | Lacks | Size | Note |
|---|---|---|---|---|
| L1 | Tests as items | a JUnit ingest | S as a program (this proposal's); M as a built-in (`ergostat event --add --from junit FILE`) | recommended: the program first; a built-in only once a second runner's dialect has been read |
| L2 | Tests as items | **nothing for batch transitions**: `each()`, `id`, `item`, `every()` do it today | none | measure the cost: a chunk of 500 folded into 500 items; 6,300 items per full run in delta mode's worst case (a mass failure) |
| L3 | Tests as items | an event-size and record-growth measurement for `suite.cases` | S | stage 1 measures bytes a run and events a day, full and delta; the owner's long-run slowdown makes this a gate, not a nicety |
| L4 | Retry | **nothing**: `on:` with `after:`, `backoff:`, emit's `when:`, the trigger budget | none | the retry count as a setting needs CI/CD's G6 (S) |
| L5 | Commits | a git-log collector; commit identity across a rebase (`Change:` trailer) | S; M | CI/CD's G1 and G8 |
| L6 | Eligibility | **nothing**: computed fields through relations, `takes: where:` on them, `unblocked`, `starts_at` | none | to confirm by `check`: a computed `values:` field read in `takes: where:` with a list (`blocker: [tests, conflict]`) |
| L7 | Bisect | the `bisect:` goal type and block | L | CI/CD's G7; prototyped as an owner's goal type with a 60-line narrowing program |
| L8 | Merge, revert | one writer of main across blocks | S to M | CI/CD's G5; meanwhile git's own fast-forward refusal and a nack |
| L9 | Selection | coverage as a relation at scale | M | hundreds of thousands of links; maybe per module (§8.2). Measure first |
| L10 | Verify | `measure: sum, field:` on a materialization sensor | S | CI/CD's G3; commits counted meanwhile |
| L11 | Verify | **nothing**: an emit rule started by a goal's miss queues the run | none | (a goal-gated program would need an `any` inside an `all`; §7 says why the miss is the better form) |
| L12 | Builds | a list-valued parameter (the infrastructure patterns, the browser paths), readable in `when:` | S | written twice meanwhile (§9) |
| L13 | Integrator | a resident's `items:` over several materializations | S | revision 1's |
| L14 | The owner's view | none new: item pages, lineage, traces, `as control`, `as spans` exist | none | pages need stories and mockups (§11) |
| L15 | Flakes over a window | a per-item count over the last N days (folds have no clock) | none needed | `flips_since_fix`, reset by a touching commit, stands in; a window would need a scheduled re-fold or a sensor per item, neither justified |

Not lacking, said because it was asked: **"batch transitions of many items by one run"** exist (L2), and so does
"an event about many items" for verification and the revert closure (§5.1's broadcasts), which CI/CD listed as G4.

## 14. A staged plan, and what is hard

### 14.1 Stage 1: tests as items and the retry loop, on this repository's suite, read-only, testable on replays

**What.** In `dev/v2/` beside the old factory (FACTORY.md's place), in its own `ERGOSTAT_HOME`, on a copy:

1. `junit_ingest.py` and the `test` and `suite-run` materializations, the test stocks and flows (§2.7), the goals
   `retries-settle`, `flakes-few`, `flake-rate`, `quarantine-small`, `quarantine-young`, `tests-green` **without**
   its `bisect:` section, and the rules `retry`, `quarantine`, `release`. **No valve**: `run-tests` is not declared.
2. A capture wrapper the owner's workflow already passes through: today's suite command gains `--junitxml=FILE`
   (pytest's own flag; no install, works under `-n 8`), and the file is kept with the commit it ran on. Nothing else in
   the workflow changes. The retries today's workflow does by hand (rerunning failing tests) are captured the same way,
   as attempts.
3. The engine reads the files as they come (the wrapper says `ergostat event --add` with the ingest's events). The
   retry rule fires and its `suite-run.retry` events queue runs that nothing takes: each is a **would-have-retried**,
   with its time, compared with what the person did.

**Tested by (replay, deterministic, no suite run).** A fixture directory of JUnit files, made by hand and from real
runs, replayed with `ergostat run --replay` on the virtual clock (DEVELOPMENT.md, *Replaying a recording*):

| Test | Planted | Expected |
|---|---|---|
| a clean run | 6,300 passing cases | every test `passed`; no `suite.cases` events beyond the first run in delta mode |
| one failure, then a retry that passes | test X fails at attempt 0; the retry fixture passes it on the same commit | X: `retrying` (never `failed`), then `flaky`, `flips` 1; `tests-green` met throughout; the retry fired at +30 s |
| one failure that stays | X fails at attempts 0, 1 and 2 | X `failed` after attempt 2; retries at +30 s and +60 s more; none after the cap; `tests-green` missed |
| pass only alone | X fails at 0 and 1 (retry mode), passes at 2 (alone) | X `flaky`, `flake_kind: alone` |
| a mass failure | 400 failures in one run | no test moves; the run `unknown`; `retry-unknown` fires once |
| a chronic flake | X flips three times on three commits | X `quarantined` by the rule; the list query shows it with why |
| a fix | a `commit.landed` touching X's file, then 5 passing runs | X `fixed`; `release` fired if it was quarantined |
| a fix that is not | the touching commit, 3 passes, then a failure | X back to `retrying`, never `fixed` |
| a renamed test | a full run without X | X `removed` (final) |
| restart in the middle | the engine stopped during a retry's 30 s wait | the retry runs once on restart, never twice |

Each runs in seconds on a fixed seed, as tests in `tests/`. Then **one week live, read-only**: the measures against
what happened (the old `flakes.py` readings and `tests/quarantine.txt` as the comparison), and the record's growth in
bytes a day (L3), full mode against delta.

**Useful when.** The owner sees, on existing item and goal pages, every test that failed on main this week, which were
flaky, each with its run history, and how many retries the person did by hand that a rule would have done. That is
the baseline for stage 2.

**Hard in stage 1.**

- **Test identity.** Parametrised ids carry values (`test_x[case-3]`, sometimes a path or a float); a rename is a new
  test and a `removed` one; under xdist the JUnit file's `classname` is the module, and pytest's `file` attribute is
  missing unless `junit_family` says so. The ingest's id rule is the one place this lives, and the fixture set must
  cover it.
- **Collection errors** produce no `<testcase>` for the tests they hide: the run is `unknown` and those tests keep
  their states, which is right and will look odd (a broken import does not make 300 tests fail; it makes one run unknown).
- **The record's growth** is the risk the owner has already felt. Delta mode is the design; stage 1 measures whether
  it is enough before anything depends on it.
- **The machine.** Retries are cheap (a few tests), but they are suite runs, and this Mac has panicked from suites.
  Stage 1 runs none; stage 2's first retries run in the container under the watchdog, one at a time.

### 14.2 The stages after

| Stage | What | Tested by | Hard part |
|---|---|---|---|
| **2. The retry valve, live** (days) | `run-tests` declared, `pool: 1`, in the container, taking only retries (the stage's only queued runs are the retry rule's: the person's own suite runs stay theirs) | the stage-1 measures against stage 1's would-have-retried list, over a week: flips found, minutes spent, hand reruns avoided | load: a retry under the same load that made it fail flips for the wrong reason; `machine-quiet` as the fault |
| **3. Commits as items, read-only** (days) | `gitlog.py`, `ready.py`, the `commit` materialization with `blocker` and `why_not`, beside the coordinator's practice; nothing merges through it | `why_not` against what the coordinator did, commit by commit; a truth file of 30 commits labelled by hand (merged when, why held) | identity across rebases (L5): today's agents rebase and push to main straight, with no trailer |
| **4. Bisection on a simulated history, then on this repo's past** | CI/CD's stage 1 (`bisect:` as an owner's goal type, on `ci-sim`) wired to `commit` and `tests-green`; then replayed over last month's history with probes in the container | CI/CD's planted cases; then its culprits against the hand reverts in the history | the history moving under a search; probes heavy on this machine |
| **5. Merge and verify, handed over** (two weeks) | `select` (breadth 3 first: the full suite before merge, as today), `merge`, the verify rules, `revert`, `push-main`; then breadth 1 | main's red hours, merges per day, escapes past verification, against stages 3 and 4 | the first real revert on GitHub main (open question 3) |
| **6. Selection and the cascades** | `coverage_map.py`; `selection-catches`' and `verify-runs-green`' `adapt:` switched from shown to acting | catch share held; verify runs green; suite minutes per merged commit falling | coverage's cost (L9) |
| **7. Builders and the integrator** | revision 1's stages 2 to 5 (§15), now with these mechanics under them | revision 1's measures: ask-to-feature time, duplicates, clean landings | as revision 1 said |

### 14.3 What is hard, said plainly

- **Flakiness on this machine is partly the machine.** Many of the suite's flakes are timing under load (the
  quarantine's own reasons say "fails under load"). Retrying under the same load measures the load. The retry's 30 s
  wait, `machine-quiet` as the fault, and `flake_kind` help; none of them separates a slow machine from a racy test.
  The integrator's case "a flake the rules cannot place" is where that judgement lands.
- **Three materializations, one truth.** A test's state, a run's state and a commit's state are folded from the same
  events by different rules. A bug in one rule disagrees with the others silently. Coherence (SPEC §12l) checks the
  views against each other; the fixtures in §14.1 are the first line.
- **Computed fields through relations are new** (2026-12-02). Eligibility leans on them hardest. Their cost per look of
  the dispatcher (one indexed lookup per related item) is fine for tens of waiting commits; it is not measured yet.
- **Rules that grow into Python in YAML.** `blocker`'s expression and `build-infra`'s patterns are where that would
  happen. Each condition here is from a record in `dev/records`; a condition with no record behind it is left out.
- **Selection is the closest thing to a decision in a program** (§8.1), and coverage is expensive. Breadth 3 (the full
  suite before merging) is the safe start, and the cascade only narrows it as `selection-catches` proves it may.
- **Bisection is CI/CD's hard problem** (its §8): monotone failure, interactions, noise, a moving history, identity.
  Nothing here makes it easier; it only makes sure bisection never starts on noise.
- **Slow evidence.** Tens of commits and a few red verifications a day: each stage's comparison needs a week.

## 15. Revision 1's good parts, wired to the mechanics

### 15.1 The ask as the unit, and changes built as commits

An `ask` is the owner's message, shaped by the integrator into at most three `change`s that each land alone (revision
1's §1.2 and §4.2 hold unchanged). A change is built as one or more commits; the relation `commit.change` links them.
A change is `landed` when its commits are merged, and **live** when they are verified and the owner's instance runs a
main that holds them. The ask's lead time, measured, not steered (revision 1 §2.3), is now read from these states: time
shaping, time building (the builder's run), time testing (the selected runs and retries), time waiting to merge
(`commit-wait-hours`, with `why_not`), time unverified. The owner's "3+ hours before I see any feature" is split into
those five parts, each a stock's age.

### 15.2 Who creates work

Only the owner's words create asks. The named exceptions, each a `change` (never an ask) made by a rule in this model:
a `fix` change from a quarantined test (`ask-fix`, §4.4), a `test-gap` change from an escape past verification
(`test-gap`, §8.1), and a culprit's change sent back (`culprit-back`, §6.3). Their rates are flows the owner sees; none
is unbounded (the fixers' pool, the quarantine's own size, the escapes' rarity).

### 15.3 WIP limits, set by a loop

`clean-landings` (`share: change.clean`, `over: {last: 30}`, `>= 0.9`) with `adapt:` on `builders-at-once`, limits
`[1, 6]` (revision 1 §3.6; today). **Clean** is now measured from the commits, not judged: a change is clean when every
commit of it merged with no send-back and none became a culprit. Lead time is not steered (it has no sign in WIP).

### 15.4 Test expectations change only with agreement

`expectations.py` (60 lines, no AI) runs on `commit.pushed`, reads the commit's diff under `tests/`, and says
`test.expectation-changed` for each test whose expectation it weakens or alters (an assertion's expected value, a
deletion, a skip or xfail added, a time bound or tolerance raised, an entry in `tests/broken_by_redesign.txt` or
`tests/quarantine.txt`), and `commit.expectations` with the count. The test item shows `expectation: changed`; the
commit's `blocker` is `expectation` until the integrator's `agree` says `test.expectation-agreed` (with a reason citing
the ask or decision) for each, or refuses and the commit is sent back. CLAUDE.md's "never raise a time bound to pass
under load" becomes this blocker, not a sentence in a brief. A goal `tests-kept` (expectations changed and not agreed,
`<= 0`) is the integrator's to serve.

### 15.5 No duplicate solutions

The registry of `solution` items, `nearest.py` before building and at `commit.pushed` (on the diff: a new public name
matching an active solution, or removals in a solution's paths), `contested` held at 0 by `no-second-solutions`
(revision 1 §4.1, unchanged). Wired here: a commit whose change has a contested solution waits, by one more line in
`blocker` (`'duplicate' if change.contested else ...`, through the `change` relation), with its `why_not` naming the
solution.

### 15.6 The integrator

Revision 1's integrator (one resident session, its observer made of objects, shaping, re-engaging, judging) and §10.2's
are one block. The mechanics remove most of what revision 1 left to it: landing, retries, flakes, bisection and
reverts are rules now. What it keeps is shaping asks, deduplicating, and the judgement calls of §10.2.

### 15.7 Isolation, budget, and nobody kills another's processes

Unchanged from revision 1 §4.5 to §4.7: each builder in its own worktree from a workspace pool, fenced by its lease;
areas; no push from a builder (the sandbox has no network); never `git stash`, never `origin`; the factory's record in
its own home; `pkill`, `killall` and `kill -9 -1` in the gated session's deny list (proposed, S); only ergostat stops
runs, through leases; the day's AI budget, `turns-an-hour:`, `stall:` on every goal an AI acts for; cost per ask from
runs rolled up to changes (proposed, M). Suites one at a time, in the container, under the watchdog, now as the
`suites` compute pool every suite valve names (`runs-on: suites`).

## 16. Open questions, each with a recommendation

| # | Question | Recommendation |
|---|---|---|
| 1 | Retries inside the runner (pytest-rerunfailures), or JUnit out and retries by ergostat? | **JUnit out, retries by ergostat, the runner's retries off** (§2.1). Read in-runner retries only from an observed outside CI |
| 2 | One event per test case, or chunks? Every case, or only changes? | **Chunks of 500, delta mode** once stage 1 has measured both. One event a case grows the record with what ran, not what changed |
| 3 | May a revert be pushed to GitHub main without the owner? | Under *no approvals*, only world acts wait. **`push-main` at `auto` for merges (fast-forward of a judged commit); reverts of a `confirmed: true` culprit at `auto` after stage 5's measures; an unconfirmed culprit's revert asks the owner** (CI/CD's question 3, the same answer) |
| 4 | How many retries, how soon? | **2 retries, 30 s then 60 s, the second alone.** A parameter now; a setting `adapt:` moves once CI/CD's G6 exists (§4.5) |
| 5 | What makes a test `fixed`? | **A commit that touched it (or, with coverage, what it covers), then 5 passes in a row on main.** Five is `flakes.py`'s number; the owner may change it |
| 6 | When is a flake chronic enough to quarantine? | **3 flips since its last fix attempt**, and the quarantine held at 8 (today's number), each test at most 14 days (the open question in regression-quarantine-goals.md, answered with a number to change) |
| 7 | Do selected runs (on a commit's tree) move tests' states? | **No: only main runs do**; selected runs count flips only (§1). Otherwise a builder's broken branch would make main look red |
| 8 | Start selection at which breadth? | **3 (the full suite before merging), as today**, narrowed by `selection-catches` only once coverage is mapped and the catch share holds |
| 9 | Merge-first or verify-first? | **Merge first, verify after** (the record's lesson), with batch size a loop; breadth 3 before merging makes it nearly verify-first at the start |
| 10 | Is a commit or a change the item that merges? | **The commit.** Changes are the work; commits are what main holds and what bisection blames. A change of several commits merges as a stack |
| 11 | Should the browser suite be a separate suite value or a breadth? | **A suite** (`suite: browser`), selected by path at every breadth, as `queue.browser_wanted()` does today, and run daily on main (the old browser-daily record) |
| 12 | Where does this live? | **`dev/v2/`**, beside `dev/`, frozen; each old part retired once its replacement has run a week (revision 1, question 7) |
| 13 | Is the coverage run worth it? | **Not until stage 6.** Breadth 3 needs none; breadth 0 and 1 with a naming rule are measured first, and coverage is added only if `selection-catches` cannot hold without it |
