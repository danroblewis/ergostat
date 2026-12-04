# Designing a loop step by step

*Proposal, 2026-12-04. Status: **to be built as a prototype ahead of approval, at the owner's instruction of
2026-12-04; the owner decides.** The Design Bible additions it needs are written apart, in
[docs/bible/proposals/loop-design.md](../bible/proposals/loop-design.md) (no new component and no new shape: one
answer property, one action set, one query binding).*

The owner's words, condensed: the symbols in the block diagrams (the relay with its band, the integrator, the
saturation) mean something to control engineers, who compose the functions in their heads, as a programmer composes
Big-O. What is missing is a way to **experience designing** a control system: start from the canonical loop, see what
it does, decide whether that is good enough, and if not tune it or add one thing at a time, watching the plots change
with each addition. The same for an existing loop: reduce it to its most primitive form, then expand it one step at a
time. And the same for an AI agent: its design steps recorded, judged and replayable, like a person's.
*"I want to be able to see the behaviour of the control system, step by step, iteratively, as things are added to
it."*

This proposal settles what a design is, what is simulated and against what, how a step is made (on the page, in YAML,
by the CLI, by an AI through MCP), how an existing loop is reduced and expanded, what the page shows, and how one
implementation agent builds the whole prototype today (about 4 hours), with an example the owner can run tonight.

---

## 1. What the owner does tonight

```sh
cp -R examples/loop-design /tmp/ld && cd /tmp/ld
victoria-metrics -storageDataPath=/tmp/ld-vm -httpListenAddr=127.0.0.1:18432 &
export ERGOSTAT_HOME=/tmp/ld-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18432
ergostat design new tonight --goal queue-short        # the canonical loop for this goal: 4 parts
ergostat run --foreground --port 18791                  # then open http://127.0.0.1:18791/loop-designs/tonight
```

On the page, from top to bottom:

1. **The loop as a block diagram** (the Blocks view's row, as on a goal's page): r → Σ → *K*ₚ → reviewer → Σ ← d →
   1/s → y, the sensor on the way back. Four parts: a controller, a valve, a process (the queue, a stock), a sensor.
2. **What it does** (a response chart): over a 12-hour *bench* (a fixed test, section 4) the setpoint r, the queue y,
   the error e and what the controller commands u, one under the other on one time axis. The bench steps the
   setpoint down at 3 h (can it follow?) and doubles the arrivals at 6 h (can it hold?). The step before this one is
   drawn dashed beside it.
3. **How good that is**, in a table of plain numbers: *missed 85% of the time; settles 2 items above its ceiling;
   never swings.* With the step before beside each.
4. **What you could do next**: a table of moves, each already simulated, with what it would change: *"Raise the gain
   from 2 to 4: missed 85% → 45%, offset 2 → 1"*, *"Add integral action: the offset goes; it may overshoot"*, *"The
   reviewers take 15 minutes to start (a dead time): the truth is harder; see what it does"*. Each with a **Make this
   step** button.
5. **The steps so far**: who made each (the owner, an AI agent, ergostat's own program designer), its rung, what it
   changed, and whether it made things better, worse or mixed. Clicking a step shows the loop and the plots as they
   were then. Under it, one small chart per step (small multiples): the queue at each step, side by side, so the
   whole story reads at a glance.
6. **The design as YAML**, as it is at the chosen step: ordinary model YAML, the same keys the model uses.

A click on a block in the diagram narrows *What you could do next* to that block's moves (tune it, remove it, put
a limit after it, smooth what it reads). That is adding and removing parts in the block diagram, in the prototype.

When the owner likes it: `ergostat design adopt tonight` offers its blocks to the model as an ordinary model change
(section 10). Until then nothing in the model or the world changes: a design is simulation only.

---

## 2. The words

| Word | Means | Example |
|---|---|---|
| **design** | One loop being designed: a goal, the parts that serve it, and the bench it is tested on. An object (a projection's item, `ergostat.loop-design/NAME`), with a page and a history | `tonight`, designing the loop of goal `queue-short` |
| **step** | One change to the design, numbered from 0: who made it, their rung, what it changed, the design after it, and how the bench judged it | step 3: "raised desk's gain from 2 to 4", by the owner (person) |
| **move** | A kind of step, from a fixed catalogue (section 5): tune, add integral action, add a limit, add an outer loop, remove a part, ... A free edit of the YAML is a move too (`edit`) | `add-integral desk` |
| **bench** | The fixed test every step is simulated on: how long, where the stocks start, when the setpoint steps, when the disturbance steps | 12 h; setpoint 10 → 6 at 3 h; arrivals ×2 from 6 h to 9 h |
| **scores** | What the bench measures, each in plain words: missed, offset, overshoot, settles in, peak, recovers in, swings, effort | "missed 21% of the bench; settles 1 item above" |
| **verdict** | A step's scores against the step before: better, worse, mixed or the same, saying what moved | "mixed: the offset went from 2 to 0, but it now overshoots by 30%" |
| **reduce** | Strip a loop to its primitive form: controller, valve, process, sensor | the backlog loop's limit and delay taken out |
| **expand** | Put back, one step at a time, what a reduction took out, so each one's effect is seen | step 2 puts the delay back: the loop starts to swing |

A design is never an agent and never acts: it is a drawing with a simulator. Its parts are the model's own roles
(sensor, controller, valve), filled by the model's own agents with their rungs.

---

## 3. What exists, and what this reuses

| Existing | What it already does | Used here for |
|---|---|---|
| `ergostat/spec/` compiler (`spec.read`, `compile.py`) | reads model YAML, checks it | a design's YAML is ordinary model YAML, compiled by the same code: every step is checked as `ergostat check` checks the model (a step that does not compile is refused) |
| `ergostat/spec/blocks.py` (`make`, `order`, the built-in classes) | the built-ins the engine runs: `proportional`, `integral`, `limit`, `delay`, `onoff`, `expr`, `select`, `lookup`, `filter`, ... | the controller's parts in the simulation: **the same classes the engine runs**, so what is designed is what would run |
| `ergostat/numbers/closedloop.py` `Shadow` | the engine's own goal and built-in passes on a shadow state | each controller pass in the simulation (goals' errors, built-ins in their order, cascades' setpoints) |
| `ergostat/numbers/simulate.py` `plan`, `_Stepper` | the equations and stocks, stepped as the replay steps them (substeps, delays' hidden stocks) | the process: the design's stocks, flows and equations integrated between controller passes |
| `ergostat/numbers/blockmodels.py` `BlockModel` (form `equation`) | a machine block's flow: its equation while commanded | a valve whose flow has an `equation:`; otherwise the ideal valve of section 4.2 |
| `ergostat/control/lti.py` (`margins`, `closed_step`, `process_step`) | step responses, Bode, margins of a linear loop | the linear check of a design when it is linear (section 4.5) |
| `ergostat/spec/ir.py` `Spec.loop()`, `ergostat/modelquery/control.py` `loop_row` | a goal's loop: controllers, the blocks between, actuators, valve, disturbances, others; the row the Blocks view draws | reducing an existing loop (section 6); the design's diagram (unchanged) |
| `ergostat/marks.py` | the mark in each block (*K*ₚ, the integrator, the relay, saturation) | unchanged: a design's blocks get their marks for free |
| `ergostat/spec/trying.py` `scratch` | a project with a draft in it, with a record of its own, for the page's model queries (`draft:`) | the pattern for the `design:` binding (a scratch project holding the design at a step) |
| built-in projections (`ir.py` `steptest_kind`, registered in `compile.py`) | ergostat's own objects folded from its events | `ergostat.loop-design`, the design object |
| `ergostat/numbers/modelwrite.py`, `ergostat.model-change` | writes to the model, checked, recorded, undoable | adopting a design (section 10) |
| `ergostat/mcp.py` `TOOLS` | the AI's surface | `design_*` tools (section 7) |
| Design Bible components: C10 Blocks diagram (`layout: row`), C3 Time chart (`mode: response`, `series` dash, `marks`), C1 Table (`answer:`), C8 Document, C9 Dynamics; behaviours B2 (set a variable), B9 (repeat by) | the goal page's loop and response | the whole page (section 8): configuration, no new component |

`ergostat simulate` (cli/numbers.py `cmd_simulate`) runs the *model* ahead from the record. A design has no record:
it is simulated on its bench from its declared start. The two stay apart: `simulate` answers "what will happen to
my work", the bench answers "how does this loop behave".

---

## 4. The simulation

### 4.1 What is simulated

The design's own model, with nothing taken from a record:

- **The process**: the design's stocks (from their `initial:`), flows and auxiliaries with their equations, stepped by
  `simulate._Stepper` (the replay's arithmetic). A flow with neither an equation nor a valve is an **input** whose
  rate the bench gives (a disturbance, invariant 7: no valve moves it).
- **The sensor**: the goal reads its part every `every` of the bench (default 5 minutes: the sensor's period). A goal
  on an auxiliary with a `SMOOTH(...)` equation is a sensor with a lag (Sterman's perceived level): the
  `smooth-measurement` move writes one.
- **The controller**: at each sensor reading, one `Shadow.step(t)`: every goal's error and status, then every
  built-in block in order (the engine's own `_builtins`), cascades included (an `integral` whose `out:` is a goal
  moves that goal's setpoint). Time is in seconds for the blocks, as the engine keeps it; rates are per hour.
- **The valve** (4.2): the machine block that moves the goal's flow.

### 4.2 The valve in a design

In ergostat a built-in block cannot move a flow: it commands a machine block that does (`check` says so:
*"a built-in block computes a signal; it cannot move a flow"*). So every design has a machine block as its valve
(`type: program`, or the model's own AI or person block when reduced from the model), and the simulation needs to
know what it does with its command. In order:

1. **Its flow has an `equation:`**: the flow runs at its equation while the command is on (not 0), else 0
   (`BlockModel` form `equation`, reused). Example: `served: {from: queue, equation: "MIN(stock.reviewers *
   per-reviewer, stock.queue / 0.25)"}` commanded by an `onoff`.
2. **Otherwise it is an ideal valve**: the flow's rate is the command's value, per hour (a `proportional`'s
   `gain × |error|` is items an hour), never below 0 for a one-way flow, never draining more than the stock holds.
   The run's notes say *"reviewer: an ideal valve, it moves at once what it is told"*.

What a real valve adds (it takes time to start, it has a most it can do, it cannot change fast) is added as steps of
the *reality* kind (section 5): a `delay`, a `limit`, a `limit` with `rate:`. This is how a control engineer works:
start with the ideal valve, then put in the valve's truth and see what the controller must cope with.

### 4.3 The bench

Every step of a design is simulated on the same bench, so steps compare. Written in the design file (section 5.1)
or, when left out, the default:

| Time | What happens | What it tests |
|---|---|---|
| 0 | stocks at their `initial:`; each input at its declared `rate:` (else 1 an hour) | how it starts |
| 1/4 of the length (3 h of 12) | the goal's setpoint steps to 60% of itself (10 → 6) | **setpoint tracking**: can it follow a new setpoint? |
| 1/2 (6 h) | each input's rate doubles (4 → 8 an hour) | **disturbance rejection**: can it hold against a load? |
| 3/4 (9 h) | the inputs back to their rate | recovery |
| the length (12 h) | end | |

A deterministic bench by default; `noise:` adds a seeded random part to an input, so a filter's value can be seen.

The plots, each on one time axis that reads 0 h to 12 h (elapsed bench time, never a clock time):

- **the response** (C3 `mode: response`): r with the goal's band shaded, y; then e = r − y; then u (the controller's
  command) with the valve's flow. This one chart holds the step response (at 3 h), setpoint tracking (3 h to 6 h)
  and disturbance rejection (6 h to 12 h), each moment marked with its words ("setpoint 10 → 6", "arrivals ×2").
- **before and after**: the same chart for the step before, dashed, under this step's solid line (ink both;
  invariant 13: told apart by dash, never by hue).
- **the stock over time**: the Dynamics drawing of the design with each stock's level over the bench under it
  (C9 `spark: level`).
- **every step at once**: one small response chart per step (y and r only), in step order (B9 repeat by the steps).

### 4.4 Scores and the verdict

Each score is a number and a sentence the page and the CLI say the same way:

| Score | How it is measured | Said |
|---|---|---|
| `missed` | share of the bench the goal is missed (outside its setpoint and tolerance, as the engine judges it) | "missed 21% of the bench" |
| `offset` | the error just before each step of the bench and at its end, the largest: where it settles | "settles 2 items above its ceiling" |
| `overshoot` | after the setpoint step: how far past the new setpoint, as a share of the step | "overshoots by 30%" |
| `settles in` | after the setpoint step: until it is within tolerance for good (never: "does not settle") | "settles in 40 m" |
| `peak` | after the disturbance step: the furthest past the setpoint | "peaks 3 items past" |
| `recovers in` | after the disturbance step: until within tolerance for good | "recovers in 1 h 10 m" |
| `swings` | sign changes of e − its mean after a step, past the tolerance, 4 or more; growing if each swing is larger | "keeps swinging (6 times, growing)" |
| `effort` | total movement of u over the bench (Σ \|Δu\|), and the share of time a `limit` held it at its most | "at its limit 30% of the time" |
| `valid` | no value ran away (past 10¹²) and no equation failed | "ran away at 7 h" |

The **verdict** compares a step with the one before: *better* when one or more scores are better by more than a
twentieth and none worse by as much; *worse* the other way; *mixed* when some of each (named); *the same*
otherwise. "Better" per score is fixed: less is better for every score but `valid`. A step is never refused for
being worse: a design is exploration, and a worse step is a lesson the record keeps.

One number for ordering candidates (the program designer, section 7.3, and the order of *What you could do next*):
the **cost** = missed + offset/tolerance × 0.1 + (overshoot + swings/10) × 0.1 + effort share at limit × 0.05, and
infinite when not valid. It orders; it is never shown as a grade.

### 4.5 The linear check (when the loop is linear)

When the design reduces to a stock (an integrator) with at most a `delay` before its valve, an ideal valve, and a
`proportional` (with or without an `integral` summed into it), it is the textbook loop *K* e^(−θs)/s with P or PI,
and `control/lti.py` says its **gain margin** and **phase margin** (`lti.margins`) and the gain where it would start
to swing. Said in words beside the scores: *"gain margin 1.6: it would start to swing at a gain of about 6.3"*.
Otherwise: *"not linear (a relay, a limit that is reached): judged by the bench alone"*. Optional in the build plan
(stage 6).

---

## 5. A design, written

### 5.1 The design file

A design at any step is **ordinary model YAML** (the keys the model uses, checked by the same compiler) plus one key
of its own, `bench:`, taken off before compiling. The record holds every step's YAML (section 6); ergostat also
writes the current step to `loop-designs/NAME.yaml` in the project, so the owner can read and edit it in their editor.

The canonical starting design for a ceiling on a stock, as `ergostat design new tonight --goal queue-short` writes it
for the example (section 12):

```yaml
# loop-designs/tonight.yaml: step 0, the canonical loop (controller, valve, process, sensor)
name: tonight
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}      # the process: a stock integrates its flows (1/s)
flows:
  arrivals: {to: queue, rate: 4}                                   # the disturbance d: no valve moves it
  served: {from: queue}                                            # the valve's flow
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}         # r: what the loop keeps
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer}   # the controller: Kp
  reviewer: {type: program, run: "true", out: flow.served,
             description: "the valve: an ideal reviewer, it reviews at the rate it is told"}
bench:
  length: 12h
  every: 5m                    # the sensor's period: the controller is passed once a reading
  setpoint: {queue-short: [[0, 10], [3h, 6]]}
  inputs: {arrivals: [[0, 4], [6h, 8], [9h, 4]]}
```

`bench:` keys: `length` (a duration), `every` (a duration), `setpoint` (goal → `[[at, value], ...]`), `inputs` (flow
→ `[[at, rate an hour], ...]`), `noise` (`{FLOW: share, seed: N}`). Any left out takes the default of 4.3.

The model this was made from was checked with `ergostat check` while writing this proposal (the example's model,
section 12, compiles with these keys).

### 5.2 The moves

A fixed catalogue, each a function that takes the design and returns the design after (YAML in, YAML out), with its
words. Two kinds, said apart on the page:

- **design** moves are choices: what the designer could build.
- **reality** moves put in a truth of the world the design must cope with (a dead time, a most the valve can do,
  noise). They do not make the loop better; they make the test truer. A designer adds them early.

| Move | Kind | What it writes (YAML) | When a designer reaches for it |
|---|---|---|---|
| `tune BLOCK.KEY=V` | design | changes one key of one block (`gain`, `max`, `min`, `until`, `delay`, `limits`, `leak`, `alpha`, `rate`) | always first: the cheapest change. Candidates offered: × 2, ÷ 2, × 1.5, ÷ 1.5 of each number |
| `add-integral BLOCK` | design | a setting stock `BLOCK-base` and its two-way flow `BLOCK-base-moves`; an `integral` on the same goal (`out: flow.BLOCK-base-moves`, `leak: 0.1`, `base: 0`, its gain's sign from the valve's direction); an `expr` Σ (`in: {p: block.BLOCK, i: stock.BLOCK-base}`, `expr: "p + i"`) put between BLOCK and what it commanded | P leaves an offset under a steady load (y = r + d/*K*ₚ); integral action removes it |
| `add-limit BLOCK max=N` | reality | a `limit` (`in: block.BLOCK`, `max: N`) between BLOCK and what it commands | the valve has a most it can do: 3 reviewers × 3 an hour = 9 |
| `add-rate-limit BLOCK rate=N` | reality | a `limit` with `rate: N` (most change an hour) | the valve cannot change fast (hiring) |
| `add-delay BLOCK delay=D` | reality | a `delay` (`delay: D`) between BLOCK and what it commands | the action takes time to start: a dead time, the classic cause of swinging |
| `smooth-measurement T` | design or reality | an auxiliary `GOALPART-seen` with `equation: "SMOOTH(stock.X, T)"` and `driven-by: [+stock.X]`; the goal moved onto it | a noisy reading (design), or a sensor that is late (reality) |
| `add-feedforward FLOW gain=K` | design | an `expr` Σ adding `K × flow.FLOW` (the disturbance, measured) to the command | act on the arrivals before the queue grows: two sensors mixed with a summer |
| `use-onoff until=V capacity=C` | design | replaces the controller with an `onoff` (`until:` its release point: the relay with hysteresis) and an `expr` `a * C` | the simplest controller: on above the ceiling, off once back under `until` |
| `add-outer-loop GOAL-SPEC` | design | a new goal (on an auxiliary or another stock, e.g. `wait-short: {auxiliary: wait, hold: "<= 2"}` with the auxiliary's equation) and an `integral` whose `out:` is the inner goal (a cascade: the outer loop moves the inner loop's setpoint) | a second loop over this one: keep the wait short by moving the queue's ceiling |
| `add-inner-loop` | design | the valve wrapped in its own loop: a goal on the valve's flow (`flow: served, hold: ">= ..."`), the controller now setting that goal (`out: goal.served-rate`), an `integral` on it moving a setting the valve's flow equation reads | a part with its own loop (hierarchical control). Stage 6, optional |
| `remove BLOCK` | design | the block taken out; what it read now goes to what it commanded (a chain closes up); a setting stock it alone used goes with it | undo a part's effect, or reduce |
| `connect A B` / `disconnect A B` | design | `out:` and `in:` changed | free wiring, from the CLI and YAML (not offered as page buttons in the prototype) |
| `reduce` | design | everything but the goal's controller, valve, process stock with its flows, and sensor taken out, in one step | the primitive form of any design (section 6) |
| `expand` | design | the next part a reduction took out, put back | section 6 |
| `edit` | design | the whole design replaced by the file's YAML (`loop-designs/NAME.yaml` as edited, or `--file`) | anything the catalogue does not do |
| `back-to N` | design | the design as it was at step N, as a new step (nothing is deleted) | undo, kept in the record |

Every move is checked: the YAML after it compiles with no error (warnings allowed and listed), else the move is
refused with the compiler's words and nothing is recorded. Names a move adds never collide (`desk-i`, `desk-i-2`).

---

## 6. The design as an object, and its history

### 6.1 The projection

A built-in projection `ergostat.loop-design` (spec/ir.py `loop_design_kind`, registered in spec/compile.py as
`steptest_kind` is), one item a design, `ergostat.loop-design/NAME`, folded from its events. Only ergostat writes
them (`sealed`), on behalf of whoever made the step.

| Event | Data | Moves the item to |
|---|---|---|
| `design.started` | `goal`, `from` (`canonical` or `model`: reduced from the model's goal), `bench`, `yaml` (step 0), `scores`, `by`, `rung` | `designing` |
| `design.stepped` | `n`, `move` (`{op, args}`), `kind` (design or reality), `said` (the move in words), `why` (optional, the maker's reason), `by`, `rung`, `yaml` (the design after), `diff` (unified, against the step before), `scores`, `before` (the step before's scores), `verdict`, `verdict_said`, `notes` (the run's notes: ideal valve, stand-ins) | `designing` |
| `design.adopted` | `n` (the step adopted), `change` (the `ergostat.model-change/ID` it made) | `adopted` |
| `design.abandoned` | `by`, `why` | `abandoned` |

Fields: `goal`, `from`, `step` (the newest n), `steps` (folded `append`, bounded at 200: each step's `n`, `said`,
`kind`, `by`, `rung`, `verdict`, `verdict_said` and its scores, not its YAML), `best` (the n of the lowest cost so
far), `scores` (the newest), `change`. Each step's YAML is read back from its own event (one item's events, by `n`).

So the steps table on the page is `item ergostat.loop-design/$design | field steps | as table` (existing model-query
steps), the design's events are on the Query page (`ergostat.loop-design/tonight`), and a design is listed with
`projection ergostat.loop-design | items | as table`.

### 6.2 Who made it, and its rung

`by` is the agent: the owner on the page (`webaccess.who`, a person, rung 0) or at the CLI (`--by` else the owner),
an AI agent through MCP or the CLI (`--by NAME`: an agent the model declares under `agents:` takes its kind's rung;
an undeclared caller through MCP is "an AI agent (undeclared)", rung AI), ergostat's program designer (section 7.3:
a program, rung program). Invariant 4: every step shows its maker's rung, never just "agent". So the record of a
design is also the record of who designs well: the steps table can be read by rung.

### 6.3 Replay

The record is the design: step N's YAML is in its event, its scores in its event and the fold. `ergostat design play
tonight` prints each step's line, scores and a text sparkline of y; the page's steps table sets `$version` on a
click and every panel redraws as it was at that step. Nothing is recomputed to replay (the scores are recorded); the
plots are simulated again from the step's YAML (deterministic: the same YAML and bench give the same run), cached
by (design, n).

---

## 7. The ways to make a step

All four go through one function, `design.step(p, name, move, args, by, why)`: apply the move, compile, simulate,
score, judge, record `design.stepped`, rewrite `loop-designs/NAME.yaml`.

### 7.1 The CLI (the owner, and any agent with a shell)

```sh
ergostat design new NAME --goal GOAL [--reduce]      # step 0: canonical for GOAL, or GOAL's loop reduced from the model
ergostat design list
ergostat design show NAME [--step N] [--json]         # YAML, the loop row in text, scores, verdict, notes
ergostat design next NAME [--part BLOCK] [--json]     # the candidate moves, each simulated: what each would change
ergostat design step NAME MOVE [ARGS...] [--why TEXT] [--by AGENT]
ergostat design step NAME tune desk.gain=4
ergostat design step NAME add-delay reviewer delay=15m
ergostat design step NAME edit                        # records your edits to loop-designs/NAME.yaml as a step
ergostat design back NAME N                           # back-to N, as a new step
ergostat design expand NAME                           # the next part the reduction took out
ergostat design auto NAME [--steps 5]                 # the program designer (7.3)
ergostat design play NAME                             # every step, in order
ergostat design adopt NAME [--step N]                 # offer it to the model (section 10)
```

`show` warns when `loop-designs/NAME.yaml` differs from the record's newest step ("edited since step 4: `ergostat
design step NAME edit` records it").

### 7.2 An AI agent, through MCP

Five tools in `ergostat/mcp.py` `TOOLS`, each the CLI's function with JSON out:

- `design_show {name, step?}` → YAML, scores, verdict, notes, the loop in words;
- `design_next {name, part?}` → the candidates, each `{id, move, kind, said, scores, verdict, cost}`;
- `design_step {name, move, args, why}` → the step recorded: its n, scores, verdict, notes; or the compiler's errors;
- `design_back {name, n, why}`;
- `design_new {name, goal, reduce?}`.

Each step an AI makes is simulated and judged before its answer comes back, so it designs by the same loop a person
does: look, choose, see the verdict, choose again. Its `why` is kept on the step. A Claude Code session given the
example's `AGENT.md` (a short brief: the goal, the scores, "make one step at a time, say why, stop when two steps in
a row are not better") designs `tonight-ai` with these tools; its steps are on the page beside the owner's.

### 7.3 The program designer (a program, rung program)

`ergostat design auto NAME --steps N` is a small greedy search, run only when asked (invariant 12): at each step it
simulates every candidate `next` offers, makes the one with the lowest cost if it is better than now, and stops when
none is, or after N steps. Recorded `by: ergostat design auto` (a program). It is the ladder in miniature: the same
design work, done by a person, an AI agent and a program, each step recorded with its rung, so the owner can see
where a program does as well as the AI.

### 7.4 The page

`answer: design`, an action set (the Bible's *actions are not queries*): POST `/api/design/NAME/VERB` with
`{id, input}`. Verbs: `make` (a candidate's id), `back` (a step's n), `expand`, `reduce`. The page's maker is the
person signed in (the owner). A public reader is refused, as every write.

---

## 8. Reduce and expand an existing loop

`ergostat design new backlog --goal backlog-low --reduce` reads the model's own loop for the goal (`Spec.loop`, the
blocks between controller and valve in order, as `modelquery/control.loop_row` reads them) and writes:

- **step 0, the primitive**: the goal; its stock with every flow (an input's `rate:` its mean over the last day of
  the record where it has one, else its declared `rate:`, else 1, said); the controller kept as written when it is a
  built-in; **a stand-in** when the controller is a machine block (a person, an AI agent, a program deciding): a
  `proportional` whose gain is the block's identified law (`blockmodels`, form `law`) when there is one, else 1, its
  `description` saying "stand-in for BLOCK (AI agent): the bench cannot run an agent"; the valve (the model's machine
  block, its flow, ideal unless its flow has an equation); the sensor (`manual: true`, `bench.every` its period).
- **the expansion path**, recorded on `design.started` as `path`: each part the reduction left out, in the order the
  loop runs (for the example's backlog loop: `lim` the `limit`, then `dl` the `delay`), each a move (`add-limit pctl
  max=3`, `add-delay lim delay=15m`) with the model's own values.

`ergostat design expand backlog` (and the page's **Put back the next part**) makes the next one, simulated and
judged like any step: the owner watches what each part of their real loop does to its behaviour. `reduce` on any
design makes its primitive form in one step.

A reduction never changes the model. What it could not carry (a machine block's runs, items, leases) is said in its
notes, never silently dropped.

---

## 9. The page (configuration only)

A page `loop-design` at `/loop-designs/NAME` and a list page `loop-designs` at `/loop-designs`, in
`ergostat/web/ui/src/lib/designs/current.json` (and `slice-view.json`'s address binding). Variables: `version`
(`values: none`, `default: latest`, title "Step": set by a click on a step); `part` (`values: none`: set by a click on
a block). The address binds `$design` (the name) and `$slice` (`goal G`, G the design's goal). Every model query on
the page carries `design: $design, version: $version` beside `model:` (the binding of the Bible proposal), so the
model query is asked of the design at that step, never of the model.

### 9.1 The mockup (text)

```
+--------------------------------------------------------------------------------------------------+
| head (C8 document, fields): "tonight — designing queue-short's loop · step 4 of 6 · by the owner |
|  (person) · mixed: the offset went from 1 to 0, it overshoots 12%"                                |
+--------------------------------------------------------------------------------------------------+
| 1  The loop (C10 diagram, layout: row)            | 2  How good it is (C1 table)                   |
|  r → Σ → Kp → Σ → reviewer → Σ ← d → 1/s → y      |  score    now        step before              |
|          ↑ Ki z/(z−1)          sensor ←           |  missed   21%        54%                      |
|  click a block: sets $part                        |  offset   0          1 item                   |
|                                                   |  swings   no         no                       |
+--------------------------------------------------------------------------------------------------+
| 3  What it does on the bench (C3 time chart, mode: response, clock elapsed, before dashed)        |
|   y, r with its band | e | u ; marks: "setpoint 10 → 6" at 3 h, "arrivals ×2" at 6 h, back at 9 h |
+--------------------------------------------------------------------------------------------------+
| 4  What you could do next (C1 table, answer: design; where part = $part when chosen)              |
|  move                          kind     missed     offset    swings   [Make this step]            |
|  Raise desk's gain 4 → 8       design   21 → 9%    0 → 0     no → yes [Make this step]            |
|  The valve's most: 9 an hour   reality  21 → 32%   ...                [Make this step]            |
+--------------------------------------------------------------------------------------------------+
| 5  The steps (C1 table; click sets $version)       | 6  The design at this step (C8 document,     |
|  n  step                    by      rung   verdict |    YAML)                                      |
|  0  canonical loop          owner   person —       |                                              |
|  1  gain 2 → 8              owner   person better  |                                              |
+--------------------------------------------------------------------------------------------------+
| 7  Every step (C3 time chart, repeat: {by: steps}, y and r only, small multiples, 6 to a row)     |
+--------------------------------------------------------------------------------------------------+
| 8  The process (C9 dynamics, spark: level)  — folded by default                                   |
+--------------------------------------------------------------------------------------------------+
```

### 9.2 The panels (as they go in the design's JSON)

```yaml
title: A loop design
variables:
  version: {values: none, default: latest, title: Step}
  part: {values: none, title: Part}
panels:
  - id: head
    kind: document
    query: {model: "item ergostat.loop-design/$design | show name, goal, step, verdict said, by, rung | as document",
            design: $design, version: $version}
    draw: {format: fields, layout: row, kind: loop-design, name: name}
    says: ["Step {step}, by {by} ({rung}): {verdict said}", "Step {step}"]
  - id: loop
    name: The loop
    size: m
    query: {model: "$slice | as control", design: $design, version: $version}
    draw: {layout: row, values: none}
    on: {click: {set: part, from: block}}
  - id: scores
    name: How good it is
    size: s
    query: {model: "$slice | simulate | scores | as table", design: $design, version: $version}
    draw: {columns: [{name: score}, {name: now, text: ["{said}"]}, {name: before, title: "step before"}], flex: now}
  - id: bench
    name: What it does on the bench
    size: full
    query:
      - {id: now, model: "$slice | simulate | show r, y, e, u | as series", design: $design, version: $version}
      - {id: before, model: "$slice | simulate before | show y, u | as series", design: $design, version: $version}
      - {id: marks, model: "$slice | simulate | marks | as table", design: $design, version: $version}
    draw: {mode: response, series: {before: {dash: "4 3"}}, marks: {query: marks, label: said}}
    axis: share
  - id: next
    name: What you could do next
    size: full
    query: {model: "$slice | candidates | where part = $part | as table", design: $design, version: $version}
    draw: {answer: design, columns: [said, kind, missed, offset, overshoot, swings, verbs], emphasis: best,
           empty: "No move left in the catalogue for this part."}
  - id: steps
    name: The steps
    size: m
    query: {model: "item ergostat.loop-design/$design | field steps | as table"}
    draw: {columns: [n, said, by, {name: rung, format: rung}, verdict], answer: design}
    on: {click: {set: version, from: n}}
  - id: yaml
    name: The design at this step
    size: s
    kind: document
    query: {model: "$slice | definition | as document", design: $design, version: $version}
    draw: {format: code}
  - row: Every step
    panels:
      - id: strip
        size: s
        repeat: {by: {model: "item ergostat.loop-design/$design | field steps | show n | as table"}}
        query: {model: "$slice | simulate | show r, y | as series", design: $design, version: $row}
        draw: {mode: response}
  - row: The process
    collapsed: true
    panels:
      - id: dyn
        size: full
        query: {model: "$slice | as dynamics", design: $design, version: $version}
        draw: {spark: level}
```

`where part = $part` with `$part` unset keeps every row (as a variable `values: none` does today). The exact keys
are checked by `spec/dashboards.py` when built; where an option above does not exist as written (a C10 click's
`from:` column), the build makes the smallest change the Bible proposal names, or says so.

### 9.3 What the page needs that is not there yet

All of it is in the Bible proposal, [loop-design.md](../bible/proposals/loop-design.md), and none of it is a new
component or shape:

1. the **query binding** `design:` and `version:` beside `model:` (as `draft:` is), served by a scratch project
   holding the design at that step (`spec/trying.py`'s pattern);
2. the model-query expand steps **`simulate`** (`as series`: r, y, e, u, d and each stock's level over the bench,
   with roles; `simulate before`: the step before's run), **`scores`** after `simulate` (`as table`), **`marks`**
   after `simulate` (the bench's moments), and **`candidates`** (`as table`, with a `verbs` column and `part`);
3. a series answer's **`clock: elapsed`**: times in seconds from the bench's start, which C3 draws as elapsed time
   (0 h, 3 h, 6 h) rather than clock times;
4. the action set **`design`** in `spec/dashboards.py` `ANSWERS`, with `POST /api/design/NAME/VERB`.

---

## 10. Adopting a design

`ergostat design adopt NAME [--step N]` turns the design's blocks (and the stocks, flows and goals it added) into a
change to the model: the YAML diff between the model's loop and the design, made as an `ergostat.model-change` of kind
`design` (its `made` event naming `ergostat.loop-design/NAME` and the step), so it goes where every model change goes:
`modelwrite.write` (never a model with a new error), the Inbox for the owner, `accept:` as the model's policy says
(a change of control: `accept: {control: auto}` or `accept: all` write it by policy). The design is then `adopted`.
What a design cannot carry to the model (the bench, a stand-in for an agent) is never written: a stand-in is a
design's, not the model's, and adopt says so.

In the prototype adopt is **stage 7, if time allows**: otherwise `adopt --print` prints the YAML to paste and the
owner pastes it (said in the README).

---

## 11. The worked example, start to finish

The example model (section 12) is a review desk: items arrive (`arrivals`, about 4 an hour), wait in `queue`, and are
reviewed (`served`). The owner wants the queue kept at 10 or under. Numbers below are from a rough hand simulation
made while writing this proposal (the same bench, the controller passed every 5 minutes); the prototype's own numbers
replace them, and the shape of the story is what matters.

| n | Step (move) | By | What the bench shows | Verdict |
|---|---|---|---|---|
| 0 | `design new tonight --goal queue-short`: P with gain 2, ideal reviewer | owner (person) | the queue settles at 12, not 10: a proportional controller leaves an **offset** under a steady load (y = r + d/*K*ₚ = 10 + 4/2); missed 85% of the bench | — |
| 1 | `tune desk.gain=8` | owner | offset ½ item; missed 2% | better |
| 2 | `add-delay desk delay=15m` (reality: a reviewer takes 15 minutes to pick up) | owner | now it **swings**: 5 crossings of the setpoint between 6 h and 9 h, the queue between 4 and 9; missed 26%. The linear check: *K*θ = 8 × ¼ h = 2, past π/2: the textbook limit for an integrator with dead time | worse (the truth is harder) |
| 3 | `tune desk.gain=4` | owner | the swinging stops (*K*θ = 1), but the offset is back: 4/4 = 1 item, and 2 when arrivals double; missed 54% | mixed |
| 4 | `add-integral desk` | owner | the offset goes where the load is steady; missed about 21%; a slight overshoot after the arrivals step | mixed (better offset, more overshoot) |
| 5 | `add-limit desk max=9` (reality: 3 reviewers × 3 an hour) | owner | at its limit while arrivals are doubled; the queue still recovers after 9 h | worse |
| 6 | `design auto tonight --steps 3` | ergostat design auto (program) | tries every catalogue move from step 5, makes the best (say, a smaller integral gain), stops when none is better | better |

Then the reduce-and-expand path on the model's own backlog loop (`pctl` → `lim` → `dl` → `clerk`):

```sh
ergostat design new backlog --goal backlog-low --reduce   # step 0: pctl → clerk, the limit and delay left out
ergostat design expand backlog                             # step 1: the limit back: max 3 an hour
ergostat design expand backlog                             # step 2: the 15-minute delay back: watch it start to swing
```

And an AI agent's design, beside the owner's: `tonight-ai`, made by a Claude Code session through the MCP tools
with `AGENT.md` as its brief (optional, live AI, section 14).

---

## 12. The example the owner runs: `examples/loop-design/`

```
examples/loop-design/
  README.md            # the commands of section 1 and 11, what to look at, what each score means, cost: none
  ergostat.yaml        # the review desk (below): runs with `ergostat run --foreground`, no AI, no collectors
  AGENT.md             # the brief for an AI agent designing through MCP (optional)
  loop-designs/        # empty until `ergostat design new`; the steps' current YAML lands here
```

`ergostat.yaml` (checked with `ergostat check` while writing this proposal: it compiles; its notes are craft notes,
not errors):

```yaml
name: review-desk
purpose: A review desk and a backlog, to design loops on step by step (docs/proposals/designing-loops-step-by-step.md)
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}
  backlog: {unit: items, initial: 2, sensor: {manual: true}}
auxiliaries:
  wait: {unit: h, equation: "ZIDZ(stock.queue, flow.served)", driven-by: [+stock.queue, -flow.served]}
flows:
  arrivals: {to: queue, rate: 4}
  served: {from: queue}
  filed: {to: backlog, rate: 3}
  cleared: {from: backlog}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}
  backlog-low: {stock: backlog, hold: "<= 5"}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer}
  reviewer: {type: program, run: "true", out: flow.served, description: "reviews the queue (the valve)"}
  pctl: {type: proportional, goal: backlog-low, gain: 0.5, max: 8, out: block.lim}
  lim: {type: limit, in: block.pctl, max: 3, out: block.dl}
  dl: {type: delay, in: block.lim, delay: 15m, out: block.clerk}
  clerk: {type: program, run: "true", out: flow.cleared, description: "clears the backlog (the valve)"}
```

The engine runs it with nothing to do: its sensors are manual, so no goal is judged and no block is commanded until
someone records a reading (stage 5 checks `ergostat run --foreground` starts clean on a copy). The page is the point:
`/loop-designs`.

---

## 13. What is new, file by file

| File | New or changed | What |
|---|---|---|
| `ergostat/design/__init__.py` | new | `new`, `step`, `show`, `next_moves`, `back`, `expand`, `auto`, `play`, `adopt`: the one place every surface calls |
| `ergostat/design/file.py` | new | split `bench:` from the model YAML; compile (`spec.read` on a scratch folder); the bench's defaults |
| `ergostat/design/bench.py` | new | the simulation (4.1, 4.2): `_Stepper` for the process, `Shadow` for the controller, the valve rule, the inputs and setpoints by time; a `Run` of every signal over the bench |
| `ergostat/design/scores.py` | new | the scores, the verdict, the cost (4.4); the linear check (4.5, stage 6) |
| `ergostat/design/moves.py` | new | the catalogue (5.2): each move YAML → YAML, its words, its kind; `candidates` |
| `ergostat/design/reduce.py` | new | the reduction and its expansion path (section 8) |
| `ergostat/design/record.py` | new | the events and the fold's reading; writing `loop-designs/NAME.yaml` |
| `ergostat/spec/ir.py`, `ergostat/spec/compile.py` | changed | `LOOP_DESIGN = "ergostat.loop-design"`, `loop_design_kind()`, registered |
| `ergostat/cli/design.py`, `ergostat/cli/__init__.py` | new, changed | `ergostat design ...` (7.1) |
| `ergostat/mcp.py` | changed | the `design_*` tools (7.2) |
| `ergostat/modelquery/rows.py`, `parse.py`, `complete.py` | changed | the expand steps `simulate`, `simulate before`, `scores`, `marks`, `candidates` |
| `ergostat/query/` (the model source) and `ergostat/spec/dashboards.py` | changed | the `design:` / `version:` binding, checked as `draft:` is; `ANSWERS += ("design",)` |
| `ergostat/web/design_api.py`, `ergostat/web/server.py` | new, changed | `POST /api/design/NAME/VERB` |
| `ergostat/web/ui/src/lib/designs/current.json`, `slice-view.json`, the router (`lib/hrefs.ts`) | changed | the two pages and their addresses |
| `ergostat/web/ui/src/...` time chart (`lib/timechart.ts`) | changed | `clock: elapsed`: the axis in elapsed time |
| the table's answer (C1) | changed only if needed | the `design` set's verbs posted as `inbox` and `control` are |
| `docs/SPEC.md` | changed | a section *Designing a loop*: the file, the bench, the moves, the events |
| `examples/loop-design/` | new | section 12 |
| `NOTES.md` | changed | one line: *design*, *bench*, *step*, *move* in these meanings, built as a prototype ahead of approval |

Nothing in the engine changes: a design is never run by the engine, only simulated.

---

## 14. Tests

All with `ai: false`, no sleeps, each in seconds (targeted: `scripts/in_container.sh uv run python -m pytest -q
tests/test_loop_design*.py`):

- `tests/test_loop_design_bench.py`: the canonical loop on the default bench is deterministic (two runs equal); a P
  loop on a stock settles at r + d/*K*ₚ within 2% (the textbook offset); doubling the gain halves the offset; a
  `delay` with *K*θ past π/2 swings (`swings` growing), below 1 does not; an `integral` removes the offset; a `limit`
  holds u at its most; the ideal valve never drains below 0; an `equation:` valve runs its equation only while
  commanded; a cascade's outer `integral` moves the inner goal's setpoint over the bench.
- `tests/test_loop_design_moves.py`: every move's YAML compiles with no error on the example's designs; `remove`
  closes the chain; names never collide; a move that would not compile is refused and records nothing; `back-to`
  equals the step's YAML.
- `tests/test_loop_design_record.py`: `new` and three steps fold into one item with `steps` of 4, `best` and the
  verdicts; a step's YAML read back from its event equals what was simulated; `by` and `rung` for the owner, a
  declared AI agent and the program designer; `loop-designs/NAME.yaml` rewritten each step; an edit of it recorded
  by `step edit` with its diff.
- `tests/test_loop_design_reduce.py`: the example's backlog loop reduces to pctl → clerk, its path is `[limit,
  delay]` with the model's values; expanding twice gives a design whose blocks equal the model's loop; a machine
  controller becomes a stand-in, said.
- `tests/test_loop_design_query.py`: `$slice | simulate | show r, y, e, u | as series` with the binding answers four
  series with roles and `clock: elapsed`; `simulate before` at step 0 is empty and says so; `candidates` rows carry
  `verbs`, `part`, `kind`; `scores` rows match `ergostat design show --json`.
- `tests/test_loop_design_cli.py` and an MCP test: the commands of section 11 end to end in a temporary project; a
  fake AI (a scripted list of `design_step` calls through the MCP handler) leaves its steps with `by` its agent.
- The page: `tests/test_react_pages.py` gains `/loop-designs` and `/loop-designs/tonight` (renders with no page
  errors); `npm run check` clean; `npm run build` committed.
- `ergostat check` on `examples/loop-design` has no error (a test, as other examples have).

Live AI: none needed. If the builder wants one short live check of `AGENT.md` with the real Claude CLI (haiku, at most
10 tool calls, about $0.20), it is allowed under the $3 cap and its cost said in the README; not required.

---

## 15. The build plan (one agent, about 4 hours)

Each stage ends with its tests passing and a commit pushed (main always works).

| Stage | Time | Builds | Done when |
|---|---|---|---|
| 1 | 60 min | `design/file.py`, `bench.py`, `scores.py`: the bench simulation and scores on a YAML string; the example's `ergostat.yaml` and a `tests/fixtures/loop-design/` copy | `test_loop_design_bench.py` passes: offset, swinging, integral, limit, cascade |
| 2 | 45 min | `design/moves.py` (tune, add-integral, add-limit, add-rate-limit, add-delay, smooth-measurement, add-feedforward, use-onoff, add-outer-loop, remove, back-to, edit, reduce), `candidates` | `test_loop_design_moves.py` |
| 3 | 40 min | the projection, `design/record.py`, `design/__init__.py`, `cli/design.py` (new, list, show, next, step, back, play, auto), `design/reduce.py` with `expand`, the MCP tools | the worked example of section 11 runs from the CLI in a temp project; record, reduce, CLI and MCP tests |
| 4 | 60 min | the binding, the expand steps, `clock: elapsed` in the time chart, the action set and `design_api.py`, the two pages in `current.json`, the router | the page renders `/loop-designs/tonight`; Make this step works; browser smoke test; `npm run check` and `npm run build` |
| 5 | 25 min | `examples/loop-design/` README and `AGENT.md`; screenshots at 1280 wide, light and dark, beside the mockup (9.1), on a copy of the example with its own `ERGOSTAT_HOME` and VictoriaMetrics | the README's commands work as written |
| 6 | 10 min | `docs/SPEC.md` section, NOTES.md line, the Bible proposal's status (built) | |
| 7 (if time) | | the linear check (4.5), `add-inner-loop`, `adopt` through `ergostat.model-change` | each with its test |

What the builder cuts first if late: stage 7, then the *Every step* strip (a row), then `smooth-measurement` and
`add-feedforward` (the catalogue still teaches with tune, integral, limit, delay, onoff, outer loop, remove).

---

## 16. Open questions, each decided (the owner may overrule any)

1. **Is a design the model, or beside it?** *Beside it.* A design is simulated, never run, and changes the model only
   by `adopt`, as an ordinary model change. Editing the live model step by step would change what runs while the
   owner experiments, and every step would need the model change pipeline's judge and the record's fit, which a
   design has no use for.
2. **YAML first, or the page first?** *Both, one record.* The record is the truth (each step's YAML in its event);
   `loop-designs/NAME.yaml` is a copy the owner may edit and record with `step edit`; the page's buttons make
   catalogue moves. Dragging blocks and wires on the diagram is left for after the prototype: the catalogue's moves
   already wire correctly, and free wiring is the YAML's.
3. **Why a catalogue of moves, not free editing on the page?** Each catalogue move is a textbook composition that
   compiles and wires itself (an integral needs a setting stock, a two-way flow and a Σ; a cascade needs a goal and
   an integral onto the inner goal). Offering them as moves, each pre-simulated, is what lets the owner *see what each
   would do before choosing*: the experience asked for. Free editing stays possible (`edit`).
4. **What is simulated against what?** *One fixed bench per design* (setpoint step, then disturbance step, then
   back), deterministic by default, so every step of every maker compares. A design may write its own bench; changing
   the bench is a step too (an `edit`), and the verdict of that step says "the bench changed: not comparable".
5. **Ideal valve, or identified from the record?** *Ideal by default*, its truth added by reality moves, so the
   owner sees each truth's cost. A reduction from the model offers the identified behaviour as an expansion step
   when the record has one (a valve's identified dead time as `add-delay`, its 95th-percentile rate as `add-limit`).
6. **Who may make a step?** Anyone who may use the page or the CLI; an AI through MCP. A step never acts on the
   world, so nothing is held for approval (the owner's *no approvals*); only `adopt` is a model change and follows
   the model's `accept:`.
7. **Is the program designer a built-in agent (invariant 12)?** *No:* it runs only when someone runs `design auto`,
   and its steps say they were a program's. Nothing designs on its own.
8. **Should design steps feed the ladder (an AI designer moving down to a program)?** *Not in the prototype.* The
   record already holds who made which step and how it was judged, which is what a later ladder move would read.
9. **The CLI word `design` and the page designs (v1 to v5)?** *Keep `ergostat design`, the page and projection say
   "loop design"* (`/loop-designs`, `ergostat.loop-design`), so the two never meet in a name the owner reads.
10. **Continuous time or the engine's passes?** *The engine's passes*, once a sensor reading (`bench.every`), with the
    process integrated between: a design behaves as its blocks would in the engine, sampling included. The linear
    check (4.5) says the continuous textbook numbers beside it.
11. **How long may one step's simulation take?** At most 4,000 process steps and 2,000 controller passes a run (the
    closed loop's own bounds); `next` simulates at most 40 candidates, in under 2 seconds on the example. Past that,
    the slowest candidates are said "not simulated (over the budget)", never silently left out.
12. **A step that makes it worse?** *Recorded, never refused*, with its verdict. Only a step that does not compile is
    refused.

---

## 17. What this does not do

- It does not run a design in the engine, or touch the world (invariant 2: nothing changes outside ergostat except
  through a valve, and a design has none that acts).
- It does not identify anything from the record, except the inputs' mean rates and the expansion path's values when
  reducing from the model.
- It does not replace the goal page's control analysis (`/api/loop-control`): that reads the record; this designs.
- It adds no component and no data shape to the Design Bible.
