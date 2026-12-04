# Designing a loop step by step

*Proposal, 2026-12-04, revised the same day after two reviews (section 18 answers each finding). Status: **to be
built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.** The user
story is [docs/stories/16-designing-a-loop-step-by-step.md](../stories/16-designing-a-loop-step-by-step.md); the
page's mockup (section 9) is **pending the owner's approval**. The Design Bible additions are written apart, in
[docs/bible/proposals/loop-design.md](../bible/proposals/loop-design.md): no new component and no new shape, but a
real change to the query surface (a query binding, four model-query steps, a write endpoint) and two options on C3.*


> **Status (2026-12-04, evening): built as a prototype ahead of approval, at the owner's instruction of 2026-12-04;
> the owner decides.** What was built, by stage:
>
> - **1** the three fixes in `closedloop._Control` (the reading counter, setting stocks, sampled control: `every`),
>   form `command` with `dead-time`, `most`, `ramp`; `loopdesign/file.py`, `test.py`, `scores.py`. No existing test's
>   numbers moved.
> - **2** `moves.py`: every prototype move of 5.2 and `candidates`.
> - **3** the projection `ergostat.loop-design` (its events are named `ergostat.loop-design.started|stepped`, so the
>   sealed projection takes them), `record.py`, `reduce.py` (declared values only), `ergostat loop-design
>   new|list|show|next|step|back|expand|play|auto|adopt --print`, the MCP tools `loop_design_*` (no adopt).
> - **4** the page as configuration (`/ergostat.loop-design`, `/item/ergostat.loop-design/NAME`): the `design:` /
>   `version:` binding, the steps `simulate`, `simulate before`, `scores`, `marks`, `candidates` (and `definition`
>   with a binding), C3's `x: elapsed` and `ink: light`, the action set `loop-design` with Make on each candidate.
> - **5** `examples/loop-design/` (README, AGENT.md), run live; screenshots of the example and of a copy of aws-sim's
>   reference model with one goal added (AI off).
> - **6** SPEC §12t, NOTES.md's words, this status, the Bible proposal's.
>
> **Not built** (as of this first status; superseded by the rounds below, which built the typed move box and the
> block click's narrowing): stage 7 (the linear check of 4.6; adopt as a model change: `adopt --print` only); the *Every step*
> strip of small multiples (a repeat by `field steps` whose copies each bind `version: $row`: not tried); the page's
> typed move box (the endpoint takes `step` with a typed move; no text box on the page: a new control); a click on a
> block narrowing the candidates to its part (the diagram's click sets a variable only on the Process grid; the
> candidates table lists every part, and `candidates PART` and `next --part` narrow); `edit` and `auto` on the page
> (as 7 said). The page's mockup is still pending the owner's approval.
>
> **After the verifier's review (2026-12-04, later):** where the build now differs from the text below.
>
> - **An edit** that changes `test:` or `reality:` is a reality step (a new epoch) whatever else it changes, so it is
>   never compared with a step tried on the old test; an edit that changes nothing is refused (nothing recorded).
> - **`back-to N`** takes step N's *loop* (blocks, stocks, flows, goals) onto the test as it is now: `test:` and
>   `reality:` stay the newest step's, the step stays in this epoch and is judged against the step before. When step
>   N was tried on another test its notes say what was kept from now. (The text's "its epoch is step N's" quietly
>   dropped the reality steps.) Back to the design as it is now is refused.
> - **`auto`** makes only a move whose verdict against now is *better* (no score worse), the best of those by the
>   order; it stops when there is none.
> - **`offset`** is judged as `missed` is: while the goal is on, how far past its band; once the goal is off, how far
>   past its setpoint, since an off goal stays off until back to its setpoint ("ends a phase 0.8 items over its ceiling
>   (inside its tolerance of 1, but the goal went off and stays off until back to 6)"). `missed` says its own name
>   ("missed 75% of the test (over its ceiling)"). `add-integral` gives the integral `deadband: 0`: with the goal's
>   tolerance as its deadband it stops inside the band but past the setpoint, and the goal stays off.
> - **An integral's gain** is said by its size and whose integral action it is ("strengthened desk's integral action
>   ×2 (desk-i: 0.0612 → 0.122 ...)"); its sign is its direction, said once in add-integral's notes.
> - **`expand`** wires a block put back as the model writes it (both ends: `pctl out: block.lim`, `lim in:
>   block.pctl`) and in the model's own words; it is also offered as the first candidate of `next` and on the page
>   (Make) while a part is left out. The example's backlog loop was retuned (gain 4, at most 12; the limit 6 an hour;
>   tolerance 1), so that the 15-minute wait, put back, makes it keep swinging, as section 13's example promises.
> - **`noise`** takes `20%` or `0.2`, and `next` offers it on each input with a declared rate.
> - **`adopt --print`** keeps the model's own words (a block's description, ask, prompt) unless the designer wrote new
>   ones.
> - **An undeclared MCP caller** is "an undeclared agent (AI)".
> - **The page:** the head is the step shown (`definition` with a binding gives its fields: step, of, shown, by,
>   rung, verdict), so a click on a step redraws the head too and says it is an earlier step; the Step variable
>   defaults to none (the newest), so Make is never hidden after a step; a row's button asks every panel of the
>   dashboard again (Make shows the new step at once, and says "Trying it and recording the step..." meanwhile);
>   each step's row has **Back**; *put back the next part* is a candidate with **Make**; on an earlier step the
>   candidates say why there are none; the steps and the YAML panels are full width and long sentences are in one
>   flex column; a design's loop is never said "unmeasured" (it is simulated).

> **Round 2 (2026-12-04, evening): the owner's core ask, built as a prototype ahead of approval; the owner decides.**
>
> - **See the plots change as each part is added.** The design's page has **3b Every step**: the queue on the same test
>   at every step, oldest first, each step's move and verdict over its chart, every chart on one scale (C3's
>   `split: series` and a new option `y: {same: true}`, over the model-query form `all | simulate steps | as series`).
>   **3 What it does on the test** draws the shown step over the step before in a lighter ink (round 1). Considered
>   first and not taken: a panel repeated by `{by: QUERY}` binding `version: $row` (each copy its own scale and request).
> - **The moves the owner named** (`moves.py`, each compiled, tried on the test, judged and recorded like every move,
>   offered by `next` and narrowed by part): `add-filter [tau=D]`; `add-sensor PART [mix=sum|mean|max|min]
>   [weight=W]` (a second sensor mixed by a summer with its sign, or their mean, max, min); `add-feedforward
>   [from=FLOW] [gain=K]` (the measured disturbance added to the command before the valve, or to a cascade's inner
>   setpoint); `add-cascade` (an inner loop on the valve: the outer controller sets its setpoint, an inner integral holds
>   the valve's flow at it); `add-outer-loop PART hold="<= V"` (an outer goal whose integral sets this loop's setpoint;
>   a new epoch, since another goal is judged). The test runs a goal on an auxiliary and watches the stock the loop keeps
>   (`test.watch`; y the stock, the measurement apart).
> - **The block diagram redrawn textbook-style** for a design (`loopdesign/drawing.py`): summers as circles with their
>   signs; **the integral its own block** (`Kᵢz/(z − 1)`, marks.py) under the controller, the error picked off to both;
>   the feedforward's `K_ff` above its summer; a cascade's inner loop nested in a dashed frame; a filter's `1/(τs + 1)`
>   in the sensor's box and a second sensor's summer on the return path.
> - **A click on a block narrows the next moves to it** (`on: {click: {set: part, from: part}}`, the Process grid's
>   way; `candidates $part`), the block in the accent, *Part desk ×* to let it go.
> - **An AI agent designing through the same steps**: `examples/loop-design/ai-design.sh` runs one Claude session
>   (`claude -p`, haiku, a $0.50 budget, only the `loop_design_*` MCP tools) on *keep the queue under 10 with this
>   reviewer's 15-minute dead time* (`AGENT.md`); each step recorded as *designer (AI)*, replayed by `play`. The live run
>   (15 turns, $0.02) and the design it left are in the example's README, beside `auto` (no AI) on the same task, and a
>   cascade walk-through (start primitive, add the integral, a cascade, a second sensor, compare).
> - The Bible proposal's section 8 says what was added to C3 and C9.
>
> **Not built in round 2:** `add-cascade on=process` (an inner loop on a stock between the valve and the process: the
> review desk has none); the inner loop's own process box inside the frame for `add-outer-loop` (the outer row draws
> the outer goal's part as its process, P); the summers' second sign on the inner loop's left (r_i is written there);
> the setpoint r on each small multiple (each pane is y alone, on one scale); a typed move box on the page and `auto`
> on the page (still the CLI's and MCP's). On the ideal valve a cascade shows little (the inner loop has nothing to
> correct); a new reality move, `does PART=60%` (the valve does a share of what it is told: an uncertain gain, form
> `command`'s `share`), is what makes its inner loop earn its place, as the README's walk-through shows.

> **Round 3, hands-on (2026-12-04, late afternoon): built as a prototype ahead of approval, at the owner's instruction
> of 2026-12-04; the owner decides.** The owner asked for "a human user developing a control system themselves, piece by
> piece, adding and removing components and connections in the block diagram" and to "see the behaviour step by step".
>
> - **Editing on the page.** A **typed move** line above *4 What you could do next* takes the CLI's words, completes
>   move names, then blocks, parts and keys (Tab), and tries the move at once: first in the table with its verdict and
>   **Make** (or refused, saying why), and the whole page drawn as the design would be after it, a **preview** (the
>   loop with the part in it, the scores against now, the test over now in the lighter ink, the head, the last pane of
>   3b), nothing recorded until Make. A **click on a block** narrows the moves to it, its **removal** among them (or why
>   not), and **1b Its numbers** to its numbers in small fields: a number changed is the same preview (`tune
>   BLOCK.KEY=N`). The query binding `move: $move`; the steps `tunables [PART]` and `candidates`' `complete`; C1's
>   `input` and column format `edit` (docs/bible/proposals/loop-design.md section 10).
> - **Anti-windup as a move**: `add-anti-windup [INTEGRAL] mode=clamp|back [below=V]` writes an integral's new
>   `windup:` (SPEC 9.2): `{clamp: stock.S, below: 1}` holds a rising step while the stock the valve takes from is empty;
>   `{back: stock.S, track: auxiliary.RATE, gain: 0.5}` moves it back toward what the valve achieves. Offered by `next`
>   on a cascade's inner integral (both) or the loop's own (clamp). On the review desk it holds the inner loop's ask
>   (11 an hour, not 30, while the queue is empty) but no score reads that, so it is judged *the same*; with the 15-minute
>   dead time the clamp was judged *worse* (27% → 28%): kept as found.
> - **`add-cascade on=process`**: an inner loop on the stock between the valve and the process (a supply line): the
>   outer chain sets how much should be in it (its level at rest plus what it asks), an inner P with what the line
>   passes on (measured) added holds it. A feedforward into it adds the disturbance × the line's lag T, less the level
>   at rest it replaces. The canonical loop of a stock fed through a supply line now keeps the line, its equation, and
>   the model's own valve and controller.
> - **Nested mixes drawn**: second sensors mixed onto each other each have their summer on the return path (the first
>   nearest the sensor), inside an outer loop's inner frame too; a design's diagram is scaled to its panel (never past
>   1280). A cascade on the process is drawn with the line as `1/(s + 1/T)` in the frame and its outflow `1/T` after it.
> - **A second worked example**: `examples/loop-design-stockroom/` (a stockroom restocked through a 3-hour supply line):
>   primitive 62% missed → PI 24% (but the bullwhip: a rebound of 105%) → the cascade on the line 22% (no rebound) →
>   its integral ×2 11% → the feedforward 0%.
>
> **Not built in round 3:** a score that reads the inner loop's ask (so anti-windup on a queue shows in a verdict); a
> two-sided goal for the stockroom (its floor does not judge the overstock after demand drops; a `==` goal with a
> filling valve through a supply line ran away in the test and was not pursued); `add-anti-windup` on a valve that fills
> from outside (its limit is the integral's `limits`); dragging wires on the diagram (moves are typed or picked, each
> one the catalogue's).

> **Round 5 (2026-12-04, before the owner's try at 6pm): polish; built as a prototype ahead of approval; the owner
> decides.**
>
> - **A score that reads the controller's ask while the valve's source is empty**: *asks past empty* (`windup`), Σ
>   max(0, u − v) dt while the stock the valve takes from is under 1. It decides a verdict only when every other judged
>   score is the same, and a *worse* step it improves says so. On the review desk the clamp is now *better: the same on
>   the test (missed 10%, was 10%), but it asks 29 items more than it can take while queue is empty (was 180 items)*;
>   `back` after it, 29 → 2.6. Not shown where the valve fills from outside (the stockroom).
> - **A band on the stockroom, tried and not made the walk** (its README says why, with the run's numbers): a
>   proportional is a size, so a lone P under an `==` goal with a valve that only fills runs away; the test lowers an
>   `==` setpoint by 40%; an `==` goal is off until back at its setpoint. Kept from it: `add-cascade on=process` under
>   an `==` goal signs the outer correction by its error (the line's setpoint goes under its rest while the stock is over).
> - The Blocks view's sampled sensor keeps room for `T = ...` (it overlapped `H(s) = e−sT`); the typed move's
>   placeholder in any design's words; the spacing tokens on the typed line and number fields.

The owner's words, condensed: the symbols in the block diagrams (the relay with its band, the integrator, the
saturation) mean something to control engineers, who compose the functions in their heads, as a programmer composes
Big-O. What is missing is a way to **experience designing** a control system: start from the canonical loop, see what
it does, decide whether that is good enough, and if not tune it or add one thing at a time, watching the plots change
with each addition. The same for an existing loop: reduce it to its most primitive form, then expand it one step at a
time. And the same for an AI agent: its design steps recorded, judged and replayable, like a person's.
*"I want to be able to see the behaviour of the control system, step by step, iteratively, as things are added to
it."*

This proposal settles what a loop design is, what it is simulated on, how a step is made (on the page, in YAML, by the
CLI, by an AI through MCP), how an existing loop is reduced and expanded, what the page shows, and how one
implementation agent builds the prototype today (about 6 hours, in an order that leaves something working after each
stage), with an example the owner can run tonight.

**Every number in the examples below (the mockup, the scores, the worked example) is illustrative**, worked by hand
while writing; the prototype's own numbers replace them. Where a sentence quotes a number, it shows the form of what
is said, not a result.

---

## 1. What the owner does tonight

```sh
cp -R examples/loop-design /tmp/ld && cd /tmp/ld
victoria-metrics -storageDataPath=/tmp/ld-vm -httpListenAddr=127.0.0.1:18432 &
export ERGOSTAT_HOME=/tmp/ld-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18432
ergostat loop-design new tonight --goal queue-short     # the canonical loop for this goal: 4 parts
ergostat loop-design next tonight                        # what could be done next, each already tried
ergostat loop-design step tonight tune desk.gain=8       # one step: tried, judged, recorded
ergostat loop-design play tonight                        # every step so far, in words, with a text sketch of the queue
ergostat run --foreground --port 18791                   # then open the design's page (its address: section 9)
```

On the page, from top to bottom:

1. **The loop as a block diagram** (the Blocks view's row, as on a goal's page): r → Σ → *K*ₚ → reviewer → Σ ← d →
   1/s → y, the sensor on the way back. Four parts: a controller, a valve, a process (the queue, a stock), a sensor.
   Each machine block shows its agent's kind (the reviewer: a person).
2. **What it does** (a response chart): over the design's *test* (a fixed run, section 4) the setpoint r, the queue y,
   the error e and what the controller commands u, one under the other on one axis of elapsed time (0 h to 12 h). The
   test lowers the ceiling at 3 h (can it follow?) and doubles the arrivals at 6 h (can it hold?). The step before
   this one is drawn beside it in a lighter ink.
3. **How good that is**, in a table of plain words: *over its ceiling 85% of the time; settles 2 items above it;
   never swings.* With the step before beside each.
4. **What you could do next**: a table of moves, each already tried on the test, with what it would change: *"Raise
   the gain from 2 to 4: over its ceiling 85% → 45%, settles 2 → 1 above"*, *"Tune by SIMC for the reviewers' 15-minute
   start: gain 2, integral time 2 h"*. Each with a **Make this step** button, and a box to type a move in the CLI's
   own words (`tune desk.gain=3`).
5. **The steps so far**: who made each (the owner, an AI agent, ergostat's program designer), their rung, what it
   changed, and the verdict: better, worse, mixed, the same, or *the test got harder* (a truth of the world put in).
   Clicking a step shows the loop and the plots as they were then. Under it, one small chart per step (small
   multiples): the queue at each step, side by side.
6. **The design as YAML** at the chosen step: ordinary model YAML, the same keys the model uses.

A click on a block in the diagram narrows *What you could do next* to that block's moves.

When the owner likes it: `ergostat loop-design adopt tonight --print` prints the blocks to put in the model (section
10). Until then nothing in the model or the world changes: a loop design is simulation only.

---

## 2. The words

"Design" alone is taken (the page designs v1 to v5, the Design Bible, NOTES' "adding a role is designing"), and so
are "bench" (`ergostat bench`, `ergostat/bench/`), "trial" (`numbers/trial.py`), "redesign" (`ergostat redesign`) and
"step test" (`ergostat.steptest`). So every name here says **loop design**: the CLI `ergostat loop-design`, the
module `ergostat/loopdesign/`, the projection `ergostat.loop-design`, the page "A loop design".

| Word | Means | Example |
|---|---|---|
| **loop design** | One loop being designed: a goal, the parts that serve it, and the test it is tried on. An object (an item of `ergostat.loop-design`), with a page and a history | `tonight`, designing the loop of goal `queue-short` |
| **step** | One change to the loop design, numbered from 0: who made it, their rung, what it changed, the design after it, and how the test judged it | step 3: "raised desk's gain from 2 to 4", by the owner (person) |
| **move** | A kind of step, from a fixed catalogue (section 5) | `add-integral desk` |
| **the test** | The fixed run every step is tried on: how long, where the stocks start, when the setpoint steps, when the load steps | 12 h; ceiling 10 → 6 at 3 h; arrivals ×2 from 6 h to 9 h |
| **reality** | What the design assumes about the world: how the valve's agent really acts (it takes time to start, has a most it can do, cannot change fast), how late the sensor is, how noisy the arrivals are. Part of the test, never of the loop | the reviewers take 15 minutes to start |
| **scores** | What the test measures, each in plain words | "over its ceiling 21% of the test; settles 1 item above it" |
| **verdict** | A step's scores against the step before | "mixed: settles at the ceiling now, but swings 4 times" |
| **epoch** | The steps tried on the same test and the same reality. A reality step or a change to the test starts a new one; steps are compared only within one | epoch 2 starts at step 2, the 15-minute start |
| **reduce** / **expand** | Strip a loop to controller, valve, process, sensor; then put back, one step at a time, what was taken out | the backlog loop's limit and delay taken out, then put back |

A loop design is never an agent and never acts: it is a drawing with a simulator. Its parts are the model's own roles
(sensor, controller, valve), filled by agents with their rungs.

---

## 3. What exists, and what this reuses

| Existing | What it already does | Used here for |
|---|---|---|
| `ergostat/numbers/closedloop.py` `closed()`, `_Control`, `Shadow`, `WhatIf` | **the model run ahead with its loops running**: `simulate.project` with a control hook that runs the engine's own goal and built-in passes (`Shadow`) beside the process, machine blocks by their `BlockModel`, outflows never draining more than a stock holds, stocks counted as whole numbers, each goal's share and hours off, setpoints set from outside (`WhatIf.setpoints` → `Shadow.fixed`), models that change at a time (`timed`, `.at(t)`, as `impact.py` uses) | **the test run itself** (section 4.1): `closed()` on a synthetic grid from 0, with a `_Control` subclass for the test's schedule; three gaps fixed in `_Control` itself (4.2), so the goal page's projection, the risk and the impact report gain the same fixes |
| `ergostat/numbers/simulate.py` `plan`, `project`, `Run`; `numbers/observed.py` `Data` | the process: stocks, flows, equations, delays' hidden stocks | under `closed()`, unchanged |
| `ergostat/numbers/blockmodels.py` `BlockModel` (forms `equation`, `servers`, `fill`, `drain`, `law`, `declared`) | a machine block's flow in a closed-loop run | a valve with an `equation:` flow (form `equation`); one new form, `command` (4.3) |
| `ergostat/spec/` compiler | reads model YAML, checks it | every step's YAML is compiled as `ergostat check` compiles a model; a step that does not compile is refused |
| `ergostat/spec/blocks.py` built-ins | `proportional`, `integral`, `limit`, `delay`, `onoff`, `expr`, ... | the controller's parts: **the same classes the engine runs** |
| `ergostat/control/tuning.py` `simc` | SIMC rules, an integrating process with dead time included | the move `tune-simc` (5.2) |
| `ergostat/control/lti.py` `margins` | margins of a sampled linear loop | the linear check (4.6), with the sample time T = the test's `every` |
| `ergostat/spec/ir.py` `Spec.loop()`, `modelquery/control.py` `loop_row` | a goal's loop and the row the Blocks view draws | reducing an existing loop (section 8); the design's diagram |
| `ergostat/marks.py` | the mark in each block | unchanged |
| `ergostat/spec/trying.py` `scratch` | a scratch project with a draft in it, for the page's model queries (`draft:`) | the pattern for the `design:` binding |
| built-in projections (`ir.py` `steptest_kind`, registered in `compile.py`); a projection's own `dashboards: {list, show}` | ergostat's objects, folded from its events, each with its pages | `ergostat.loop-design`, its list and show pages (section 9) |
| `ergostat/mcp.py` `TOOLS` | the AI's surface | the `loop_design_*` tools (7.2) |
| Design Bible components C10, C3, C1, C8, C9; B2 (a click sets a variable), B9 (`repeat: {by: QUERY}`, its first column `$row`) | the goal page's loop and response | the page (section 9) |

`ergostat simulate` answers "what will happen to my work" from the record; a loop design's test answers "how does
this loop behave" from a declared start. Both are `closed()`.

---

## 4. The simulation

### 4.1 The test run is `closed()`

The test is `closedloop.closed(spec, data, run, horizon, models=..., start=...)` with:

- **a synthetic grid**: an `ob.Data` whose grid runs from 0 (elapsed seconds, never a clock time) to the test's
  length, no readings; the start state from the stocks' `initial:` (a `Start` with nothing unknown);
- **a `_Control` subclass**, `loopdesign/test.py` `TestControl` (about 80 lines), whose `step(t)` sets, from the
  test's schedule, each input's rate (`V[flow.X]`) and each goal's setpoint (`sh.fixed[goal]`), and whose `point(i,
  t)` records r, y, e, u and the valve's flow per point;
- **the valve's model**: the new `command` form (4.3), or form `equation` when the valve's flow has one.

What is **not** taken from a record: nothing at all in the prototype (reduce reads declared values only, section 8).

### 4.2 Three gaps in `_Control`, fixed there

Both reviews found these; each makes integral action and cascades do nothing in a closed-loop run today, so they are
fixed in `_Control`, where the goal page's projection is wrong too, not only in the test:

1. **The reading counter.** An `integral` without `each:` steps once per change of `<part>.#readings`
   (`blocks.trigger_key`), which only `Engine.measure` counts (`spec/engine.py` 352). `_Control` now increments
   `G["<part>.#readings"]` once per sensor reading: once per the part's sensor `every`, else once per controller pass
   (3). Test: an integral steps in `closed()`, and a cascade's outer integral moves the inner goal's setpoint.
2. **Setting stocks.** An integral's step writes its setting stock into the signals (`Engine._integral_out`), but
   `_shadow` copies every read part from the process values V, where the setting stock is integrated from a flow with
   no equation, so a Σ reading it sees a stale value. Now: a flow that an integral targets is a **setting**, never an
   input (never given a rate by the test, never doubled as a load); after each pass the setting stock's value is
   written from G into the process state, and `_shadow` does not overwrite it. Test: a PI's Σ reads the integral's
   setting.
3. **Sampled control.** `_Control.step` runs the shadow pass on every integration substep: continuous control. The
   engine passes once per reading. Now `_Control` takes `every` (seconds; default None = today's behaviour, so
   existing callers keep their numbers apart from fixes 1 and 2) and passes only when a reading is due, the process
   integrated between; the test always gives it. Test: with `every` 5 m, the commanded u is a staircase of 5-minute
   steps.

If an existing test's numbers move because of fixes 1 and 2, that is the fix showing; the builder names each such
test in the commit message.

### 4.3 The valve, and reality

In ergostat a built-in block cannot move a flow (`check`: *"a built-in block computes a signal; it cannot move a
flow"*), so every loop design has a machine block as its valve. In the engine a machine block's command is a gate:
`Engine.due` runs it on a rising command, and the size reaches its agent only as `ERGOSTAT_COMMAND`. A person or an AI
agent reads that size and acts on it; the engine does not make it act at that rate. So the test must **assume** how
the valve's agent acts, and says so:

- **Its flow has an `equation:`**: form `equation`, reused: the equation while commanded, else 0.
- **Otherwise the new form `command`**: the flow follows the command's size (items an hour), never below 0 for a
  one-way flow, never more than its stock holds. The notes, the README and the page say: *"reviewer (a person): the
  test assumes it does what it is told at once, at the rate it is told; the engine only tells it the rate (as
  ERGOSTAT_COMMAND)"*. `Shadow.on` returns a boolean; the form needs the amount, so `TestControl` passes
  `command_of(block)[0]` to the model.

**Reality** is a key of the loop design beside `test:`, `reality:`, and it changes only the valve's model, the
sensor's and the inputs', **never the block chain**:

```yaml
reality:
  reviewer: {dead-time: 15m, most: 9, ramp: 2}   # the agent starts 15 m late, does at most 9 an hour, changes at most 2 an hour per hour
  queue: {sensor-lag: 10m}                       # the reading is 10 minutes late (a first-order lag)
  arrivals: {noise: 0.3, seed: 1}                # a seeded random part on the input
```

The `command` form applies them: the flow is the command of `dead-time` ago, clamped to `most`, its change per hour
limited to `ramp`. `adopt` never writes `reality:` or `test:`: they are what the world is assumed to be, not what the
owner builds. A `delay` or `limit` *block* in the chain is a design choice (a deliberate wait, a clamp the engine
runs), and is adopted like any block.

### 4.4 The test

Every step is tried on the same test, so steps compare. Written under `test:` (5.1) or, left out, the default:

| When | What happens | What it tests |
|---|---|---|
| 0 | stocks at their `initial:`; each input at its declared `rate:` (else 1 an hour, said) | how it starts |
| ¼ of the length | the setpoint steps **toward the harder side**: a ceiling (`<=`) down to 60% of itself (10 → 6), a floor (`>=`) up by 40%, an `==` down by 40% | **setpoint tracking** |
| ½ | each input's rate doubles | **disturbance rejection** |
| ¾ | the inputs back to their rate | recovery |
| the length | end | |

The length scales with the loop: 144 controller passes (`every` × 144: 12 h at 5 minutes), at least 8 × (θ + τ) of
the goal's `process:` when it has one. `every` is the goal's sensor period, else 5 minutes. When the goal has no input
the disturbance part is **not tested** (said), and when the setpoint is 0 its step is not tested either.

### 4.5 Scores, per kind of goal

ergostat's goals are often one-sided. `Setpoint.error` is `min(0, r − y)` for `<=` (0 on the satisfied side), and
`proportional` is `gain × |error|`: with a single one-way outflow valve this is the textbook P with an actuator that
cannot go below 0 (the valve cannot un-serve). The canonical loop keeps a ceiling for that reason: an `==` goal with
the same block would drain *harder* when the queue is below its setpoint, the wrong way (section 18, B3). Each score
is defined per kind, measured on the violating side:

| Score | `<=` ceiling (`>=` floor mirrors it) | `==` | Said |
|---|---|---|---|
| `missed` | share of the test off, as the engine judges it (setpoint, tolerance) | the same | "over its ceiling 21% of the test" |
| `offset` | the furthest past r + tolerance just before each change of the test and at its end (0 when within); once the goal is off, past r (built: see the status) | \|y − r\| there | "ends a phase 2 items over its ceiling" |
| `settles in` | after the setpoint step: until y ≤ r + tolerance for good | until within tolerance for good | "settles in 40 m" / "does not settle" |
| `rebound` | after first reaching the band: the furthest back past r + tolerance, a share of the step (going under a ceiling is met, never overshoot) | overshoot past r, a share of the step | "rebounds 30% of the step" |
| `peak` | after the load step: the furthest past r + tolerance | \|y − r\| | "peaks 3 items over" |
| `recovers in` | after the load step: until within the band for good | the same | "recovers in 1 h 10 m" |
| `swings` | crossings of y − r past the tolerance after a step, counted when 4 or more; *keeps swinging* when they last to the end (a one-sided loop's swing is a bounded limit cycle, never growing) | the same | "keeps swinging (6 times, to the end)" |
| `asks past empty` (round 5) | while the stock the valve takes from is under 1: Σ max(0, u − v) dt, what the command asks past what the valve does (an integral winding up); judged only when the rest are the same | the same | "asks 29 items more than it can take while queue is empty" |
| `effort` | Σ\|Δu\| over the test; the share of time held at a `limit` or at the valve's `most` | the same | "at the valve's most 30% of the time" |
| `valid` | no value past 10¹², no equation failed | | "ran away at 7 h" |

Beside the scores, always: *"one-sided: the controller acts only above the ceiling; below it the valve is off"*.

**The verdict** compares a step with the step before **in the same epoch** (2.): *better* when some score improved by
more than its threshold and none worsened by as much; *worse*, the other way; *mixed*, some of each (named); *the
same*, otherwise. Thresholds are absolute, so a 0 never divides: `missed` 2 points of share; `offset`, `peak` a fifth
of the tolerance (else of the setpoint's 5%); `settles in`, `recovers in` one `every`; `rebound` 5 points; `swings`
1; `effort` 10%. A **reality step** or a change to `test:` is never judged better or worse: its verdict is *the test
got harder* (or *the test changed: not comparable*), and it starts a new epoch. A worse step is recorded, never
refused.

**The order of candidates** (`next`, the program designer) is by `missed`, then `offset`, then `swings`, then
`rebound`, then `effort`: an order the page and the AI read the same way from the scores they both see. No hidden
weighted cost: neither surface is given a number the other is not.

### 4.6 The linear check (when the loop is linear)

When the design is a stock (an integrator) with an ideal valve (with or without `dead-time`), and a `proportional`
(with or without one `integral` summed in), it is *k* e^(−θs)/s with P or PI, sampled every T = `every`, and
`control/lti.py` gives its gain and phase margins and the gain where it starts to swing. It holds **only on the
violating side** (above a ceiling), and is said so: *"while the queue is over its ceiling: gain margin 1.6, it would
start to swing at a gain of about 6; below the ceiling the valve is off and the loop is not linear"*. Otherwise:
*"not linear (a relay, a limit that is reached): judged by the test alone"*. Stage 6, optional.

---

## 5. A loop design, written

### 5.1 The file

A loop design at any step is **ordinary model YAML** under one top key of its own, plus three design-only keys:

- `loop-design: NAME` in place of `name:` (so the file is never a model: `spec.read` refuses an unknown top key, and
  no `include:` glob or snapshot takes it for one);
- `test:` (4.4), `reality:` (4.3), `stand-ins:` (section 8): taken off before compiling, never adopted.

ergostat writes the current step to `loop-designs/NAME.loop-design.yaml` in the project for the owner to read and
edit; the record stays the truth (6.3). The folder is never read by `check`, `run` or `include:` (a test).

The canonical starting design for a ceiling on a stock, as `ergostat loop-design new tonight --goal queue-short`
writes it for the example (section 12):

```yaml
# loop-designs/tonight.loop-design.yaml: step 0, the canonical loop (controller, valve, process, sensor)
loop-design: tonight
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}}       # the process: a stock integrates its flows (1/s)
flows:
  arrivals: {to: queue, rate: 4}                                    # the disturbance d: no valve moves it
  served: {from: queue}                                             # the valve's flow
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1}          # r: what the loop keeps
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer,
         description: "the controller: Kp, items an hour per item over the ceiling"}
  reviewer: {type: person, ask: "Review the queue at the rate the desk tells you (ERGOSTAT_COMMAND, items an hour).",
             out: flow.served, description: "the valve: the reviewers"}
test:
  length: 12h
  every: 5m                    # the sensor's period: the controller is passed once a reading
  setpoint: {queue-short: [[0, 10], [3h, 6]]}
  inputs: {arrivals: [[0, 4], [6h, 8], [9h, 4]]}
reality: {}                    # the ideal valve: it does what it is told, at once
```

`--valve person|ai|program` sets the canonical valve's kind (default `person`); a design reduced from the model keeps
the model's own block, with its kind. The two-sided `integral` form with no leak and a person as the valve (5.2's
`add-integral`) was compiled with `ergostat check` while revising this proposal: no error.

### 5.2 The moves

Each move is a function, YAML in, YAML out, with its words and its kind:

- **design** moves change the loop (the blocks, goals, stocks and flows): what the designer builds and could adopt;
- **reality** moves change only `reality:`: a truth the design must cope with. They start a new epoch.

**In the prototype** (stages 2 and 3):

| Move | Kind | What it writes | When a designer reaches for it |
|---|---|---|---|
| `tune BLOCK.KEY=V` | design | one key of one block (`gain`, `max`, `min`, `until`, `delay`, `limits`, `alpha`, `rate`) | always first. Candidates: × 2 and ÷ 2 of the gain only, plus `tune-simc` |
| `tune-simc [tc=D]` | design | from `tuning.simc`, the process taken as an integrator *k* = 1 item per item-an-hour with θ = the reality's `dead-time` + `every`/2: P only, Kc = 1/(*k*(τc + θ)), as the proportional's `gain`; with an integral present, also its gain from τI = 4(τc + θ) (the mapping below) | the move a control engineer reaches for: one good answer with its rule said, instead of guessing |
| `add-integral BLOCK [ti=D]` | design | a setting stock `BLOCK-base`, its two-way flow `BLOCK-base-moves`, an `integral` on the same goal (`out: flow.BLOCK-base-moves`, **no `leak:`**, `limits: [0, M]` with M the proportional's `max` or the valve's `most`: anti-windup), an `expr` Σ (`in: {p: block.BLOCK, i: stock.BLOCK-base}`, `expr: "p + i"`) between BLOCK and what it commanded | P leaves an offset under a steady load (y = r + d/*K*ₚ); integral action removes it, to within the tolerance (an integral does not step inside its deadband, the goal's tolerance) |
| `add-limit BLOCK max=N [rate=R]` | design | a `limit` block after BLOCK (a clamp the engine runs); also sets every integral's `limits` upper bound to N (anti-windup) | the designer chooses a most to ask for |
| `add-delay BLOCK delay=D` | design | a `delay` block after BLOCK | a deliberate wait (rarely good: it shows why) |
| `use-onoff until=V capacity=C` | design | the controller replaced by an `onoff` (the relay with hysteresis) and an `expr` `a * C` | the simplest controller |
| `remove BLOCK` | design | the block out; what it read goes to what it commanded; a setting stock only it used goes with it | undo a part's effect |
| `dead-time PART=D`, `most PART=N`, `ramp PART=R`, `sensor-lag PART=D`, `noise FLOW=S` | reality | one entry of `reality:` | the agent takes time to start; has a most; cannot change fast; the reading is late; the load is noisy |
| `edit` | design, or reality if only `reality:`/`test:` changed | the whole design replaced by the file's YAML (or `--file`, or the MCP tool's `yaml`) | anything the catalogue does not do |
| `back-to N` | as the steps it undoes | step N's loop on the test as it is now, as a new step (nothing deleted), in this epoch (built: see the status) | undo, kept in the record |
| `reduce`, `expand` | design | section 8 | |

**The integral's gain.** ergostat's `integral` steps `setting += gain × error` once a reading, every T; the textbook
PI is u = Kc(e + (1/τI)∫e dt). So `gain = −Kc·T/τI` (negative: e is negative when the queue is over its ceiling and
more serving is wanted; the sign is taken from the valve's direction, an outflow or an inflow). With Kc 2 an hour, τI
2 h, T 5 m: gain −0.083. Said on the step: *"integral time 2 h (gain −0.083 a reading)"*.

**Later, not in the prototype:** `add-feedforward` (it must add a sensor role on the disturbance, with its period
and lag, which the test then samples and `adopt` carries: invariants 2 and 7), `smooth-measurement` (a design-side
filter), `add-outer-loop` (a cascade) and `add-inner-loop`. Fixes 1 and 2 of 4.2 are what makes a cascade work, and
they are built now; the moves wait.

Every move is checked: the YAML after it compiles with no error (warnings allowed and listed), else the move is
refused with the compiler's words and nothing is recorded. Names a move adds never collide (`desk-i`, `desk-i-2`).

---

## 6. The loop design as an object, and its history

### 6.1 The projection

A built-in projection `ergostat.loop-design` (spec/ir.py `loop_design_kind`, registered in spec/compile.py as
`steptest_kind` is), one item a loop design, folded from its events, `sealed` (only ergostat writes them, on behalf of
whoever made the step).

| Event | Data | Moves the item to |
|---|---|---|
| `loop-design.started` | `goal`, `from` (`canonical` or `model`), `yaml` (step 0), `scores`, `by`, `rung`, `path` (a reduction's expansion path) | `designing` |
| `loop-design.stepped` | `n`, `move` (`{op, args}`), `kind` (design or reality), `epoch`, `said`, `why`, `by`, `rung`, `yaml` (after), `diff` (against the step before), `scores`, `before`, `verdict`, `verdict_said`, `notes` | `designing` |
| `loop-design.adopted` | `n`, `change` (the `ergostat.model-change/ID`, stage 7) | `adopted` |
| `loop-design.abandoned` | `by`, `why` | `abandoned` |

Fields: `goal`, `from`, `step` (newest n), `epoch`, `steps` (folded `append`, bounded at 200: each step's `n`,
`said`, `kind`, `epoch`, `by`, `rung`, `verdict`, `verdict_said` and its scores, not its YAML), `best` (the n of the
best step **in the current epoch**, by 4.5's order), `scores`, `change`. Only steps made are recorded: the candidates
`next` and `auto` try are never events.

### 6.2 Who made it, and its rung

`by` is derived, never claimed:

- **the page**: the person signed in (`webaccess.who`); a public reader may not step (refused, as every write);
- **MCP**: the agent the session declares (an agent under the model's `agents:` takes its kind's rung), else *"an AI
  agent (undeclared)"*, rung AI;
- **the CLI**: the owner (a person), unless `--by NAME` names an agent the model declares under `agents:`; any other
  `--by` is refused;
- **the program designer**: *"ergostat loop-design auto"*, a program.

Invariant 4: every step shows its maker's rung, never just "agent". The record of a design is also the record of who
designs well, by rung.

### 6.3 Replay, and the file

The record is the design: step N's YAML is in its event. `ergostat loop-design play NAME` prints each step's line,
its scores and a text sketch of y; the page's steps table sets `$version` and every panel redraws as it was. Plots
are tried again from the step's YAML (the same YAML and test give the same run), cached by (design, n). `show` says
when the file differs from the newest step (*"edited since step 4: `ergostat loop-design step NAME edit` records
it"*).

---

## 7. The ways to make a step

All go through one function, `loopdesign.step(p, name, move, args, by, why)`: apply the move, compile, run the test,
score, judge, record `loop-design.stepped`, rewrite the file. **One verb set on every surface:**

| Verb | CLI | MCP tool | Page |
|---|---|---|---|
| new | `loop-design new NAME --goal G [--reduce] [--valve KIND]` | `loop_design_new` | the list page's **New** (goal and name typed) |
| list | `loop-design list` | `loop_design_list` | the list page |
| show | `loop-design show NAME [--step N] [--json]` | `loop_design_show` | the page itself |
| next | `loop-design next NAME [--part BLOCK]` | `loop_design_next` | *What you could do next* |
| step (any move, any arguments) | `loop-design step NAME MOVE [ARGS] [--why]` | `loop_design_step {name, move, args, why}` | **Make this step** on a candidate, or the move typed in the CLI's words |
| edit | `loop-design step NAME edit [--file]` | `loop_design_step` with `move: edit, yaml` | not on the page in the prototype: a YAML editor would be a new component; the page says *"edit the file, or ask through the CLI"* |
| back | `loop-design back NAME N` | `loop_design_back` | a step's **Back to this step** |
| reduce, expand | `loop-design step NAME reduce`, `loop-design expand NAME` | `loop_design_step` with `move: reduce`, `loop_design_expand` | **Put back the next part** |
| play | `loop-design play NAME` | `loop_design_play` | the steps table and the small multiples |
| auto | `loop-design auto NAME [--steps N]` | not a tool: an AI designs by stepping | not on the page in the prototype |
| adopt | `loop-design adopt NAME --print` (stage 7: as a model change) | **none**: adopting adds roles to the model, which is designing the system, the owner's or the Supervisor's (invariant 3) | not in the prototype |

Each step an AI makes is tried and judged before its answer comes back, so it designs by the loop a person does. The
answers carry the scores and verdict in words and numbers, the same as the page shows.

**The program designer** (`auto`, rung program, run only when asked: invariant 12) tries every **design** candidate
`next` offers, makes the best by 4.5's order when it is better than now, and stops when none is, or after N steps. It
never offers or makes a reality move, never `edit`s, never changes `test:`: it cannot make the test easier. Recorded
`by: ergostat loop-design auto (program)`.

---

## 8. Reduce and expand an existing loop

`ergostat loop-design new backlog --goal backlog-low --reduce` reads the model's own loop for the goal (`Spec.loop`,
the blocks between controller and valve in order) and writes:

- **step 0, the primitive**: the goal; its stock with every flow (an input at its **declared** `rate:`, else 1, said:
  no record is read in the prototype); the controller as written when it is a built-in; the valve (the model's own
  machine block with its kind, its flow; form `equation` when its flow has one, else `command`, the ideal assumption,
  said); the sensor (`manual: true`, `every` its period).
- **a machine block that both decides and moves the flow** (an AI or person block with `out: flow.X` and a goal): one
  part, never split into a controller and a valve. It is run by its declared law (`law:` params, `BlockModel` form
  `law`: *declared*, never identified) when it has one; otherwise the test cannot run it, and `new` says so and offers
  `--stand-in`: a `proportional` (gain 1) in front of it, ideal. Every stand-in is listed in the YAML under
  `stand-ins:` with its basis (*"stand-in for triage (AI agent): the test cannot run an agent; gain 1, a guess"*):
  invariant 11 in the file, not only in notes; never adopted.
- **the expansion path**, on `loop-design.started` as `path`: each built-in the reduction left out, in the loop's
  order, as a design move with the model's own values (the example's backlog loop: `add-limit pctl max=3`, then
  `add-delay lim delay=15m`). These are controller-side blocks the owner wrote (a clamp and a wait the engine runs),
  so they are design moves and adoptable, not reality.

`expand` makes the next one, tried and judged like any step. A reduction never changes the model; what it could not
carry (a block's runs, items, leases) is said in its notes. Identified values (a valve's dead time from the record,
its 95th-percentile rate as `most`) are later, once reduce reads the record; then they come in as reality steps,
marked identified with their basis.

---

## 9. The page (configuration only; the mockup pending the owner's approval)

**Its address.** No new default dashboard and no reserved name: a loop design is an item of the built-in
projection `ergostat.loop-design`, at the address `spec/routes.py` already gives a built-in projection's item, and
the projection carries its own `dashboards: {list: loop-designs, show: loop-design}` (the mechanism `lib/pages.ts`
names: "a projection's own `dashboards: list:` and `show:`"), so its list and its show page are those two dashboards in
`lib/designs/current.json`. The builder reads the exact address from `/api/route-table` and puts it in the README; a
routes test checks it. On the show page `$item` is the design's id; the page binds `$design` from it and `$slice` to
`goal G` (its goal), as the item page binds its own.

**Variables:** `version` (`values: none`, `default: latest`, title "Step"); `part` (`values: none`).

### 9.1 The mockup (text; pending approval)

```
+--------------------------------------------------------------------------------------------------+
| head (C8 document, fields; the item's own, no binding): "tonight: designing queue-short's loop ·  |
|  step 4 of 6 · by the owner (person) · mixed: settles at its ceiling now, swings 4 times"         |
+--------------------------------------------------------------------------------------------------+
| 1  The loop (C10 diagram, layout: row)            | 2  How good it is (C1 table)                   |
|  r → Σ → Kp → Σ → reviewer (person) → Σ ← d → 1/s |  score     now          step before           |
|          ↑ Ki z/(z−1)                sensor ←     |  missed    21%          54%                   |
|  click a block: sets $part                        |  offset    within       1 item over           |
|                                                   |  one-sided: acts only above the ceiling       |
+--------------------------------------------------------------------------------------------------+
| 3  What it does on the test (C3 time chart, mode: response, x: elapsed; the step before light ink)|
|   y, r with its band | e | u ; marks: "ceiling 10 → 6" at 3 h, "arrivals ×2" at 6 h, back at 9 h  |
+--------------------------------------------------------------------------------------------------+
| 4  What you could do next (C1 table, answer: loop-design)                    [move: ______ ] [Try]|
|  move                          kind     missed     offset     swings                              |
|  Raise desk's gain 4 → 8       design   21 → 9%    0 → 0      no → yes   [Make this step]         |
|  Tune by SIMC (θ 17.5 m)       design   21 → 15%   0 → 0      no → no    [Make this step]         |
|  The reviewers' most: 9/h      reality  the test gets harder             [Make this step]         |
+--------------------------------------------------------------------------------------------------+
| 5  The steps (C1 table; click sets $version)       | 6  The design at this step (C8 document,     |
|  n  step              by      rung    epoch verdict|    code)                                      |
|  0  canonical loop    owner   person  1     —      |                                              |
|  1  gain 2 → 8        owner   person  1     better |                                              |
|  2  15 m start        owner   person  2     harder |                                              |
+--------------------------------------------------------------------------------------------------+
| 7  Every step (C3 time chart, repeat: {by: steps}, y and r only, small multiples, 6 to a row)     |
+--------------------------------------------------------------------------------------------------+
| 8  The process (C9 dynamics, spark: level)  — folded by default                                   |
+--------------------------------------------------------------------------------------------------+
```

### 9.2 The panels (a sketch: each is run through `spec/dashboards.py` when built, and changed where it says no)

```yaml
title: A loop design
variables:
  version: {values: none, default: latest, title: Step}
  part: {values: none, title: Part}
panels:
  - id: head                    # the item's own fields: no design binding (a scratch project has no record)
    kind: document
    query: {model: "item $item | show name, goal, step, verdict said, by, rung | as document"}
    draw: {format: fields, layout: row, name: name}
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
  - id: test
    name: What it does on the test
    size: full
    query:
      - {id: now, model: "$slice | simulate | show r, y, e, u | as series", design: $design, version: $version}
      - {id: before, model: "$slice | simulate before | show y, u | as series", design: $design, version: $version}
      - {id: marks, model: "$slice | simulate | marks | as table", design: $design, version: $version}
    draw: {mode: response, x: elapsed, series: {before: {ink: light}}, marks: {query: marks, label: said}}
    axis: share
  - id: next
    name: What you could do next
    size: full
    query: {model: "$slice | candidates $part | as table", design: $design, version: $version}
    draw: {answer: loop-design, columns: [said, kind, missed, offset, rebound, swings, verbs],
           empty: "No move left in the catalogue for this part."}
  - id: steps
    name: The steps
    size: m
    query: {model: "item $item | field steps | as table"}
    draw: {columns: [n, said, by, {name: rung, format: rung}, epoch, verdict], answer: loop-design}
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
        repeat: {by: {model: "item $item | field steps | show n | as table"}}   # B9: its first column is $row
        query: {model: "$slice | simulate | show r, y | as series", design: $design, version: $row}
        draw: {mode: response, x: elapsed}
  - row: The process
    collapsed: true
    panels:
      - id: dyn
        size: full
        query: {model: "$slice | as dynamics", design: $design, version: $version}
        draw: {spark: level}
```

`candidates $part` is the new step's own argument: an empty value means every part, defined by the step itself, not
by how an unset variable filters. The binding stays per panel rather than once on the dashboard because the head and
the steps must not carry it (they read the item from the record, which a scratch project does not have).

### 9.3 What the page needs that is not there yet

All in the Bible proposal ([loop-design.md](../bible/proposals/loop-design.md)), reviewed there (its section 6):

1. the **query binding** `design:` and `version:` beside `model:` (as `draft:` is), served by a scratch project
   holding the design at that step; without a binding, `simulate` and `candidates` answer empty, said;
2. four model-query expand steps: `simulate` (and `simulate before`), `scores` and `marks` after `simulate`, and
   `candidates [PART]`;
3. C3 options: `x: elapsed` (an S1 answer whose x is a number of seconds, as frequency answers' x is a number of Hz,
   drawn as elapsed time), and a series' `ink: light`;
4. the action set `loop-design` in `spec/dashboards.py` `ANSWERS`, posting to `POST /api/loop-design/NAME/VERB`
   (verbs `make`, `step` with a typed move, `back`, `expand`): a write endpoint a panel calls, named as such.

The page is built in stage 4, after the Bible proposal's review (done by this workflow: its section 6).

### 9.4 Screenshots

At 1280 wide, light and dark, beside the mockup: the example's `tonight` (on a copy of `examples/loop-design`), and a
design reduced from one goal of a copy of `examples/aws-sim` (`loop-design new x --goal G --reduce`, AI off), to show
the page works on a real model's loop, as CLAUDE.md asks.

---

## 10. Adopting a design

`ergostat loop-design adopt NAME [--step N] --print` prints the YAML of the design's blocks, and the stocks, flows and
goals it added, as a diff against the model's loop, for the owner to paste. Never written: `test:`, `reality:`,
`stand-ins:`. It warns when the target valve is a machine block that only gates (a `program` that ignores
`ERGOSTAT_COMMAND`) and the design depends on the command's size: *"reviewer is told a rate; the design assumes it
serves at that rate: make sure its ask or program reads ERGOSTAT_COMMAND"*.

Stage 7 (if time): adopt as an `ergostat.model-change` of kind `loop-design`, through `modelwrite.write` and the
model's `accept:`; only the owner (CLI) or the Supervisor may adopt.

---

## 11. The worked example (illustrative numbers)

The example model (section 12) is a review desk: items arrive (`arrivals`, about 4 an hour), wait in `queue`, and are
reviewed (`served`) by the reviewers (people). The owner wants the queue kept at 10 or under.

| n | Step (move) | Epoch | What the test shows (illustrative) | Verdict |
|---|---|---|---|---|
| 0 | `new tonight --goal queue-short`: P, gain 2, the ideal valve | 1 | the queue settles at 12, not 10: P leaves an **offset** under a steady load (y = r + d/*K*ₚ = 10 + 4/2) | — |
| 1 | `tune desk.gain=8` | 1 | settles half an item over: within the tolerance | better |
| 2 | `dead-time reviewer=15m` (reality: a reviewer takes 15 minutes to pick up) | 2 | it **keeps swinging**: *K*θ = 8 × ¼ h = 2, past π/2, the textbook limit for an integrator with dead time (sampling adds T/2 more) | the test got harder |
| 3 | `tune desk.gain=4` | 2 | swings die out (*K*θ about 1.2 with sampling), but the offset is back: 1 item, 2 under the doubled load | mixed |
| 4 | `tune-simc` then `add-integral desk ti=2h` (SIMC: τc = θ = 17.5 m, Kc ≈ 1.7, τI ≈ 2.3 h) | 2 | slower, no swing, settles within the tolerance under the steady load and under the doubled one. After the load falls at 9 h the integral holds (a ceiling's error is 0 below it): u stays high and the queue empties: said | better (then better) |
| 5 | `most reviewer=9` (reality: 3 reviewers × 3 an hour) | 3 | at its most while arrivals are doubled; the integral's limits keep it from winding up; recovers after 9 h | the test got harder |
| 6 | `auto tonight --steps 3` | 3 | tries every design candidate from step 5, makes the best, stops when none is better; never touches `reality:` | better, or "nothing better: stopped" |

Then reduce and expand on the model's own backlog loop (`pctl` → `lim` → `dl` → `clerk`):

```sh
ergostat loop-design new backlog --goal backlog-low --reduce   # step 0: pctl → clerk; lim and dl left out
ergostat loop-design expand backlog                             # step 1: the limit back: max 3 an hour
ergostat loop-design expand backlog                             # step 2: the 15-minute delay back: watch it swing
```

---

## 12. The example the owner runs: `examples/loop-design/`

```
examples/loop-design/
  README.md            # the commands of sections 1 and 11, the page's address, what each score means, the ideal
                       # valve's assumption in plain words, cost: none
  ergostat.yaml        # the review desk (below)
  AGENT.md             # a brief for an AI agent designing through MCP (optional)
  loop-designs/        # empty until `loop-design new`
```

```yaml
name: review-desk
purpose: A review desk and a backlog, to design loops on step by step (docs/proposals/designing-loops-step-by-step.md)
stocks:
  queue: {unit: items, initial: 4, sensor: {manual: true}, description: "items waiting for review"}
  backlog: {unit: items, initial: 2, sensor: {manual: true}, description: "items waiting to be filed away"}
auxiliaries:
  wait: {unit: h, equation: "stock.queue / MAX(flow.served, 0.5)", driven-by: [+stock.queue, -flow.served],
         description: "how long an item waits, by Little's law"}
flows:
  arrivals: {to: queue, rate: 4, description: "items arriving for review, about 4 an hour"}
  served: {from: queue, description: "items reviewed"}
  filed: {to: backlog, rate: 3, description: "items to file, about 3 an hour"}
  cleared: {from: backlog, description: "items filed away"}
goals:
  queue-short: {stock: queue, hold: "<= 10", tolerance: 1, description: "at most 10 waiting"}
  backlog-low: {stock: backlog, hold: "<= 5", description: "at most 5 to file"}
blocks:
  desk: {type: proportional, goal: queue-short, gain: 2, max: 30, out: block.reviewer,
         description: "asks for more reviewing the further the queue is over 10"}
  reviewer: {type: person, ask: "Review the queue at the rate the desk asks (ERGOSTAT_COMMAND, items an hour).",
             out: flow.served, description: "the reviewers (the valve)"}
  pctl: {type: proportional, goal: backlog-low, gain: 0.5, max: 8, out: block.lim,
         description: "asks for filing the further the backlog is over 5"}
  lim: {type: limit, in: block.pctl, max: 3, out: block.dl, description: "at most 3 an hour asked"}
  dl: {type: delay, in: block.lim, delay: 15m, out: block.clerk, description: "the ask waits 15 minutes"}
  clerk: {type: person, ask: "File the backlog at the rate asked (ERGOSTAT_COMMAND, items an hour).",
          out: flow.cleared, description: "the clerk (the valve)"}
```

Each part has a `description:`, so the existing tests that run every example (`tests/test_dynamics_view.py`'s
`examples/**/ergostat.yaml`, `tests/test_graph_cli_web.py`) take it without new craft-note failures; stage 5 runs
them. The engine runs it with nothing to do: its sensors are manual and its valves are people, asked only when a
reading puts a goal off (stage 5 checks `ergostat run --foreground` starts clean on a copy).

---

## 13. What is new, file by file

| File | New or changed | What |
|---|---|---|
| `ergostat/numbers/closedloop.py` | changed | 4.2's three fixes; `every` on `_Control` |
| `ergostat/numbers/blockmodels.py` | changed | form `command` with `dead-time`, `most`, `ramp` |
| `ergostat/loopdesign/file.py` | new | read and write the file; split `loop-design:`, `test:`, `reality:`, `stand-ins:`; compile; the test's defaults |
| `ergostat/loopdesign/test.py` | new | `TestControl` and the synthetic grid: a thin adapter over `closed()` |
| `ergostat/loopdesign/scores.py` | new | 4.5's scores per kind of goal, the verdict, the epochs, the order |
| `ergostat/loopdesign/moves.py` | new | 5.2's prototype moves; `candidates` |
| `ergostat/loopdesign/reduce.py` | new | section 8 |
| `ergostat/loopdesign/__init__.py`, `record.py` | new | `new`, `step`, `show`, `next_moves`, `back`, `expand`, `auto`, `play`, `adopt --print`; events and the file |
| `ergostat/spec/ir.py`, `compile.py` | changed | `LOOP_DESIGN`, `loop_design_kind()` with its `dashboards: {list, show}`, registered |
| `ergostat/cli/loopdesign.py`, `cli/__init__.py` | new, changed | `ergostat loop-design ...` |
| `ergostat/mcp.py` | changed | the `loop_design_*` tools |
| `ergostat/modelquery/rows.py`, `parse.py`, `complete.py` | changed | `simulate`, `simulate before`, `scores`, `marks`, `candidates` |
| `ergostat/query/engine.py`, `spec/dashboards.py` | changed | the `design:` / `version:` binding (and its cache key); `ANSWERS += ("loop-design",)` |
| `ergostat/web/loopdesign_api.py`, `web/server.py` | new, changed | `POST /api/loop-design/NAME/VERB` |
| `ergostat/web/ui/src/lib/designs/current.json` | changed | the dashboards `loop-designs` and `loop-design` |
| `ergostat/web/ui/src/lib/timechart.ts` and C3's series drawing | changed | `x: elapsed` (axis, readout, crosshair; `SHARED_AXIS` kept to panels of the same clock) and `ink: light` |
| `docs/SPEC.md`, `NOTES.md` | changed | a section *Designing a loop*; the words of section 2, built as a prototype ahead of approval |
| `docs/stories/16-designing-a-loop-step-by-step.md` | new (with this revision) | the user story |
| `examples/loop-design/` | new | section 12 |

The engine itself does not change; `closedloop` does (4.2), and every closed-loop projection gains the fixes.

---

## 14. Tests

All with `ai: false` or a fake AI, no sleeps, each in seconds (`scripts/in_container.sh uv run python -m pytest -q
FILES`):

- `tests/test_closedloop_control.py` (stage 1): an integral steps in `closed()`; a Σ reads the integral's setting, not
  the stepped stock; a setting flow is never given a rate as an input; with `every` the command is a staircase; a
  cascade's outer integral moves the inner goal's setpoint; without `every` the existing numbers hold (except as 4.2
  says).
- `tests/test_loop_design_test.py` (stage 1): the canonical loop's test is deterministic; P on a stock settles at r +
  d/*K*ₚ within 2%; doubling the gain halves the offset; with `dead-time` and *K*θ past π/2 it keeps swinging to the
  end (a bounded limit cycle, not growing), with *K*θ below 1 it does not; P + integral (no leak) settles within
  the tolerance; `most` holds the flow at its most and the integral's limits stop wind-up; the `command` valve never
  drains below 0; an `equation:` valve runs only while commanded; scores per `<=`, `>=`, `==`; no input: "not
  tested".
- `tests/test_loop_design_moves.py` (stage 2): each prototype move's YAML compiles with no error; `remove` closes the
  chain; names never collide; a refused move records nothing; `back-to` equals step N's YAML; `tune-simc`'s gains
  equal `tuning.simc`'s; reality moves change only `reality:`.
- `tests/test_loop_design_record.py` (stage 3): new plus three steps fold into one item; epochs and `best` within the
  epoch; a reality step's verdict is "the test got harder"; `by` derived for the CLI owner, a declared agent, an
  undeclared MCP caller and `auto`; `--by` of an undeclared name refused; the file rewritten each step and `edit`
  recorded with its diff; `check` and `run` ignore `loop-designs/`; `auto` never makes a reality move and records
  only the steps made.
- `tests/test_loop_design_reduce.py` (stage 3): the backlog loop reduces to pctl → clerk with path `[limit, delay]`;
  expanding twice gives the model's blocks; a deciding-and-acting machine block stays one part; a stand-in is listed
  under `stand-ins:`.
- `tests/test_loop_design_cli.py`, an MCP test (stage 3): section 11's commands end to end in a temporary project; a
  fake AI (scripted `loop_design_step` calls through the MCP handler) leaves its steps with its `by`.
- `tests/test_loop_design_query.py` (stage 4): with the binding, `simulate | show r, y, e, u | as series` answers four
  series with roles and a numeric x in seconds; without it, empty and said; `simulate before` at step 0 empty and
  said; `candidates` rows carry `verbs`, `part`, `kind`; `scores` rows equal `show --json`'s; the route table gives
  the design its address.
- The page (stage 4): `tests/test_react_pages.py` gains the list and the show page; `npm run check`; `npm run build`.

Live AI: none needed. A short live check of `AGENT.md` with the real Claude CLI (haiku, at most 10 tool calls, about
$0.20) is allowed under the $3 cap, its cost said in the README; not required.

---

## 15. The build plan (one agent, about 6 hours)

Each stage ends with its tests passing and a commit pushed, so main always works and the owner has something to run
after each stage.

| Stage | Time | Builds | Done when |
|---|---|---|---|
| 1 | 90 min | 4.2's fixes in `closedloop`; form `command` with reality; `loopdesign/file.py`, `test.py`, `scores.py` | `test_closedloop_control.py`, `test_loop_design_test.py` |
| 2 | 50 min | `moves.py`: tune, tune-simc, add-integral, add-limit, add-delay, use-onoff, remove, the five reality moves, edit, back-to; `candidates` | `test_loop_design_moves.py` |
| 3 | 70 min | the projection, `record.py`, `__init__.py`, `reduce.py` (declared only), `cli/loopdesign.py` (every verb of section 7), the MCP tools | the worked example runs from the CLI in a temporary project; record, reduce, CLI and MCP tests. **The owner can design from the CLI tonight from here** |
| 4 | 100 min | the binding, the expand steps, C3's `x: elapsed` and `ink: light`, the action set and its endpoint, the two dashboards on the projection | the show page renders a design; Make this step works; browser smoke test; `npm run check`, `npm run build` |
| 5 | 30 min | the example's README and `AGENT.md`; the existing example tests; screenshots (9.4) | the README's commands work as written |
| 6 | 10 min | `docs/SPEC.md`, NOTES.md, the Bible proposal's status (built) | |
| 7 (if time) | | the linear check (4.6), adopt as a model change | each with its test |

**If late, cut in this order:** stage 7; the *Every step* strip; the page's typed move box (the buttons stay);
`use-onoff`; then the page's candidates table (the CLI's `next` stays). Never cut a test, and never cut 4.2's fixes.
The two reviews put the whole at two to three days; this plan is one day because it builds less than the first draft
(four moves fewer, feedforward and cascades' moves later, reduce without the record, no adopt as a model change) and
reuses `closed()` instead of writing a simulator. If stage 4 is not done by the time the owner is back, the CLI and the
MCP tools are the prototype, and the page is the next session's.

---

## 16. Open questions, each decided (the owner may overrule any)

1. **Is a loop design the model, or beside it?** *Beside it*; it changes the model only by adopt.
2. **YAML first, or the page first?** *Both, one record.* The record is the truth; the file is a copy the owner may
   edit and record with `step edit`.
3. **Why a catalogue of moves?** Each is a textbook composition that compiles and wires itself, and can be tried
   before it is chosen: *see what each would do before choosing*. Free editing stays (`edit`).
4. **What is simulated against what?** One fixed test per design; changing it starts a new epoch, *not comparable*.
5. **Ideal valve, or identified from the record?** *An assumption, said, in the prototype* (no record is read);
   identified models come with reduce reading the record, later, as reality steps marked identified.
6. **Who may make a step?** Anyone who may use the page or the CLI, an AI through MCP; `by` derived (6.2). A step
   never acts on the world, so nothing is held for approval. Only the owner or the Supervisor adopts.
7. **Is the program designer a built-in agent (invariant 12)?** *No*: it runs only when asked, and says it was a
   program.
8. **Should design steps feed the ladder?** *Not in the prototype*; the record already holds who made which step.
9. **The words?** *Loop design* everywhere (section 2).
10. **Continuous or sampled?** *Sampled*, once a reading (4.2 fix 3); the linear check uses the sample time.
11. **How long may a try take?** The closed loop's own bounds (`MAX_STEPS`); `next` tries at most 40 candidates and
    says "not tried (over the budget)" for the rest, never silently.
12. **A step that makes it worse?** Recorded, never refused. A reality step is never "worse": the test got harder.

---

## 17. What this does not do

- It does not run a design in the engine or touch the world.
- It reads nothing from the record in the prototype.
- It does not replace the goal page's control analysis (`/api/loop-control`): that reads the record; this designs.
- It adds no component and no data shape to the Design Bible; it does change the query surface (9.3).

---

## 18. Reviews answered

Two reviews of the first draft (6d8d7aab6): A (control and model fit) and B (buildability and fit with the code). Each
finding, and where it went.

**Review A**

1. *A second simulator.* Agreed: the test is `closed()` with a thin `_Control` subclass (4.1); `bench.py` is gone.
2. *Integrals never step without the reading counter.* Agreed, fixed in `_Control` (4.2 fix 1), tested.
3. *Setting stocks, setting flows as inputs, continuous control.* Agreed, all three in 4.2 (fixes 2 and 3), tested.
4. *The ideal valve is not engine semantics.* Agreed: it is the new form `command`, said everywhere to be an
   assumption about the agent (4.3), and adopt warns (section 10). Defaulting a reduced valve to its identified model
   needs the record, which the prototype does not read (B11); it is the default once reduce reads the record (8, 16.5).
5. *Reality written as controller blocks.* Agreed: reality is the `reality:` key, applied to the valve's model, the
   sensor and the inputs, never the chain, never adopted (4.3). The backlog loop's `lim` and `dl` are the owner's
   own controller blocks, so their expansion is design moves (8).
6. *`best` and auto across worlds.* Agreed: epochs (2, 4.5), `best` within the epoch, a reality step's verdict "the
   test got harder", auto never makes reality moves (7). Reality is not a block, so `remove` cannot remove it.
7. *Scores assume two-sided regulation.* Agreed: scores per kind of goal (4.5), the setpoint stepped toward the harder
   side, "not tested" when there is nothing to test, the one-sided note beside the scores, the linear check on the
   violating side only (4.6), "keeps swinging" as a bounded limit cycle (14).
8. *Thinner than ergostat's own control.* Agreed: `tune-simc` (5.2); the linear check with T = `every` (4.6); the
   Ki ↔ τI mapping said (5.2); `add-integral` writes no leak and sets the integral's limits; `add-limit` sets them
   too (anti-windup). The worked example now reaches PI through SIMC (11). The machine-block `law` form is for a
   controller that is a machine block; the prototype's controllers are built-ins, so the Σ idiom stays, with its
   mapping said.
9. *The valve's kind and rung.* Agreed: the example's valves are `type: person` with `ask:` (12); `--valve KIND`
   (5.1); the diagram shows each machine block's kind (1, 9.1).
10. *`law` is declared, not identified; deciding-and-acting blocks.* Agreed: corrected (8); such a block is one part;
    stand-ins listed under `stand-ins:` in the YAML, never adopted.
11. *Surfaces not at parity; `--by` forgeable.* Agreed: one verb table (7); `by` derived (6.2); no adopt tool, and why.
    Two gaps stay, said: `edit` on the page (a YAML editor is a new component) and `auto` on the page.
12. *Feedforward measures without a sensor.* Agreed: out of the prototype; when built it adds a sensor role (5.2).
13. *`simulate` without a binding.* Agreed: it answers empty without a binding, said (9.3; Bible proposal 3).
14. *The Bible proposal understates.* Agreed: elapsed time is S1's existing numeric x, drawn by a C3 option `x:
    elapsed`; the endpoint and query steps are named as a change to the query surface; the step before is drawn in a
    light ink, not dashed (Bible proposal, revised).
15. *The page process.* Agreed: the story is written (docs/stories/16); the mockup is marked pending; screenshots on
    the example and on an aws-sim copy (9.4).
16. *Words collide.* Agreed: `loop-design` everywhere (2).
17. *The file needs a guard.* Agreed: `loop-design:` in place of `name:`, a `.loop-design.yaml` suffix, a test that
    `check`, `run` and `include:` ignore the folder (5.1, 14).
18. *Numbers and plan.* Agreed: numbers marked illustrative (top, 11); re-planned in A's order (15).
19. *Smaller points.* Absolute thresholds (4.5); no hidden cost on either surface, an order instead (4.5); the test's
   length scales with the loop (4.4). Binding once at the dashboard: not done, because the head and steps panels must
   not carry it (9.2).

**Review B**

1. *Reuse `closed()`.* Agreed (4.1), as A1.
2. *`#readings` and setting stocks.* Agreed (4.2), as A2 and A3.
3. *The one-sided goal.* Partly. The scores are now defined per kind of goal, the integral has no leak, the linear
   check is restricted, and the worked example is re-derived. The canonical example stays a ceiling: ergostat's
   `proportional` is `gain × |error|`, so with one outflow valve an `==` goal would drain harder below the setpoint,
   the wrong way; a ceiling with an outflow valve is the textbook P whose actuator cannot go below 0 (4.5).
4. *The ideal valve needs a new form.* Agreed: form `command`, with a test, in stage 1; said as an assumption; adopt
   warns (4.3, 10).
5. *The address work.* Agreed, and took the second way: no new default address; the design is an item of a built-in
   projection with its own `list` and `show` dashboards (9); a routes test.
6. *The panel YAML.* Agreed: the head has no binding; `$row` is B9's (dashboards.py: "its first column $row");
   `candidates $part` defines its own empty case; the scores' columns are the Bible proposal's; the YAML is labelled a
   sketch, run through `spec/dashboards.py` when built (9.2).
7. *Four hours is not credible.* Agreed in part: re-planned to about 6 hours by building less, with the CLI and MCP
   usable after stage 3 and the page last (15). The page is kept in today's plan because the owner asked for a
   working prototype built completely; it is the first thing to slip, and the plan says what remains if it does.
8. *Building ahead of Bible approval.* The owner's instruction of 2026-12-04 allows building ahead; the Bible
   proposal's review section now holds both reviews' verdicts before stage 4 starts, and the endpoint is named.
9. *Name collisions.* Agreed: no "bench", "trial" or bare "design"; `loopdesign/`, `ergostat loop-design`, "the test"
   (2).
10. *SIMC for tune.* Agreed: `tune-simc`, and `tune`'s candidates cut to the gain × 2 and ÷ 2 (5.2).
11. *Reduce reads the record.* Agreed: declared values only in the prototype, said (8).
12. *The example joins globbed tests.* Agreed: every part has a description; stage 5 runs those tests (12).
13. *Smaller points.* Only steps made are recorded (6.1); the folder is never included (5.1); a reality step says "the
    test got harder" (4.5); the cascade test depends on 4.2's fix 1 and is in stage 1 with it (14).
