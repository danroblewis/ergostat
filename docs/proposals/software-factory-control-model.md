# The software factory as one control model

Status: **proposal** (2026-12-04), for the owner. Nothing here is built. It takes the owner's ask, "a big shot at
'software factory as a control model', with the program bits as small as possible, mostly ergostat, loaded with good
behavior", and designs the whole factory, from the owner's ask to a feature the owner can see, as one ergostat control
system. Every YAML key is marked: unmarked keys are in SPEC as of today; `# proposed` marks what is not.

It builds on, and does not repeat:

- [docs/FACTORY.md](../FACTORY.md) (2026-12-03): the factory as it ran, its main-health loops, the handover pattern,
  modelling the factory from its record. Kept; this proposal adds the flow of work that FACTORY.md left to "the
  coordinator".
- [cicd-control-model.md](cicd-control-model.md) (written in parallel): the merge gate, landing, verification, the
  `bisect:` primitive, revert, release, and observing CI versus owning it. Here those are one valve, `land`, and the
  stocks it reports. Their mechanics are that proposal's.
- [resident-agents.md](resident-agents.md) (built), [supervisor.md](supervisor.md) (prototype built),
  [learning-systems.md](learning-systems.md) §2.1 and §2.9, [role-decomposition.md](role-decomposition.md),
  [review-at-the-feature.md](review-at-the-feature.md), and SPEC §9.1 (traces), §9.3 (triggers, `type: emit`,
  residents), §9.5 (`takes:`, areas, lanes), §12g (claims), §12h (messages), §12i (the intent judge), §12j (contexts),
  §12k (workspaces, the sandbox).

## In one page

- **One ask is the unit of work, and only the owner's words make one.** The old factory drowned in its own work: gaps
  from GAPS.md, a planner that split them, a librarian that turned lessons into gaps, `depends-on` chains between
  them. Here an ask is the owner's message, shaped into at most three changes that each land alone. No change waits
  on another change. An AI may notice things; what it notices is not work until the owner or the integrator says so.
- **One resident integrator holds the whole picture.** It is this week's coordinator made a block: one long-lived AI
  session that shapes asks, deduplicates them against what exists, starts builders, re-engages them with new
  information, judges what lands, and answers the owner in chat. It is the only AI with the whole picture, and the
  only one that decides anything across changes.
- **Everything else is small.** Builders are ad-hoc AI runs in worktrees, one change each. The mechanical parts are
  rules (`type: emit`), built-in triggers and a handful of programs, about 400 lines in all against 16,409 in
  `dev/bin/` today. Landing is the CI/CD proposal's valve.
- **Good behaviour is built as mechanisms, not hopes.** A registry of solutions checked before building and again at
  landing (duplicates are the owner's top concern). WIP limits set by a loop. A test's expectation changed only with
  the integrator's recorded agreement. Areas that keep two builders off the same files. A sandbox, a budget, and a
  first answer to every ask within minutes.
- **The owner's metric is the time from ask to a feature they can see.** It is measured, shown, and the objective the
  factory's outer loops serve. It is not adapted on directly, because it is not monotone in WIP (§2.3).
- **It starts by watching.** Stage 0 replays this week's real factory (the coordinator's transcripts and git) into a
  read-only model, within a day, and shows the owner this week's ask-to-feature time. Then the controllers are handed
  over one at a time, the integrator first in shadow beside the coordinator.

## 0. The evidence: what failed, what worked, and the mechanism each asks for

| What the owner saw | Why, in control terms | The mechanism here |
|---|---|---|
| "stuck behind layers of dependent tickets" | work items waited on work items: a dependency graph is a chain of delays, and each link added dead time | no change waits on another (§4.3): a blocked change goes back to the integrator to re-plan, it never queues |
| "our ticket queue grew too fast" | the inflow was endogenous: AI roles created work (the planner's splits, the librarian's lesson gaps, the groomer), so the queue's inflow grew with the factory's own activity, a positive loop | only the owner's words create asks (§4.3); AI notices go to a list that is not work |
| "too cumbersome to make small changes" | every change paid the full path: definition, plan lint, review, a merge queue behind four suites | the path's cost is proportional to the change (§4.2): a small change is a builder run, the targeted tests and a landing |
| "3+ hours before I ever see any feature" (implementor and reviewer types in a queue) | a pipeline of hand-offs, each with its own queue; lead time is the sum of the waits | one builder takes a change end to end; review is a sampled sensor after landing, per ask; the first answer is the integrator's, in minutes (§4.8) |
| "two solutions to the same problem ... features appearing and disappearing" | no shared state of what exists: each builder saw only its brief, and the canonical choice lived in nobody's memory, or in one session's | a registry of solutions as objects, checked before building and at landing; "a second solution" is a stock held at 0 (§4.1) |
| "bad ill-informed fixes" to failing tests | the fastest way to make a test pass is to change the test, and nothing measured that | a test's expectation is a protected interface; changing it needs a recorded agreement with a reason (§4.4) |
| "we didn't have it running long enough to know if it was even capable of big changes" | no measurement of large asks at all | a big ask is shaped as a rolling wave of landable slices, and stage 5 runs one end to end on purpose (§8) |
| **What worked:** one coordinator with the whole picture, steering live, deduplicating, merging, re-engaging agents | a single supervisory controller with a good observer (it read everything) and fast actuation | that coordinator becomes the resident integrator, with its observer made of objects instead of its own context |
| **What worked:** the resident integrator example caught a duplicate for $0.20 (examples/resident-integrator) | the role fits a resident: low rate, high judgement | kept, and its memory of "what is canonical" (held in its head in the example's handoff note) moved into the registry |

## 1. The boundary and the work

### 1.1 The boundary

| Endogenous (moved by the factory's loops) | Exogenous (no factory valve controls them) | Excluded (and why) |
|---|---|---|
| asks open and their age; changes in flight, blocked, ready; solutions registered and contested; test expectations changed; regressions open (CI/CD's); the owner's open decisions; the day's AI spend; workspaces in use | what the owner asks and when; the owner's attention; the AI provider's limits and outages; Docker; other load on the Mac; flaky luck | the owner's own work model (private); conversations' content beyond this project (only this project's own sessions are read, into the factory's own `ERGOSTAT_HOME`, never into git); quality as the owner judges it in use (seen only through their messages and regressions) |

The owner's asks are the disturbance that drives everything (invariant 7). Their arrival rate is measured, never
assumed.

### 1.2 The work, as items

Ergostat ships no unit of work (invariant 1). These projections are the factory's own, declared in its model.

| Projection | States | What it is |
|---|---|---|
| `ask` | `received` → `shaping` → `building` → `previewed` → `landed` → `live`; exits `duplicate`, `dropped`, `waiting-owner` | what the owner asked, in their words (its `done_when`), and the changes it was shaped into |
| `change` | `planned` → `building` → `ready` → `landing` → `landed`; exits `blocked`, `sent-back`, `rejected`, `reverted` | one landable change: one builder, one branch, one worktree |
| `solution` | `active`, `contested`, `superseded` | one canonical way of doing one thing in the code: what it does, where it lives, its entry point, who decided it |
| `expectation` | `changed` → `agreed` / `refused` | one test expectation a change weakens or alters (an assertion, a skip, a deletion, a raised bound) |

Built-in projections carry the rest: `ergostat.message` (the owner's words, routed), `ergostat.decision` and
`ergostat.correction` (what the owner decided and corrected), `ergostat.verdict` (done as meant), `ergostat.claim`,
`ergostat.run`, `session`, `ergostat.resident`, `ergostat.workspace`. The CI/CD proposal owns `run`, `test`,
`regression` and `release`.

### 1.3 The flows

```
owner's message ──► asks received ──acknowledged──► asks shaping ──shaped (≤3 changes)──► changes planned
                                     │                                                       │ builder takes (pool, areas)
                                     ├──duplicate of solution/X──► (closed, said)            ▼
                                     └──needs the owner──► waiting-owner              changes building ──blocked──► back to shaping
                                                                                             │ claims ready (checked)
                                                                                             ▼
                                                     intent judge ◄── changes ready ──land (CI/CD valve)──► changes landed
                                                                                             │                 │
                                                                    regressions (CI/CD) ◄────┘                 ▼
                                                                                                 ask landed ──instance switched──► ask live
builder's preview ──► ask previewed (first visible)
```

Every arrow is an event in the record (`ask.received`, `ask.shaped`, `change.planned`, `change.blocked`,
`change.ready`, `change.landed`, `ask.previewed`, `ask.live`, `solution.registered`, `expectation.changed`, ...).
Nothing is a timer reading.

## 2. Stocks and goals, on aggregates

Every stock is a count or an age across many items (MODELLING-WELL.md, *Aggregate, not per object*). No goal is
about one ask or one change.

### 2.1 Stocks

| Stock | Unit | Counted from | Why it is a stock |
|---|---|---|---|
| `asks-open` | asks | `ask` in `received`, `shaping`, `building` | the owner's backlog. Little's law ties it to lead time |
| `ask-age` | hours | the oldest `ask` in those states (`measure: oldest`) | the owner's wait, worst case |
| `asks-unanswered` | asks | `ask` in `received` | asks the integrator has not acknowledged: the owner's "is anyone on it?" |
| `changes-in-flight` | changes | `change` in `planned`, `building`, `ready`, `landing` | WIP. The old queue's failure was this stock with no limit |
| `changes-blocked` | changes | `change` in `blocked` | the dependency pile-up's early sign |
| `solutions-contested` | solutions | `solution` in `contested` | two active solutions for one purpose: the owner's top concern |
| `expectations-unagreed` | expectations | `expectation` in `changed` | tests weakened with no agreement yet |
| `regressions-open` | regressions | CI/CD's `regression` | escaped defects |
| `decisions-open` | entries | the Inbox (`ergostat.inbox.waiting`, §12o) | the owner's attention, the scarcest thing |
| `ai-spend-today` | dollars | `ergostat.budget.left` (§9.9) | already modelled |

### 2.2 Goals

| Goal | Keeps | Stall | When it stays off it says |
|---|---|---|---|
| `asks-acknowledged` | `asks-unanswered` at 0, `on-delay: 5m` | | "ask/41 has waited 7m for the integrator: its last turn failed" |
| `asks-moving` | `ask-age <= 24h`, `per: item` | `{by: 1, within: 6h}` | which ask, and the step its loop stops at |
| `ask-lead` | `mean: ask.first_visible_minutes`, `over: {last: 20}`, `<= 60` | | the measured objective (§2.3) |
| `clean-landings` | `share: change.clean`, `over: {last: 30}`, `>= 0.9` | | the quality measure WIP is set by (§3.6) |
| `no-second-solutions` | `solutions-contested <= 0` | `{by: 1, within: 1d}` | which purpose has two solutions, and which changes made them |
| `tests-kept` | `expectations-unagreed <= 0` | | which test, which change |
| `few-blocked` | `changes-blocked <= 1` | `{by: 1, within: 2h}` | the integrator is not re-planning |
| `owner-attention` | `decisions-open <= 3` | | only real decisions (the Inbox rule) |
| `regressions` | CI/CD's | CI/CD's | CI/CD's |
| `ai-budget` | the day's cap, the owner's alone | | as now |

### 2.3 Why ask-to-feature time is measured, not steered

The owner's real metric is lead time: from the message to a feature they can see. It is tempting to put `adapt:` on
it and let it set WIP. That loop would be wrong. Lead time is not monotone in WIP: with too few builders, asks wait
to start; with too many, changes conflict, get sent back and wait to land. The same high lead time asks for opposite
moves, so an integral controller on it has no sign.

So the design splits it. **WIP is set by a measure with a sign**: the share of changes that land clean the first time
(`clean-landings`; more builders while it holds, fewer when it drops, as learning-systems.md §2.1 has it). **Lead
time is the objective**, shown, alarmed on (`on-delay`), and the score a later `seek:` (proposed in learning-systems.md
§1.4, not built) would climb by moving the WIP limit's setpoint. Until `seek:` exists, the owner reads lead time and
the integrator says what binds it, from the lead's parts (time to acknowledge, time shaping, time building, time
landing), each a span of the ask's object.

**"Visible"** is two moments, both measured: **first visible** (`ask.previewed`: a preview the owner can open, a
screenshot of a page or the transcript of a command, posted by the builder before landing) and **live** (`ask.live`:
every change of the ask landed and the owner's instance switched to a main that holds them). `ask-lead` holds the
first: the owner said they want to see progress, and a preview is progress (open question 2).

## 3. Controllers, by rung

### 3.1 The roles

| Role | Senses | Decides | Acts through | Agent and rung | Where it should go (invariant 5) |
|---|---|---|---|---|---|
| **Integrator** | asks, changes, the registry, decisions, the owner's chat, goals | shape, deduplicate, route, sequence, land or send back, re-engage, re-plan | `open-ask`, `shape`, `start`, `message`, `send-back`, `reject`, `land`, `register`, `agree`, `ask` | resident AI (sonnet) | shrinks as its repeated decisions become rules (§3.3, stage 4) |
| **Builder** | its change, its brief (a context recipe), its worktree, its targeted tests, messages routed to it | how to make the change | its worktree (commits); a claim; a preview; `change.blocked` | ad-hoc AI, one run per change | stays AI; narrow AI for the mechanical classes (renames, doc fixes) once they are counted |
| **Nearest solutions** | a planned change's words and paths, the registry | (none: measures) | `change.nearest` | program | stays |
| **Expectation guard** | a ready change's diff of `tests/` | (none: measures) | `expectation.changed` | program | stays |
| **Intent judge** | a ready change, its ask's `done_when`, decisions, the owner's messages | met, unmet, contradicted | `ergostat.verdict` | narrow AI (haiku), §12i | the stand-in where it suffices |
| **Pull** | changes planned, the WIP setting | (a rule) | `change.started` | rule (`type: emit`) | already at the bottom |
| **Acknowledger, previewed, live** | events | (rules) | `ask.*` | rule (`type: emit`) | already at the bottom |
| **Land** | a ready change | (the CI/CD gate's permissives) | the push | program (CI/CD's) | CI/CD's |
| **Supervisor** | the factory's model, record, the owner's chat | changes to the factory's own model | proposals on the change path | resident AI | its repeated designs become templates |
| **The owner** | the product in use, the pages, the chat | what to build, what is good | messages, decisions, corrections | person | stays at the top |

### 3.2 The integrator

It is examples/resident-integrator grown to the whole flow. What it keeps from the example: one session, turns as
runs, the batch as the state of its work, handoff, claims checked by the record, `turns-an-hour:`, a heartbeat. What
it adds:

- **Its observer is objects, not its context.** In the example, the canonical choice ("change/1 is the canonical
  fetch retry") lived in the session's head and survived only in a handoff note. Here every judgement it makes that a
  later turn needs is written as an item: a solution registered, a decision proposed, an ask's shape. A new session
  after a handoff, or another integrator, reads them through `sees:`. Its context is a cache, never the record.
- **It shapes before anything is built.** For each ask it reads the nearest solutions (§4.1), the confirmed decisions
  in the ask's scope, and the owner's words, and then does exactly one of: closes it as a duplicate (naming the
  solution, telling the owner how to use it), extends an existing solution (the change names it), plans one to three
  changes that each land alone, or asks the owner one question (the ask waits on the owner, the Inbox says why).
- **It sequences without dependency chains.** A big ask is a rolling wave: the integrator plans the first slice,
  and shapes the next only once that one has landed, so no change is ever planned on top of an unlanded one (§4.3).
- **It re-engages.** New information about a change in flight (the owner's message, a landing that touches the same
  solution, a failure on main) goes to the running builder as a message (§12h delivers to a running session), not as
  a new change.
- **It judges landing**, inside the CI/CD gate: whether a ready change still does what its ask meant given what landed
  since, whether to land it or send it back with words a builder can act on.
- **It is bounded** as every resident is (§9.3): the day's budget, `turns-an-hour:`, `gap:`, the breaker, the AI hold.
  A wake with nothing new costs nothing.

### 3.3 Rules and emit blocks: the mechanical parts

Each mechanical decision the old factory wrote as a program is a rule here, in the model:

| Decision | As |
|---|---|
| a planned change starts when the WIP limit allows | `pull`: `type: emit`, `takes:` with `pool: {now: block.clean-landings-adapt}` |
| two changes touching the same files never build at once | `takes: areas:` on the builder (§9.5) |
| an ask is acknowledged | the integrator's first `answer`; the goal `asks-acknowledged` watches it |
| an ask is first visible / live | `type: emit` on `change.previewed` / on the switch event, keyed to the ask |
| a builder that stops making progress stops spending | `stall:` on the goal it serves; the run's timeout |
| a retry after an outage | `on: {event: ..., after: 1m, backoff: {factor: 2, cap: 1h}}` |
| a stuck goal reaches the integrator | its goals, with their state and where they stop, are in every batch, and its heartbeat (`every:`) turns on them |

Stage 4 (§8) adds more: the role drafter (SPEC §10, *A replacement drafted*) keeps the integrator's runs and drafts
an event rule for any decision it makes the same way every time ("a change whose suite failed on a flake goes back
with 'rerun'").

### 3.4 The Supervisor, on the factory's own model

The Supervisor (supervisor.md) is a second resident whose work is the factory's model, not its code: the owner says
"keep two builders at most at night" or "add a loop that tells me when a solution is contested", and it proposes the
change on the change path (checked, dry-run, judged, written by `accept: all`, undoable). It never touches the code
and never acts on the world. It and the integrator never share a session: the integrator runs the factory, the
Supervisor changes how the factory runs. A change the Supervisor makes to the integrator's own block or to who
decides is refused (`improve.governs`).

### 3.5 Judges and sensors

- **Claims.** A builder's "ready" is a claim checked by the record (`check: {state: ready}`) and by the tests
  (`check: tests`, on its commit). A contradicted claim counts against its agent's trust (§12g).
- **The intent judge** (§12i) holds a ready change to its ask's `done_when` (the owner's words, verbatim), the
  confirmed decisions in scope and the owner's messages about it. `held: reopen` sends a change that does what the
  owner ruled out back to `building` with the verdict as its reason. Built; the factory only declares it.
- **Review** is a sensor, sampled, per ask (review-at-the-feature.md), its depth set by the builder's trust
  (`review:` rules, §12j). Never a gate in front of every change.

### 3.6 Cascades

1. **Quality sets WIP.** `clean-landings` (`share: change.clean`) has `adapt: {setting: builders-at-once, limits:
   [1, 6], resolution: 1, each: change.landed}`; the pull reads it as its pool. More builders while nine in ten land
   clean; fewer when they start colliding.
2. **Escapes set test breadth.** The outer loop on `regressions-open` sets how wide each change's targeted test
   selection is: CI/CD's, by reference.
3. **The owner's attention sets how much the integrator asks.** `owner-attention` (`decisions-open <= 3`) is read by
   the integrator in its batch: over it, it decides by policy what it would otherwise ask, and says so in the ask's
   history. (A setpoint it reads, not an `adapt:`: the integrator is the controller.)

Each inner loop is faster than its outer loop: the pull acts per change (minutes), the WIP setting steps per landing,
breadth moves over days.

### 3.7 The hierarchy

The integrator supervises builders; it does not cascade into them. It gives each builder a goal (the change, its
`done_when`, its budget) and sees it only through events (`change.ready`, `change.blocked`, `change.previewed`) and
its trace. That is what keeps the integrator replaceable: a person, or a program for a narrow class of asks, could
fill its role with nothing else changed (invariant 3).

## 4. Good behaviour, each a mechanism

### 4.1 No duplicate solutions

The owner: duplicated work is worse than wasted time, because two solutions confuse every later agent and features
appear and disappear. Three mechanisms, at three points.

**A registry of solutions, as objects.** `solution/<slug>` items, one per purpose: `what` (one sentence: "retry an
outward call with backoff"), `paths` (where it lives), `entry` (the function, command, panel kind or YAML key to use),
`decided_by` (an `ergostat.decision`, when the owner chose it), `changes` (the changes that made or extended it). They
are written only by the integrator's `register` valve and folded from `solution.*` events, so their history is the
record's. The Design Bible's components, the CLI's commands, SPEC's top-level keys and the confirmed decisions seed
it (a one-off pass, open question 8).

**Checked before building.** When the integrator shapes an ask, the program `nearest.py` (about 80 lines, no AI)
records `change.nearest` on each planned change: the registered solutions whose `what` shares words with the ask, or
whose `paths` the change will touch, ranked. The integrator's `start` valve refuses a change that has no recorded
`relation` to its nearest solutions: `extends solution/X`, `new: differs from X because ...`, or `replaces X` (which
needs a confirmed decision that supersedes X's). "I did not look" cannot pass.

**Checked at landing.** `nearest.py` runs again on the ready change's diff: a new public name (a function, a CLI
command, a panel kind, a YAML key) whose words match an active solution's `what`, in a change that did not say
`extends` or `replaces`, makes the solution `contested` and the change waits. Removing lines in a registered
solution's `paths` without `replaces` does the same: this is the "features disappearing" half.

`no-second-solutions` holds `solutions-contested` at 0. A contested solution is the integrator's first item in its
next batch; it resolves it by choosing one (`register`), sending the change back, or asking the owner when the two
differ in a way only the owner can weigh.

What this does not catch, said plainly: two solutions in different words for the same purpose, in files nobody
registered. The registry is as good as its upkeep. Its own measure is the duplicates found later (by review, by the
owner) that it missed: `ask` closed as `duplicate` after building began, counted.

### 4.2 Small changes fast

- **The path's cost is proportional to the change.** A change is planned by the integrator in one turn, built by one
  builder run, checked by its targeted tests and landed by the CI/CD valve. No definition file, no plan lint, no
  per-change review, no merge queue in front of it.
- **Small by construction.** The integrator plans changes a builder can finish within one run (`timeout: 1h`). A
  builder that finds it cannot stops (`change.blocked`, with what it found) instead of growing the change.
- **No queue of the integrator's own.** A turn handles every ask and change in its batch at once (the resident's
  batch, §9.3). `gap: 15s` is the least wait between turns.

### 4.3 No dependency pile-ups, and no runaway queue

- **No change waits on another change.** The `change` projection declares no `waits_on` relation, so nothing can be
  queued behind an unlanded change. A builder that needs something not yet on main records `change.blocked` and
  stops; its worktree is held (§12k). The integrator re-plans in its next turn: fold the need into this change, plan
  the need as its own change and let this one go (the worktree is cleaned), or ask the owner.
- **A rolling wave for big asks.** A big ask is shaped one slice at a time; the next slice is planned only after the
  previous has landed. Lanes (`takes: lanes: {ahead: K}`, §9.5) could later let one slice be built on top of another
  that is ready but not landed; K starts at 0.
- **Only the owner's words create asks.** Asks are opened only by the integrator's `open-ask` valve, and only from an
  `ergostat.message` the owner sent (the action cites it, as `asked:` evidence does on the Supervisor's path). The two
  exceptions are named: CI/CD's fixer, which makes a change (never an ask) from a failing test on main, and a
  regression, which reopens the ask whose change caused it.
- **What an AI notices is not work.** A builder that sees something else worth doing records it as a `noticed` item
  (the factory's own projection, by `$ERGOSTAT_CMD event --add`); it is kept, listed for the owner once a day, and becomes an ask only when the owner says so. It is not counted in any
  stock that drives the factory.
- **WIP is a limit, set by a loop** (§3.6). `changes-in-flight` cannot pass the pull's pool, whatever the integrator
  plans.
- **Blocked is watched.** `few-blocked` with `stall:` reads stuck when the integrator leaves blocked changes un-planned,
  and says so.

### 4.4 Tests are changed only with understanding

The rule: **a test's expectation changes only with the integrator's recorded agreement, and the agreement must cite
why.**

- `expectations.py` (about 60 lines, no AI) reads a ready change's diff under `tests/` and records an
  `expectation.changed` item for each: an assertion's expected value altered, a test deleted, a skip or xfail added,
  a time bound or tolerance raised, an entry added to `tests/broken_by_redesign.txt`. Adding tests and new assertions
  is not an expectation change.
- The integrator's `agree` valve moves it to `agreed` with a reason that cites the ask or decision that changed the
  behaviour ("the owner asked for JPEG only: ask/41"), or `refused`, sending the change back with "fix the code, not
  the test: the test says X because of decision Y".
- The landing gate (CI/CD's) takes `expectations-unagreed` for its change as a permissive: a change with one waits.
  (CLAUDE.md's rule "never raise a time bound to pass under load" becomes this permissive, not a sentence in a brief.)
- A fixer starts from evidence, not from the failure alone: CI/CD's `bisect:` names the commit, and the fixer's
  brief carries it and the test's history. A fix that changes the test is held to the same rule.

### 4.5 Nobody kills another's processes

- **Builders are gated sessions** (§12k): they run in the OS sandbox, which writes only in their worktree, and their
  `tools:` allow list names what they may run. `pkill`, `killall` and `kill -9 -1` are added to the deny list
  (proposed, S). The house rule "never kill a process you didn't start" becomes a refusal.
- **Only ergostat stops runs**, through leases: a run whose lease expires is killed, its whole process group, never a
  reused pid (`leases/kill.py`). The integrator has no `kill` valve. It may `send-back` a change, which ends its lease,
  and ergostat stops the run.
- **Suites are CI/CD's**, one at a time in the container, under the watchdog.
- **A sensor for the rest**: a run's trace records its process group; a process of one run killed by another is a
  `guard.tripped` (the home guard's event), counted, and held at 0. Reading who signalled whom on macOS needs more
  than the sandbox gives today; it is listed as unknown (§10).

### 4.6 Isolation

- **Each builder its own worktree** from a workspace pool (§12k): acquired under the pool's lock, fenced by its lease,
  held while its change is unfinished, cleaned when it lands, quarantined when dirty. No builder sees another's.
- **Areas** keep builders whose changes touch the same paths from running at once (`takes: areas:`, §9.5), so
  conflicts are prevented, not resolved after.
- **No push from a builder.** The sandbox has no network and refuses `git push` by name; landing is the `land` valve,
  outside the session. Never `git stash`; never `origin`.
- **The factory's record in its own home**, never `~/.ergostat` (the home guard), and every experiment on a copy.

### 4.7 A budget

- The model's `budget: {daily, max-cost}` (§9.9), which fails closed; each builder run reserves its `max-cost`.
- The integrator's `turns-an-hour:` and `gap:`; the Supervisor's lower `turns-an-hour:`.
- **Cost per ask**, measured: each run is caused by its change, each change names its ask, so an ask's cost is the
  sum of its runs'. A goal on the 90th percentile of cost per ask (proposed field, §10) tells the integrator when its
  shaping is costing too much.
- `stall:` on every goal an AI acts for: a builder or fixer that does not converge stops spending.

### 4.8 The owner sees progress in minutes

- **A first answer in minutes.** The owner's message wakes the integrator at once (`trigger: chat`); its turn answers
  with what it found (the nearest solutions, the plan, or its one question). `asks-acknowledged` alarms past 5
  minutes.
- **A preview before landing.** A builder of a page change posts a screenshot of the page on a copy of
  `examples/aws-sim` (the way DESIGNING-PAGES.md already checks pages); of a CLI change, the command and its output.
  The `preview` valve attaches it to the ask (`ask.previewed`), and the ask's page shows it.
- **Each change's trace** (§9.1): what woke its builder, what it saw, what it did, what it produced, its effect.
- **The ask's page** says where it is and, when it waits, where its loop stops (§8, *Where a goal off is stuck*).

## 5. The model, sketched

One file, `dev/v2/factory.yaml` (FACTORY.md's `dev/v2/`). Cut to what this proposal adds; the projections' event
handlers are left out (they follow examples/resident-integrator's form). `# proposed` marks what SPEC does not have.

```yaml
name: factory

agents:
  owner:          {kind: person, description: the owner, who asks and decides}
  integrator-ai:  {kind: ai, model: sonnet, description: one resident session holding the whole factory}
  builder-ai:     {kind: ai, model: sonnet, description: one session per change, in its own worktree}
  supervisor-ai:  {kind: ai, model: sonnet, description: changes the factory's own model on request}
  factory-rules:  {kind: rule, description: the factory's event rules}
  factory-programs: {kind: program, description: nearest.py, expectations.py, the collectors}

workspaces:
  code: {repo: ~/ergostat, pool: ~/ergostat-live/factory/worktrees, size: 6, branch: "change/{id}-{slug}", base: main}

contexts:
  builder:
    version: 1
    outcome: {success: [landed], failure: [rejected, reverted]}
    parts:
      - decisions: {scope: "${item.scope}", budget: 1500t}   # (a scope read from the item: to check; else per area)
      - corrections: {kind: code}
      - owner-words: {topic: "${item.ask}"}
      - item-history
      - docs: {files: [CLAUDE.md, docs/DESIGN-BIBLE.md]}

stocks:
  asks-open:          {unit: asks, sensor: {projection: ask, state: [received, shaping, building]}}
  ask-age:            {unit: hours, sensor: {projection: ask, state: [received, shaping, building], measure: oldest}}
  asks-unanswered:    {unit: asks, sensor: {projection: ask, state: received}}
  changes-in-flight:  {unit: changes, sensor: {projection: change, state: [planned, building, ready, landing]}}
  changes-blocked:    {unit: changes, sensor: {projection: change, state: blocked}}
  solutions-contested: {unit: solutions, sensor: {projection: solution, state: contested}}
  expectations-unagreed: {unit: expectations, sensor: {projection: expectation, state: changed}}

goals:
  asks-acknowledged: {stock: asks-unanswered, hold: "<= 0", on-delay: 5m}
  asks-moving:       {stock: ask-age, hold: "<= 24", per: item, stall: {by: 1, within: 6h}}
  ask-lead:
    mean: ask.first_visible_minutes     # set by the `previewed` rule from the ask's received time
    over: {last: 20}
    hold: "<= 60"
    exogenous: true                     # the objective: measured and shown, not steered (§2.3)
  clean-landings:
    share: change.clean                 # landed with no send-back, no fix after its full run
    over: {last: 30}
    hold: ">= 0.9"
    tolerance: 0.03
    driven-by: [-stock.changes-in-flight]
    adapt: {setting: builders-at-once, unit: builders, start: 2, gain: -20, limits: [1, 6], resolution: 1, each: change.landed}
  no-second-solutions: {stock: solutions-contested, hold: "<= 0", stall: {by: 1, within: 1d}}
  tests-kept:        {stock: expectations-unagreed, hold: "<= 0"}
  few-blocked:       {stock: changes-blocked, hold: "<= 1", stall: {by: 1, within: 2h}}
  owner-attention:   {query: "ergostat.inbox.waiting", hold: "<= 3"}   # the built-in measure (§12o); its query spelling to check

actions:                                    # the integrator's valves: each a one-line command, no program of its own
  open-ask:  {run: "$ERGOSTAT_CMD event --add ask.received --item {ask} --data {fields}", gate: auto,
              args: {ask: "ask/N", fields: "JSON: message (the owner's ergostat.message id), done_when (their words), scope"}}
  shape:     {run: "$ERGOSTAT_CMD event --add change.planned --item {change} --data {fields}", gate: auto,
              args: {change: "change/N", fields: "JSON: ask, title, touches (paths), relation (extends/new/replaces + solution)"}}
  register:  {run: "$ERGOSTAT_CMD event --add solution.registered --item {solution} --data {fields}", gate: auto, args: {...}}
  agree:     {run: "$ERGOSTAT_CMD event --add expectation.{verdict} --item {expectation} --data {fields}", gate: auto, args: {...}}
  message:   {run: "$ERGOSTAT_CMD message --about {change} --as integrator {text}", gate: auto, args: {...}}
  send-back: {run: "$ERGOSTAT_CMD event --add change.sent-back --item {change} --data {fields}", gate: auto, args: {...}}
  reject:    {run: "$ERGOSTAT_CMD event --add change.rejected --item {change} --data {fields}", gate: auto, args: {...}}
  land:      {run: ..., fenced: false}      # the CI/CD proposal's landing valve: its gate, its permissives, its push

blocks:
  integrator:
    type: ai
    agent: integrator-ai
    prompt: prompts/integrator.md
    resident:
      items: {projection: ask, states: [received, shaping]}
      # proposed: items from several projections, [{projection: ask, ...}, {projection: change, states: [blocked, ready]},
      #           {projection: solution, states: [contested]}, {projection: expectation, states: [changed]}]
      handoff: 150000
      gap: 15s
      turns-an-hour: 30
    on: {event: [ask.received, change.blocked, change.ready, change.nearest, solution.contested, expectation.changed], emits: []}
    every: 10m
    sees: [query, items, why, events, findings, status]   # supervisor.md §3 (built 2026-12-04; not yet in SPEC)
    actions: [open-ask, shape, register, agree, message, send-back, reject, land]
    tools: [Read, Grep, Glob]               # it reads the code to shape and deduplicate; it never edits
    affects: [goal.asks-acknowledged, goal.asks-moving, goal.no-second-solutions, goal.few-blocked]

  pull:
    type: emit
    agent: factory-rules
    takes: {projection: change, at: planned, to: [building]}
    pool: {now: block.clean-landings-adapt, most: 6}
    emit: {event: change.started, data: {ask: data.ask}}
    out: flow.changes-started

  builder:
    type: ai
    agent: builder-ai
    prompt: prompts/builder.md
    context: builder
    takes:
      projection: change
      at: building
      to: [ready, blocked]
      areas: {touches: touches, holding: [building, ready, landing], map: {code: {paths: ["*"], owner: lane}}}   # one area a path: to refine
    workspace: code
    tools: [Read, Edit, Write, Grep, Glob, "Bash(uv run python -m pytest:*)", "Bash(git add:*)", "Bash(git commit:*)"]
    actions: [preview]
    timeout: 1h
    affects: goal.clean-landings
    out: flow.changes-built

  nearest:
    type: program
    agent: factory-programs
    on: {event: [change.planned, change.ready], emits: [change.nearest, solution.contested]}
    run: python3 dev/v2/bin/nearest.py

  expectations:
    type: program
    agent: factory-programs
    on: {event: change.ready, emits: [expectation.changed]}
    run: python3 dev/v2/bin/expectations.py

  previewed:
    type: emit
    agent: factory-rules
    on: {event: change.previewed}
    emit: {event: ask.previewed, item: data.ask, data: {first_visible_minutes: data.minutes_since_ask}}

  intent-judge:
    type: judge
    judge: intent
    every: 30s
    projections: {change: {at: ready, accepted: landed, repo: ~/ergostat, base: main, reopen-to: building}}
    model: haiku
    held: reopen

  supervisor:
    type: ai
    agent: supervisor-ai
    prompt: prompts/supervisor.md
    resident: {handoff: 120000, gap: 20s, turns-an-hour: 12}
    sees: all
    actions: []

budget: {daily: 20, max-cost: 2}
```

Checked against SPEC by reading, not yet by `ergostat check`: the stock, goal, `adapt`, `type: emit`, `takes:`
(`areas`, `pool`), `workspace`, `context`, `resident`, `judge: intent`, the action and budget keys are SPEC's.
`sees:` is built (supervisor.md §12) but not yet in SPEC. A resident's `items:` over several projections is
proposed. The areas map above is a placeholder: one area per top-level folder is the likely first form.

## 6. The programs, all of them

| Program | Lines (target) | What it does | Replaces |
|---|---|---|---|
| `nearest.py` | 80 | ranks registered solutions by shared words and paths; on a ready diff, finds new public names and removals in a solution's paths | the librarian, knowledge sync, the "related gaps" in briefs |
| `expectations.py` | 60 | classifies a diff under `tests/` into expectation changes | nothing: this was a sentence in a brief |
| `collect_git.py` | 60 | commits reaching `github/main`, with branch and paths, as events (FACTORY.md §3.1) | part of `landing.py`, `onmain.py` |
| `collect_transcripts.py` | 120 | stages 0 to 2 only: the coordinator's own Claude Code transcripts as `ask.*` and `change.*` events; retired when the integrator runs | nothing: today the coordinator's decisions are in no record |
| `preview.py` | 50 | a page's screenshot on a copy of aws-sim, or a command's output, attached to the ask | nothing |
| the valves | 0 | each is one `$ERGOSTAT_CMD` line in YAML | `request.py`, `implement.py`'s bookkeeping, `queue.py` |
| landing | CI/CD's | | `queue.py`, `landing.py`, `batches.py`, `stack.py`, `verify.py`, `halves.py` |

About 370 lines of program plus CI/CD's, and one model file, against `dev/bin/`'s 16,409 lines and `dev/model/`'s
3,180. Everything else is ergostat: the resident, the triggers, the leases, the pools, the workspaces, the sandbox,
the judges, the claims, the budget, the change path.

## 7. What the owner sees

Every page is a dashboard of existing panel kinds, built from a story and an approved mockup (CLAUDE.md, *The page*).
These are the stories to write; no page here is designed.

| Story (to write) | What it answers | Built from |
|---|---|---|
| *Is the factory working?* | the goals above, met, correcting or stuck, and where each stuck loop stops; asks open, their age, WIP against its limit, lead time | the goals page and goal page as they are (§8's *Where a goal off is stuck*), model queries on the stocks |
| *Where is my ask?* | an ask's lifecycle, its changes, each change's trace and builder session, its preview, its cost, what it waits on | the item page (story 07, an item as a node), traces (story 14) |
| *Talk to the integrator* | the chat, its queue, its last handoff, its asks to the owner | story 13, as built |
| *What exists?* | the registry: each solution, its entry point, the changes that made it, the contested ones | an item list of `solution` |
| *What changed in the tests?* | expectations changed this week, agreed or refused, each with why | an item list of `expectation` |
| *Evidence for a manager* | per week: asks delivered, median and 90th percentile lead time, regressions escaped, duplicates prevented and missed, cost per ask, roles moved down the ladder | model queries over the week; one dashboard |

## 8. Starting small: observe, then hand over

The owner warned that this is harder than it looks. The plan's first stage is useful within a day, changes nothing
in how the factory works, and is testable on replays.

### Stage 0: this week's factory, replayed (a day)

- **What.** `collect_git.py` and `collect_transcripts.py` turn this week's real factory (this project's Claude Code
  sessions since 26 November, and `git log github/main`: about 800 commits) into one JSONL recording of `ask.*` and
  `change.*` events with their own times. A model with the projections and stocks of §2 and **no blocks** replays it
  (`ergostat run --replay`, DEVELOPMENT.md *Replaying a recording*), in its own `ERGOSTAT_HOME`, on a copy.
- **Useful when.** The owner sees, on the existing goal and item pages, this week's ask-to-feature time, WIP over
  time, how often the coordinator re-engaged an agent, and every duplicate the coordinator caught by hand. That is the
  baseline every later stage is judged against.
- **Tested by.** A truth file (`dev/v2/truth.yaml`, never loaded): twenty asks labelled by hand with their message,
  their changes and the commit that made each visible. The collector is scored on it (asks found, changes linked,
  lead times within 5 minutes).
- **Risk.** An ask in a conversation is fuzzy: the owner's messages mix asks, corrections and questions. The first
  collector marks every owner message as a candidate and links changes to the message that preceded their spawn; the
  truth file says how wrong that is.

### Stage 1: sensors beside the coordinator (two days)

- **What.** The collectors tail live. `nearest.py` and `expectations.py` run on every change the coordinator's agents
  push, as sensors with no valve. The registry is seeded.
- **Works when.** Over a week, they flag the duplicates and test edits the coordinator caught, and any it missed are
  found later. Their false alarms are counted.

### Stage 2: the integrator in shadow (a week)

- **What.** The resident integrator runs on the same asks and changes, live, with its valves in shadow: each turn's
  actions are recorded as would-be (`ERGOSTAT_LADDER_WOULD`, as a shadow run's are) and compared with what the
  coordinator did. Bounded at $5 a day.
- **Works when.** It agrees with the coordinator on 4 in 5 of its dedupe, route and send-back decisions over 30
  decisions, and where they differ, the truth file or the owner says it was no worse.
- **Needs.** Shadowing an incumbent that is outside ergostat (the coordinator session), proposed, M (§10).

### Stage 3: hand over, one controller at a time (two weeks)

In this order, each with the stage-0 comparison (lead time, duplicates, clean landings) before and after:

1. **Starting builders** (`pull`, `builder`, the pool and areas). The coordinator still shapes.
2. **Re-engaging** (`message`).
3. **Landing judgement** (`land`, with CI/CD's gate) and test agreements (`agree`).
4. **Shaping and deduplicating** (`open-ask`, `shape`, `register`). The coordinator session becomes the owner's chat
   with the integrator.

### Stage 4: rules move down, cascades on (weeks)

The role drafter on the integrator's kept runs; `clean-landings`' `adapt:` switched from shown to acting; CI/CD's
escape cascade; `noticed` lists. **Works when** the integrator's turns per ask fall while lead time and clean landings
hold.

### Stage 5: a big ask, on purpose

The owner gives one large ask (a page design, a new goal type) and the factory runs it as a rolling wave, end to
end. This answers the owner's open question, whether it can do big changes, with a measurement instead of a hope:
slices landed, lead time per slice, re-plans, duplicates, cost.

## 9. What is hard, said plainly

- **Asks are fuzzy.** The owner's messages mix asks, corrections, questions and approvals. The integrator decides
  what is an ask; it will be wrong sometimes, and the owner's correction is the only signal.
- **Duplicates in meaning.** The registry catches what it holds. Two solutions in different words, in files nobody
  registered, pass. Its upkeep is the integrator's, and that is real work.
- **The integrator's context.** Holding the whole picture over hundreds of changes is the thing that worked this week
  and the thing most likely to degrade with handoffs. Objects instead of memory is the mitigation, not a proof.
- **Big asks without dependency chains.** A rolling wave adds a landing between slices. That is slower per slice and
  it is the price of never queueing behind unlanded work. Whether it is too slow is stage 5's question.
- **Comparing two AIs.** In stage 2 the coordinator is an AI too. Disagreement is not error; only the truth file and
  the owner's corrections say who was right.
- **Slow evidence.** The factory makes tens of decisions a day. Each stage's comparison needs a week, not an hour.
- **Lead time depends on things outside.** "Live" needs the owner's instance switched; a preview needs a copy of
  aws-sim to render. Both can fail for reasons no builder controls.
- **Merge-then-test with parallel builders still makes main red.** CI/CD's loops hold it; this proposal assumes they
  do.

## 10. What ergostat lacks, with sizes

S is under a day, M a few days, L a week or more.

| Lacks | Size | Needed by | Note |
|---|---|---|---|
| A collector of an outside Claude Code session (this project's transcripts) into domain events | M | stage 0 | the transcript reader exists for sessions ergostat starts; this reads one it did not, read-only |
| A git collector (commits reaching a branch, with branch and paths) | S | stage 0 | FACTORY.md phase 1 |
| Shadowing an incumbent outside ergostat: a resident's would-be actions compared with an external controller's recorded ones | M | stage 2 | `moving:` shadows a block by a block; here the incumbent is an observed loop |
| A resident's `items:` over several projections | S | stage 3 | until then, its items are asks, and changes wake it by `on:` |
| A resident's batch carrying what became of its valves since its last turn | S | stage 3 | supervisor.md open question 9 |
| `pkill`, `killall`, `kill -9 -1` in the gated session's deny list | S | stage 3 | confining signals to one's own children needs the OS sandbox's support: unknown |
| Cost per ask: a run's cost rolled up to its change's ask | M | stage 3 | runs carry their item; a fold to the parent ask is the missing step |
| A preview valve (a screenshot of a page on a copy of aws-sim) | M | stage 3 | the procedure exists in DESIGNING-PAGES.md, by hand |
| `seek:` (extremum seeking) to move the WIP limit on lead time | M | stage 4 | learning-systems.md §1.4 |
| Block-to-block messages | M | not needed | `ergostat message --as integrator` from a valve does it today |
| The registry, `nearest.py`, `expectations.py` | S each | stages 1 to 3 | the factory's own model and programs, no core change |
| The landing gate's permissive on `expectations-unagreed` | S | stage 3 | in the CI/CD proposal's gate |

Nothing here needs a new block type, a new panel kind or a new page.

## 11. Open questions, each with a recommendation

| # | Question | Recommendation |
|---|---|---|
| 1 | Who may create work? | Only the owner's words, through the integrator. Two named exceptions: CI/CD's fixer (a change from a failing test on main) and a regression reopening its ask. Everything an AI notices waits on a list the owner reads once a day |
| 2 | What counts as "visible"? | A preview the owner can open counts as first visible, and is what `ask-lead` holds. "Live" (landed and switched) is measured beside it |
| 3 | May a test expectation ever change without the integrator? | No. The agreement is a policy answer, not the owner's approval (no approvals), recorded with its reason; the owner sees the week's list |
| 4 | One integrator, or one per area? | One, until its turns wait or its handoffs pass a few an hour (both measured); then one per system under a parent, never one per phase (that is the old queue of types) |
| 5 | Do builders push, as this week's agents do? | No. A builder ends at `ready`; `land` is a valve (invariant 2). Merge-then-test is kept: the valve lands on targeted tests and the full suite runs after (CI/CD) |
| 6 | Which model for the integrator? | sonnet. When a big ask needs deeper shaping, it asks the owner rather than escalating models by itself; revisit after stage 5 |
| 7 | Where does the model live, and the old factory? | `dev/v2/` beside `dev/` (FACTORY.md's question 2). Freeze `dev/`; retire each part when its replacement has run a week |
| 8 | How is the registry seeded? | From what is already declared (the Design Bible's components, the CLI's commands, SPEC's top-level keys, the confirmed decisions), by one integrator pass; the owner corrects by message, never approves |
| 9 | How does this relate to FACTORY.md? | It extends it: FACTORY.md's main-health loops (now CI/CD's), its boundary, its handover pattern and its modelling plan stand. This proposal replaces its "coordinator" row with the integrator and adds the flow from ask to feature |
| 10 | Is reading the coordinator's transcripts inside the boundary? | Yes, this project's only, into the factory's own home, never into git, and only until the integrator runs (stage 3), when the record holds the decisions directly |
