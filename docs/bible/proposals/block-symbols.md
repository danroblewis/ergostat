# Proposal: what is written inside a block (the Blocks view's symbols)

> **Status: ACCEPTED (owner, 2026-12-04), revision 2.** The owner decided the review's two questions (section 10):
> a resident is *f*(*x*, ·) with its reset and *x*<sub>0</sub>, and Σ *f*(*e*<sub>k</sub>) is kept for a block that
> really integrates; and the box holds both the mark and the `function:` word, mark first. It is now part of the Design
> Bible (C10's own, *What is written inside a block*, and the Bible's *The owner's decisions (2026-12-04)*). **Nothing
> is built yet.** The first build is section 11. Revision 1 (ba5246c96) was reviewed "approve with changes" (section
> 9, 17969b642, kept as written). Revision 2 makes each of the review's changes, and the table below says where. By the
> Bible's 4.4 this adds **no component and no shape**: one field on S7 (`mark`, a maths tree) and how C10 draws it.

| The review's change | Where revision 2 makes it |
|---|---|
| 1. The resident is *f*(*x*, ·) with reset and *x*<sub>0</sub>, not ∫ | 3.5, 3.6, 5.1; the owner's decision 1 |
| 2. An agent that integrates is Σ *f*(*e*<sub>k</sub>), with *K*<sub>i</sub> only when `gain:` declares it | 3.1, 3.5, 3.6, 5.6 |
| 3. The discrete form stays in the box when the block is sampled, and `filter` is in *z* | 3.1, 5.2, 5.4 |
| 4. A decision is *f̂*(·) ∈ {*k*}, not a lookup | 3.5 |
| 5. A sign goes on a linear mark only, and is the row's | 4 |
| 6. An AI run's hover does not say "memoryless" | 3.5 |
| 7. The server's sketch table is corrected with the port, and `rate:` is "rate limit" | 3.2, 11.1 |
| The loop faults (valves under *d*, parallel actuators in series, parts left out of the row) | 1.3, 11.3 (a separate change, before 5.1 is shown as the result) |
| `mark` as a maths tree, not `tex` strings; hats and subscripts as positioned tspans | 4, 11.2 |
| `verb()` never cuts a word | 11.1 |
| `function:` moving out of the box would reverse a recorded decision | the owner's decision 2: it stays inside, under the mark (4) |
| The caption band: no fourth item; at small zoom, the name before the mark | 4 |
| Marks for `external` with no law, `judge`, `budget`, collectors, the `keep-*` relay | 3.5 |
| The first build scoped as the port, then `mark`, then the rest later | 11 |
| Risks: a mark as a claim, flapping, the two drawings in step, fonts in Export SVG | 4, 11.2 |

The owner, 2026-12-04: *"If there are some fancy symbols for integrator blocks I would really like to see that on our
AI blocks that are serving as integrators."* And: *"If there are other symbols we can use for controllers, or some
way to assume math symbols, I know we already have some but I really don't know when or how they show up, but I want
to see more of them."*

The marks, drawn at twice a block's size ([block-symbols/marks.svg](block-symbols/marks.svg); revision 2's: the
resident, the integrating agent and the decision redrawn):

![The marks](block-symbols/marks.svg)

## 1. What exists today, and when each symbol shows (as of `b8ebef585`)

Two drawings write something inside a block, and **they decide it in two different ways**. This is the main reason the
symbols seem to come and go.

- **The whole control system** (the Diagrams page's *Blocks · what is controlled*, `$system | as control`, and every
  Blocks panel without `layout: row`). The server decides what goes inside each block: `ergostat/blockdiagram.py`,
  `_Diagram.block_fn` for a block, and `integrator`, `siso`, `mimo`, `need` (sensors), `samplers` and `one_input`
  (the sampler, hold and dead band it adds) for the rest. The page draws what it is sent:
  `components/diagram/Blocks.tsx`, `BlockBody`.
- **One loop as a row** (`layout: row`: a goal's page, an agent's page, the Query page's loops, the Overview's
  *Control loops*). The server decides what goes inside each block in `ergostat/modelquery/control.py`, `_block`
  and `loop_row`. The page draws it with `Blocks.tsx`, `LoopRow` and `Box`.

### 1.1 The whole control system (blockdiagram.py)

A block shows **either** a symbol (`fn.sym` with its subscript and argument, and an expression under it in small
type) **or** a word (`fn.name`). The rule is linear or not: a part with a transfer function gets a symbol, and
anything else gets its **own name** written inside. Its caption, in the band at the top, says *name · kind · rung*
(`bdCaption`).

| What the model has | When | Inside the block today | Expression under it |
|---|---|---|---|
| a stock with flows | always | *P*<sub>stock</sub>(*s*) | `1/s` |
| a goal with `process:` | declared, or accepted from `identify` | *P*<sub>stock</sub>(*s*) | its fraction: *K e*<sup>−θs</sup> over τ*s* + 1, or over *s* (integrating) |
| an auxiliary or other output | not a stock | *P*<sub>name</sub> | `static` or `not identified` |
| a stock whose flows follow other signals | split stock | *G*<sub>name</sub>(*s*) | `not identified` |
| outputs that share inputs | multi-input, multi-output | *P*<sub>system</sub>(*s*) | `p×m, …` |
| a sensor that is a window rate | `changes:`, or items `over:` | *H*<sub>name</sub>(*s*) | `avg τ` (sent, **not drawn**) |
| a sensor that polls every T | `every:` | *H*<sub>name</sub>(*s*) | `e^(−sT)` (sent, **not drawn**) |
| a sensor with neither | | *H*<sub>name</sub> | `1` (sent, **not drawn**) |
| a block that steps a setting by its goal's error alone | a two-way flow only it moves, into a stock no goal holds, and it reads only the goal's error. In practice `type: integral`, which is what a goal's `adapt:` adds. Any machine block that fits counts, an AI one too. | *C*<sub>name</sub>(*z*) | `Kᵢ T z/(z − 1)`, or `g z/(z − 1)` with `gain:` |
| … that block's sampler | the same | an **empty box** (its switch is not drawn) | |
| … that block's hold | with an output wired on | the word `ZOH` | |
| … that block's dead band | `deadband:` | the words `dead band` | |
| `type: proportional` | | *C*<sub>name</sub> | `K_p = 0.5` (**written literally**, the subscript not raised) |
| `type: delay` | | *D*<sub>name</sub>(*s*) | `e^(−sτ)` (**written literally**) |
| a block with `on: … after:` | | *D*<sub>name</sub>(*s*), a dead time in front of it | `e^(−sτ)` |
| a block with `on:` (events, a level, a miss) | | an event-based sampler: `event`, `miss`, `Δ = 2` or `↑ 12` | |
| `type: external` with a law identified or declared | | its **name** | (`identified` or `declared kubernetes-hpa` above the box; the law itself is not drawn) |
| `onoff`, `compare`, `alarm`, `timer` | | its **name** (the relay sketch is sent and not drawn) | |
| `limit` | | its **name** (the saturation sketch is sent and not drawn) | |
| `lookup`, `select`, `expr`, `schedule`, `counter`, `filter`, `difference`, `sample`, `anneal`, `cusum` | | its **name** (a `static` or relay sketch is sent and not drawn) | |
| `ai`, `program`, `person`, `emit`, `judge`, `budget` | always | its **name** | |
| a goal whose setpoint a block sets (a cascade) | | the frame of the inner loop, *T*<sub>goal</sub>(*s*) | |
| a closed system | | *C*<sub>name</sub>, *P*<sub>name</sub> or its name | `p×m` |

The signals on the wires are *r*, *e*, *u*, *y*, *y*<sub>m</sub>, *d* and *x*<sub>k</sub>. Summing junctions show
their + and −.

**Only names, today:** every AI, program, person, emit (event rule), judge and budget block. Every nonlinear built-in
too: on/off, compare, alarm, timer, limit, lookup, select, expr, schedule, counter, filter, difference, sample, anneal
and cusum. So an external controller's identified law is never written either.

### 1.2 One loop as a row (control.py)

Every box is 56 × 44 with one short word or symbol in it. The name and rung go in a caption under the box.

| Part | Inside the box, in this order of precedence |
|---|---|
| the controller and each actuator | the block's `function:` (one word the owner writes: `integrate`, `draft`, `test`); else `LAWS` by type: judge `test`, onoff `on/off`, proportional `Kₚ`, expr `f(·)`, select `select`; else a verb guessed from its name (`verb()`: drafter → `draft`) |
| … the controller when its valve lowers the stock | the same with a minus in front: `−Kₚ` |
| the valve, when a block other than the last moves it | the flow's `function:`, else a verb from the flow's name |
| the process | `1/s` for a stock with flows; the fraction for a goal with `process:`; else `P` (with "P, not identified" under it) |
| the sensor | `count`, `age` or the measure for one that counts items; `measure` (built-in); `rate` (`changes:`); `read` (a person or a program) |
| no controller | a dashed empty box, "nothing acts for it" |

So the same block can look different in the two drawings. An `integral` block is *C*(*z*), `0.5 z/(z − 1)` in the
system view and `adapt` in its row. A `delay` named `dl` is *D*(*s*) in one and `dl` in the other. A `limit` named
`lim` is `lim` in both. A `cusum` is `errs-none-drift` in one and `drift` in the other. The resident integrator is
`integrator` in one and `integrate` in the other.

### 1.3 Seen live

Copies of `examples/resident-integrator` (its scripted fake, `tests/resident_fake_claude.py`, merging what is
ready), `examples/aws-sim` (`ai: false`, `ERGOSTAT_AI` the router's stand-in) and `research/iris-v2/annealing`, and
a small model written to hold one block of every built-in type ([block-symbols/zoo.yaml](block-symbols/zoo.yaml)).
Each ran in its own `ERGOSTAT_HOME` with its own VictoriaMetrics on a free port. No AI was called. The screenshots
were taken at 1280 wide.

- The resident integrator, the whole system ([light](block-symbols/today-resident-blocks.png),
  [dark](block-symbols/today-resident-blocks-dark.png)). Inside the box is `integrator` and the caption says
  "integrator · AI agent". Nothing says it is resident. Its `e^(−sτ)` is written with a literal caret.
- The resident integrator's row ([light](block-symbols/today-resident-row.png),
  [dark](block-symbols/today-resident-row-dark.png)). `integrate` overflows its 56-px box. The controller slot is
  "nothing acts for it" because the integrator reaches the goal only through `affects:`, so it is drawn as an
  actuator. Its own valves, `merges` and `rejections`, are listed under *d* as disturbances. Both are aside from this
  proposal but are real: the second goes against invariant 7, because a valve is not a disturbance.
- One of every built-in type, the whole system ([zoo](block-symbols/today-zoo-blocks.png)). The relay, limit, lookup,
  select, expr and cusum blocks are their names. The adapt integral is *C*(*z*) behind an empty box (its sampler). The
  proportional is `K_p = 0.5` written literally. The external `hpa` with its declared law was not drawn at all: it
  read nothing (`identify:` is not a read) and nothing commanded it, so it was taken for the world (fixed since, in
  12f3269d5: it is drawn with its rung and its law's input wired in).
- Rows: [a proportional loop](block-symbols/today-pi-row.png) (`−Kₚ` then `serve`, with "rule, then hiring
  (program)") and [an adapt loop](block-symbols/today-adapt-row.png) (`adapt`, then `P`).
- [aws-sim's system](block-symbols/today-aws-blocks.png): `router-gate` (expr) and `route-ticket` (AI) are both names.

**Where the sketches went.** The vanilla page drew each nonlinear block's sketch: relay, ideal relay, saturation,
zero-order hold, dead zone and a generic static curve (`static/blocks.js`, `bdSketch`, at `81d486416^`). It also
drew the sampler's switch and raised exponents and subscripts. The React port says in its header that it is
"simplified: no fractions, sketches". The server still sends `sketch` on every such block. CLAUDE.md says chart
families ergostat had before are ported back, not redesigned, so the first step below is a port.

Two smaller things showed up on the way. `verb()` makes `classifier` into `classifi` and leaves `hiring` as
`hiring`. And a machine block with `gain:` and `integral-time:` (a declared PI law, SPEC 9) is still drawn as the
integral alone, `Kᵢ T z/(z − 1)`.

## 2. The design in one paragraph

**One mark per block, decided once on the server and drawn the same way by both drawings.** A mark is the block's
law written as the textbooks write it:
- a transfer function, in *z* when the block is sampled (*K*<sub>i</sub>*z*/(*z* − 1), *e*<sup>−sτ</sup>);
- or a sketch of a static nonlinearity (the relay with its band, saturation, a lookup's own curve).

When the law is not known, the mark says what kind of operator the block is:
- *f*(·): the agent's own map;
- *f̂*(·): a fitted map;
- *f*(*x*, ·) with a reset arrow and *x*<sub>0</sub>: a map with memory, reset at handoff;
- Σ *f*(*e*<sub>k</sub>): a block that adds up its own steps on the error, which is the honest integrator for an agent.

Each mark says where it came from (invariant 11): **declared** (the model wrote the law), **identified** (fitted from
the record) or **structural** (ergostat read it from the wiring, like a stock's 1/*s*). In the box, the mark is on top
and the owner's `function:` word is small beneath it. The name and rung go in the caption.

## 3. The marks, by block type, law and goal type

Monochrome throughout: one ink, and the lighter line for a sketch's axes. Variables are italic and operators and
numbers upright, as Åström & Murray set them. No fill and no colour (invariant 13).

### 3.1 Linear laws: transfer functions

**A sampled block keeps its discrete form in the box** (Ogata, *Discrete-Time Control Systems*; Franklin, Powell &
Workman). The continuous-time equivalent goes on hover. A block is sampled when a sampler is drawn in front of it:
on a clock, on events or on a level.

| Block | Mark inside | On hover | Source | Textbook |
|---|---|---|---|---|
| `proportional` | *K*<sub>p</sub> | *u* = *K*<sub>p</sub>*e*, with the clamp | declared (`gain:`) | Å&M §10.1 |
| a machine block with `gain:` and `integral-time:` (PI, declared), sampled | *K*<sub>p</sub> + over *K*<sub>i</sub>*z*/(*z* − 1), on two lines | *K*<sub>p</sub>(1 + 1/(*T*<sub>i</sub>*s*)), the continuous equivalent | declared | Å&M §10.2; Ogata |
| the same, not sampled | *K*<sub>p</sub> + *K*<sub>i</sub>/*s* | | declared | Å&M §10.2 |
| PID (none in ergostat yet) | the same with + *K*<sub>d</sub>(*z* − 1)/*z*, or + *K*<sub>d</sub>*s* | | declared | Å&M §10.3 |
| `integral` (what `adapt:` adds), stepped per reading or event | *K*<sub>i</sub>*z*/(*z* − 1) (today's *C*(*z*), kept, written with real subscripts) | *K*<sub>i</sub>/*s*, its continuous equivalent | declared (`gain:`) | Ogata; FPE ch. 8 |
| **an agent's block that steps a setting by its goal's error alone** (AI, person, narrow AI, program: `setting_of`, reads only the error) | Σ *f*(*e*<sub>k</sub>), and *K*<sub>i</sub>*z*/(*z* − 1) only when `gain:` declares the step | *u*<sub>k</sub> = *u*<sub>k−1</sub> + *f*(*e*<sub>k</sub>): it adds up its own steps, and the step is the agent's | structural (the accumulation); declared (`gain:`) | 3.6 |
| `delay`, and a block's `after:` | *e*<sup>−sτ</sup> with the exponent raised | τ | declared | FPE §5.6.3 |
| `filter` with `alpha:` (indexed by its count, not the clock) | α/(1 − (1 − α)*z*<sup>−1</sup>) | "a level moved α of the way to each sample" | declared | Å&W ch. 7 |
| `filter` with `last: N` | avg<sub>N</sub> | (1 − *z*<sup>−N</sup>)/(*N*(1 − *z*<sup>−1</sup>)) | declared | |
| `difference` | 1 − *z*<sup>−L</sup> | | declared | |
| a stock | 1/*s* (today's) | | structural | Sterman; Å&M §2 |
| a goal's `process:` | its fraction (today's), with `declared` or `identified` above it | | declared, identified | FPE §3 |
| a sensor that polls every T | *H*, *e*<sup>−sT</sup> and the sampler's switch (a port: sent today, not drawn) | | structural | FPE §8.1 |
| a sensor that is a window rate | *H*, avg τ (a port) | (1 − *e*<sup>−sτ</sup>)/(*s*τ) | structural | |

A fraction goes in the box only when its numerator and denominator are each one short term. Otherwise it is written on
one line (*K*<sub>i</sub>*z*/(*z* − 1)). A mark never runs wider than its box: a longer one falls back to *f*(·), with
the law on hover.

### 3.2 Nonlinear laws: sketches (the corrected table)

Each sketch is 28 × 24 on the lighter axes, as Å&M (§3.1), Khalil (§1.2) and Slotine & Li (ch. 5) draw them. The
server's `sketch` table is **corrected in the same change as the port** (11.1). Today it sends a generic static
S-curve for blocks that are dynamic or are schedules, a relay for `cusum`, and an ideal relay for any declared external
law that is not the HPA's.

| Block | Sketch now sent | Corrected mark |
|---|---|---|
| `onoff` with `until:`, or a goal with `tolerance:` | relay | the relay **with hysteresis**: a rectangle loop, an arrow up its right edge and down its left (the band on hover: "on > 20, off ≤ 12") |
| `onoff` at one threshold | ideal relay | the ideal relay (a step) |
| `onoff` with `when: met` | ideal relay | the ideal relay, mirrored |
| `compare` | relay, ideal relay | the ideal relay, or the relay with hysteresis with `back-above`/`back-below`. A comparator is a relay. The summing junction stays the error's alone |
| `alarm`, `timer` | ideal relay | the ideal relay; a timer's ≥ *T* on hover |
| `limit` with `min`/`max` | saturation | saturation |
| `limit` with `rate:` | saturation | the words **rate limit**, upright (not d/d*t* under saturation, which reads as a differentiator in series) |
| a dead band (an integral's `deadband:`) | dead zone (node) | the dead zone, drawn |
| the hold after a discrete controller; `sample` | zoh; static | the zero-order hold's staircase |
| `filter`, `difference` | static | **no sketch**: their *z*-form (3.1) |
| `counter` | static | Σ with "reset 1d" on hover; no static sketch |
| `anneal` | static | **no sketch**: *c*<sup>k</sup>, its schedule (3.4) |
| `schedule` | static | its table against the clock, drawn as a polyline |
| `lookup` | static | its own table as a polyline through its points, scaled to the box |
| `expr` | static | the expression itself when it fits (`2a − b`), else *f*(·) |
| `select` | static | `max`, `min` or `first`, upright (Simulink's MinMax) |
| `cusum` | relay | its own sketch: a sum floored at 0 with the threshold *h* dashed, and the word CUSUM; none until that is built |
| `external` with a declared HPA law | saturation | saturation |
| `external` with another declared law | ideal relay | the catalogue law's own sketch, or **none** |
| `external` with an identified law | by family | the family's mark: a relay for on/off, a staircase for a stepper, *K*<sub>p</sub> for proportional, saturation for ratio |
| `budget` | none | its levels as a staircase |

### 3.3 The samplers

| Part | Mark | Source |
|---|---|---|
| sampled every T (a discrete controller's input) | the switch, closed once every *T*, with *T* under it (a port: today an empty box) | structural |
| sampled on events (`on: {event: …}`) | the switch with a short impulse train in place of *T* | structural |
| sampled on a level (`on: {level: …}`) | the switch with Δ = 2 (send-on-delta) or ↑ 12 (level crossing): Åström & Bernhardsson's Lebesgue sampling | structural |
| a sensor polling every T | the switch drawn in the sensor (a port) | structural |

### 3.4 Goal types

A goal type adds parts, and the parts take the marks above. What is new is how the parts relate.

| Goal type | Mark | When |
|---|---|---|
| `adapt: {setting: …}` | *K*<sub>i</sub>*z*/(*z* − 1) on its integral (ln σ on hover with `scale: log`), and **the adaptation arrow**: a diagonal arrow through the block that reads `${NAME}`, which then reads *C*(θ). Åström & Wittenmark, *Adaptive Control* §1.2 (MRAS §5, gain scheduling §9) | the mark now; the arrow later (11.3) |
| `adapt: {sets: goal.G}` | the inner loop's frame *T*<sub>G</sub>(*s*) (today's), with the integral's mark in the outer slot (FPE §4.4) | first build |
| `anneal:` | *c*<sup>k</sup>, a geometric schedule (not a controller of an error, as SPEC says), and the adaptation arrow into the block that reads the temperature | the mark now; the arrow later |
| `champion:` | on the **sensor**: min<sub>k</sub> (max<sub>k</sub> with `better: higher`), a running extremum, since the goal reads the winner's score | later |
| `drift:` | the CUSUM sketch, between the sensor and the summing junction (Page 1954; Basseville & Nikiforov ch. 2) | with the cusum sketch |
| `seek:` (proposed, not built) | the cost curve *J*(θ) with its point, *k*/*s* under it; open, the textbook loop: dither, high-pass, ×, *k*/*s* (Krstić & Wang 2000) | when `seek:` is built |
| an estimator (Kalman, `identify:`) | *x̂* in the box, *u* and *y* in, *x̂* out (FPE §7.7; Å&M §7.2). This is a new part of the drawing, not only a mark | later |
| a goal's setpoint | *r*, as today. A block or `schedule` that sets it feeds *r* with its own mark | today |

### 3.5 Who fills it: a mark for each rung

Invariant 4: never just "agent". The rung stays in the caption. The mark says what is known of the agent's **law**,
and it never invents one.

| Rung | Mark when no law is declared or identified | Hover |
|---|---|---|
| **AI, resident** (`resident:`) | *f*(*x*, ·), a reset arrow on the bottom edge and *x*<sub>0</sub> at the top right (3.6) | "its own map, with memory *x*: what it was given, turn by turn; reset to *x*<sub>0</sub>, its handoff note, at each handoff" |
| **AI, a run each time** | *f*(·) | "its own map: what it keeps between runs is in the world it reads, not in the block" |
| **narrow AI** | *f̂*(·), a fitted map | its model and its last confidence |
| **decision** (a short model call with fixed answers, NOTES.md rung 3) | *f̂*(·) ∈ {*k*}, *k* the number of its fixed answers | the answers, listed |
| **program** | *f*(·); its law's mark when it declares one (`gain:`, `integral-time:`) or one is identified | |
| **rule** (the built-ins) | its law (3.1, 3.2) | |
| **person** | *f*(·). The human-operator crossover model, *K e*<sup>−τs</sup>/*s* (McRuer), only as an identified law, never a default | |
| **any of these, stepping a setting by its goal's error alone** | Σ *f*(*e*<sub>k</sub>), or *K*<sub>i</sub>*z*/(*z* − 1) with `gain:` (3.1) | *u*<sub>k</sub> = *u*<sub>k−1</sub> + *f*(*e*<sub>k</sub>) |
| **an emit block** (an event rule) | an impulse train, Σ δ(*t* − *t*<sub>k</sub>) | its rule |
| **`external` with no law** | *f*(·) with "not identified" above it, worded as P is | |
| **`judge`** | *f*(·) ∈ {pass, fail} | its threshold and hold-out |
| **a collector** (and a `budget`'s spend reading) | the sensor's mark, never a controller's: a collector measures and does not act | |
| **ergostat's own `keep-*` relay** (it wakes a goal's actuators) | the ideal relay, or the relay with hysteresis with `until:` | the legend says that most AI loops read relay → *f*(·) → 1/*s*, which is how ergostat runs them |
| **retired** | the path drawn as a plain wire, with "retired" in the caption (later: the model has to keep the retired role to draw it) | |

### 3.6 The resident AI controller (the owner's main ask, decided)

A resident (`resident:`) is one long-lived session. Each turn adds what it was given to its context. When the context
grows past `handoff:`, it writes a note for its successor and a fresh session starts from that note. So it is a
controller **with state**.

**The owner's decision (2026-12-04): *f*(*x*, ·) normally, Σ only when it truly integrates.**

- **A resident** is drawn as *f*(*x*, ·), with a reset arrow (drawn when the block has `handoff:`, which every resident
  has by default) and *x*<sub>0</sub>. This is the textbook's nonlinear system with state (Khalil §1.1, *ẋ* =
  *f*(*x*, *u*); Å&M §2.2), shortened. It claims no integration. The reset and *x*<sub>0</sub> say what is true: a
  block with state, reset at handoff to its note. It still stands apart from a run-each-time AI's *f*(·). The side
  panel writes the state-space form in full: *x*<sup>+</sup> = *g*(*x*, *w*) (its context, turn by turn), reset to
  *x*<sub>0</sub> at each handoff; *u* = *f*(*x*, *w*), with *f* not identified.
- **A block that truly integrates** (any rung, resident or not) steps a setting by its goal's error alone. Ergostat
  finds this structurally. It is drawn as Σ *f*(*e*<sub>k</sub>): it adds up its own steps, and the step is the
  agent's own. *K*<sub>i</sub> appears only when `gain:` declares the step (then *K*<sub>i</sub>*z*/(*z* − 1)). Today
  such a block is given *C*(*z*) = *K*<sub>i</sub>*T z*/(*z* − 1) even when it is an AI, which overclaims. The
  structure proves the setting accumulates. It does not prove the step is linear in *e*.
- **∫ and 1/*s* are not used for agents.** In Å&M's PID figures and in Simulink, ∫ in a block *is* the integrator
  (*u* = ∫*e* d*t*), and in ergostat 1/*s* already means a stock. Revision 1's ∫-with-reset is in section 7.

A note on the example. `examples/resident-integrator`'s block is an integrator in the software sense: it merges
changes. It does not step a setting by an error, so it is *f*(*x*, ·) (resident), with `integrate`, its `function:`
word, beneath the mark.

## 4. How a mark sits in the box, with the word and the name

**The owner's decision (2026-12-04): both inside, mark first.** The box holds the mark on top and the block's
`function:` word small beneath it (the bd-note size: 10 px in the system view, 11 px in the row). This keeps the
owner's 2026-11-29 decision that the word is written inside the box, and adds the mark above it.

- **The row.** In the box: the mark, then the word. Under the box: the name, then the rung ("integrator" / "AI,
  resident (sonnet)"), as today. With no `function:`, the box holds the mark alone. With no mark (none is left once
  every rung has one, 3.5), the box holds the word, or the guessed verb as today.
- **The system view.** In the box: the mark, then the word. The top band says **name · rung**. When the mark states
  the law, the *kind* is dropped: the mark is the kind. The band never takes a fourth item.
- **At small zoom, identity before law.** Below 60 %, the box holds the name and drops the mark and the word. Below
  35 %, only the box and the name are drawn. A whole system at Fit (about 40 % for aws-sim) then reads as named
  boxes, not a field of identical *f*(·).
- **A sign only on a linear mark.** The row's minus ("the valve lowers the stock") goes in front of a linear gain mark
  only: −*K*<sub>p</sub>, −*K*<sub>i</sub>*z*/(*z* − 1). It never goes on a relay, a CUSUM or *f*(·), where the summing
  junction already carries the direction. The sign belongs to the row, per loop, and is never part of the block's
  `mark`.
- **Where the mark comes from** (invariant 11). The S7 node and the row's block get `mark: {math, sketch, source, said}`:
  - `math` is a **maths tree**, the subset of `block_fn`'s side-panel MathML trees (`mi`, `mn`, `mo`, `msub`, `msup`,
    one `mfrac`, `mover` for a hat). It is never a TeX or caret string.
  - `sketch` is a named sketch, or a table's points.
  - `source` is `declared`, `identified` or `structural`.
  - `said` is the words used on hover and in the legend.

  An identified mark carries "identified" and when it was fitted above the box. A declared one carries "declared"
  when it states an assumption about the world (an external block's `law:`). A structural one carries nothing.
- **No flapping.** An identified law replaces the rung's mark from the moment it is accepted. It stays until the
  identification is rejected or replaced, never reverting because one window had no fit.
- **One renderer.** A small tspan renderer in `Blocks.tsx` draws the tree, for the box, the row and Export SVG alike.
  Sub- and superscripts use `baseline-shift`, never Unicode subscript glyphs (ₚ, ᵢ). A hat is a positioned tspan
  or a path, never the combining U+0302. Placement then does not depend on the font, in dark mode or in an exported
  SVG.
- **The two drawings agree.** `control._block` reads the same `mark` as `block_fn`. `LAWS` and `verb()` are only the
  fallback. A part the row leaves out (1.3) is the loop change's to fix (11.3).
- **Light and dark.** The ink and `--muted` tokens. No fills. A mark greys with its block when nothing moved.
  `marks.svg` is a mockup in fixed ink on white, and the build is checked in both themes.
- **The legend** adds one line per mark present in the drawing: "*f*(*x*, ·), reset: a resident, its own map with
  memory"; "Σ *f*(*e*<sub>k</sub>): it adds up its own steps on the error"; "a relay with its band: on/off with
  hysteresis"; and so on.

## 5. Before and after

Each is a loop row, with boxes of 56 × 44. Inside each box, the mark is on top and the `function:` word beneath it.

### 5.1 The resident integrator (`examples/resident-integrator`)

Before:

```
 r ─►( Σ )─ e ─► ┌ ─ ─ ─ ┐ ─ u ─► ┌──────────┐ ───►( Σ )─►┌──────┐── y ─►
 ≤0    −▲        |       |        │integrate │      ▲ ±   │ 1/s  │
       │         └ ─ ─ ─ ┘        └──────────┘      d     └──────┘
       │       nothing acts      integrator    merges,   ready-changes
       │        for it              AI        rejections
       └──────────────── yₘ ◄─ [ count ] ◄────────────────────────┘
```

After (with the loop change, 11.3: the resident is the controller, its valves are *v*, and only `suites-passed` is *d*):

```
 r ─►( Σ )─ e ─►┌────────────┐── v ─►( Σ )─►┌──────┐── y ─►
 ≤0    −▲       │ f(x, ·) x₀ │   −    ▲ +   │  1   │
       │        │ integrate  │        d     │  ─   │
       │        └─────↑──────┘   suites-    │  s   │
       │          integrator      passed    └──────┘
       │      AI, resident (sonnet)       ready-changes
       └──────────── yₘ ◄─ [ count ] ◄──────────┘
```

### 5.2 A PI loop (a program with `gain:`, `integral-time:` and `every: 1m`: sampled)

```
 Before:  ─►[▭]─►[ scale ]          caption: scaler · program
 After:   ─►[T]─►┌─────────────┐     above it: declared
                 │ Kₚ +        │     caption: scaler / program
                 │ Kᵢ z/(z−1)  │     hover: u_k = u_(k−1) + Kₚ(e_k − e_(k−1)) + Kₚ(T/Tᵢ)e_k;
                 │   scale     │            Kₚ(1 + 1/(Tᵢs)) in continuous time; Kₚ = 0.4, Tᵢ = 10m, T = 1m
                 └─────────────┘
```

### 5.3 On/off with hysteresis (`onoff`, `until: "<= 12"`, goal `depth <= 20`)

```
 Before (system):  [ relay ]                  (row:)  [ on/off ]
 After  (both):    ┌──────────┐
                   │  │ ┌──   │   caption: relay / rule      (system band: relay · rule)
                   │ ─┼─┘↑    │   hover: u = 1 while y > 20, 0 once y ≤ 12 (a relay with hysteresis)
                   │  ↓ │     │
                   └──────────┘
```

### 5.4 A cascade (`adapt: {sets: goal.inner}`)

```
 After:   r ─►(Σ)─►[T]─►┌────────────┐── r_inner ─►┌ T_inner(s) ───────────────────────────────┐
                        │ Kᵢz/(z−1)  │             │ (Σ)─►[⎍  ]─►[ f(·) ]─►[ 1/s ]       │
                        └────────────┘             │      rule    pump · program         │
                    outer-adapt / rule             └──────────────────────────────────────┘
```

### 5.5 An adapt loop (`adapt: {setting: sigma}`; `mutate` reads `${sigma}`). The arrow is a later change.

```
 After:   r ─►(Σ)─►[T]─►┌───────────┐── σ ──┐
                        │ Kᵢz/(z−1) │       │ (the adaptation arrow, through the block that reads σ)
                        └───────────┘   ┌───╱──────┐
                      hover: on ln σ     │ C(σ)╱    │  caption: mutate / program
                                 ... ─►│   ╱ f(·) │─► ... ─► y
                                       └──────────┘
```

### 5.6 An AI serving as an integrator (an `ai` block that steps `workers` by `queue-short`'s error, every 10m)

```
 Before:  ─►[▭]─►┌──────────────────┐    (ergostat gives it C(z) = Kᵢ T z/(z − 1), claiming a linear step)
                 │ C_staffer(z)     │
                 │ Kᵢ T z/(z − 1)   │
                 └──────────────────┘
 After:   ─►[T]─►┌──────────┐            caption: staffer / AI (sonnet)
                 │ Σ f(eₖ)  │            hover: u_k = u_(k−1) + f(e_k): it adds up its own steps; the step is its own
                 │  staff   │            (with gain: 2 declared: Kᵢz/(z−1), "declared")
                 └──────────┘
```

## 6. What it costs

- **Server.** One function, `mark(spec, block, node)`, in `blockdiagram.py`. It returns the maths tree and is used by
  `block_fn` and `control._block`. About 200 lines, plus unit tests for every row of 3.1 to 3.5, each asserting
  `source`.
- **Page.** `Blocks.tsx`: the sketch port (`bdSketch`), the sampler's switch, one tspan renderer for the tree, the
  reset mark, and the legend lines. These are options of C10, not a component. The adaptation arrow is later.
- **Tests.** A browser test that draws `zoo.yaml` and finds each box's `data-mark` and `data-source`. A unit test that
  each block's row mark equals its system mark. The smoke suite.
- **The YAML does not change.** `function:` keeps its meaning and its place.

## 7. Alternatives considered

- **Names inside and symbols only on hover.** This fails the ask and invariant 13: the textbooks put the function in
  the block.
- **Icons by rung (a robot, a person).** That is decoration, and the chips invariant 13 forbids.
- **The resident as 1/*s* or *K*<sub>i</sub>/*s*.** These claim a law it does not have.
- **The resident as ∫ with a reset and *x*<sub>0</sub>** (revision 1's recommendation). The reset was right, but a
  control engineer reads ∫ in a block as the integrator, *u* = ∫*e* d*t*. The review showed it, and the owner chose
  *f*(*x*, ·) (3.6).
- **The resident as *z*<sup>−1</sup>.** This reads as one step of delay.
- ***C*(*z*) = *K*<sub>i</sub>*T z*/(*z* − 1) for every block that steps a setting** (today). It claims a linear
  step from an agent that picks its own. Replaced by Σ *f*(*e*<sub>k</sub>).
- **The `function:` word moved to the caption** (revision 1). This would reverse the owner's 2026-11-29 decision. The
  owner chose both inside, mark first.
- **A decision drawn as a lookup.** A decision is a fitted classifier onto fixed answers, not a declared table.
- **The owner writes the mark (`symbol:`).** A mark is a claim about the law. Not now.
- **`tex` strings for marks.** These are the cause of the caret and underscore bugs. A maths tree is used instead.

## 8. Open questions (as decided)

1. **The resident's mark.** The owner decided: *f*(*x*, ·) with reset and *x*<sub>0</sub>, and Σ
   *f*(*e*<sub>k</sub>) only when it truly integrates (3.6).
2. **An ad-hoc AI's mark.** *f*(·), as recommended. The owner has not ruled on it separately.
3. **A person.** *f*(·); the crossover model only as an identified law, as recommended.
4. **The `function:` word.** The owner decided: both inside, mark first (4).
5. **Port the sketches first, with the corrected table.** Yes: this is the first build's step 1 (11.1).
6. **The loop faults** (1.3). A separate change, before 5.1 is shown as the result (11.3).
7. **The adaptation arrow.** Later, as its own change (11.3).

## 9. Review

**Reviewer:** an independent session that did not write this proposal (2026-12-04), against the Bible sections 2
and 3 and 4.4, CLAUDE.md invariants 4, 7, 11 and 13, MODELLING-WELL section 2, NOTES.md and
docs/proposals/resident-agents.md. Seen live at `b1ee1ba4d` on copies of `examples/resident-integrator` (its scripted
fake, `tests/resident_fake_claude.py`), `examples/aws-sim` (AI off: `tests/fake_ai.py`) and this proposal's
`zoo.yaml`, each with its own `ERGOSTAT_HOME` and its own VictoriaMetrics on ports nobody else used. I read
`GET /api/graph?view=blocks` for every node's `fn` and looked at the goal pages' rows at 1280 wide.

**Verdict: approve with changes.** This adds no component and no shape. It is one field on S7 and options on C10, so
4.4 step 1 is met. Section 1 is accurate: every row of 1.1 and 1.2 that I checked matches the server's answer, and the
caret, the underscore, the dropped sketches, the `integrate` overflow and `classifi` all show live. The main idea is
right: one mark per block, decided once on the server and drawn by both drawings, and every mark says whether it was
declared, identified or structural. The changes below are about honesty (invariant 11), a few marks a control engineer
would read wrongly, legibility at the whole system's zoom, and the size of the first build.

### What a control engineer would read wrongly

1. **The resident's ∫ is too clever. Recommend *f*(*x*, ·) with the reset arrow and *x*<sub>0</sub>, and offer ∫ only
   as the owner's informed alternative.** A control engineer does not tell "∫ the operator's sign" apart from
   "1/*s*". In Å&M's PID figures and in Simulink, ∫ in a block *is* the integrator: its output is the integral of its
   input. So ∫ in the controller slot reads as integral control, *u* = ∫*e* d*t*. That is the claim 3.6 rejects for
   option 2, and it is the same meaning *K*<sub>i</sub>/*s* has. The proposed split ("*K*<sub>i</sub>/*s* integrates
   the error, ∫ with a reset remembers its inputs") is not one any textbook makes, so a reader cannot learn it from the
   drawing. And 3.6's own note on the example admits a second misreading: the owner's "integrator" means the block
   that merges, which is not integration either. The honest part of option 5 is the **reset arrow and *x*<sub>0</sub>**:
   a block with state, reset to its handoff note. Keep those. Put *f*(*x*, ·) in the box. That is the textbook's
   nonlinear system with state (Khalil §1.1, *ẋ* = *f*(*x*, *u*); Å&M §2.2's state-space form), shortened. It
   reads "a map with memory *x*, reset to *x*<sub>0</sub>" and claims no integration. It still stands apart from a
   run-each-time AI's *f*(·), which is the distinction the proposal rightly wants to keep (7, "one symbol for every
   AI"). The side panel keeps option 4 in full. If the owner still prefers ∫ once this misreading is put to them,
   record it in NOTES.md as the owner's choice, and have the legend line say "∫, reset: a resident's memory, not
   integral action."
2. **Give the owner the honest "AI serving as an integrator".** It is the block ergostat already finds structurally:
   it steps a setting by its goal's error alone (`setting_of`, reading only the error). Today `block_fn` gives every
   such block *C*(*z*) = *K*<sub>i</sub>*T z*/(*z* − 1), an AI one too. That overclaims. The structure proves the
   setting accumulates its steps, *u*<sub>k</sub> = *u*<sub>k−1</sub> + Δ<sub>k</sub>. It does not prove that
   Δ<sub>k</sub> is linear in *e*: an AI or a person picks its own step. **Recommend:** for a block of the AI, person,
   narrow AI or program rung, write Σ *f*(*e*<sub>k</sub>) inside the box. That is an accumulator of the agent's own
   step, and it is the honest integrator symbol for these blocks. Use *K*<sub>i</sub> only when `gain:` declares the
   step. The structural source is then exact. This answers the owner's first sentence directly and truthfully.
3. **Do not swap a correct discrete form for a continuous one.** `integral` runs once per reading or event (SPEC
   §9.2, the velocity form). Today's *C*(*z*), 0.5 *z*/(*z* − 1), behind its sampler, is the textbook drawing (Ogata,
   *Discrete-Time Control*; FPE ch. 8). Moving *K*<sub>i</sub>/*s* into the box and the *z*-form into the side panel
   makes it less true. **Recommend:** when a sampler is drawn in front of the block, the box keeps the discrete form.
   Write it shortly, as *K*<sub>i</sub>/(1 − *z*<sup>−1</sup>) or *K*<sub>i</sub>*z*/(*z* − 1). Put
   *K*<sub>i</sub>/*s* on hover as the continuous-time equivalent. The same applies to PI's *z*-form when it is
   sampled. The filter is the same case: `filter` is "indexed by the count, not the clock" (`block_fn`), so
   1/(τ*s* + 1) with τ ≈ *T*(1 − α)/α assumes a uniform *T* it does not have. Use α/(1 − (1 − α)*z*<sup>−1</sup>)
   in the box. The moving average and `difference` are already in *z*.
4. **The decision rung is not a lookup.** NOTES.md's rung 3 is "a decision (e.g. a short model call with fixed
   answers)". That is a fitted classifier onto a finite set, not a declared table. Drawing a lookup's curve would claim
   a declared law the block does not have. **Recommend:** *f̂*(·) with its answer set, as *f̂*(·) ∈ {*k*} (*k* the
   number of fixed answers, listed on hover).
5. **A sign belongs to a linear mark only.** Live, the errs-none row draws its CUSUM as the controller "−drift". The
   row puts its "minus when the valve lowers the stock" on a sequential test, where a sign means nothing. The summing
   junction already carries the direction. **Recommend:** the row prefixes − only to a linear gain mark
   (−*K*<sub>p</sub>, −*K*<sub>i</sub>…). The sign is the row's, per loop, and never part of the block's `mark`.
6. **The "AI, a run each time: memoryless" hover is a claim ergostat cannot make.** Such a run reads the record, the
   repository and its own past outputs. Its memory lives in the world, which in the drawing is the process. **Recommend:**
   say "its own map: what it keeps between runs is in the world it reads, not in the block". Keep the mark *f*(·).
7. **Correct the server's sketch table in the same change as the port** (see the scope below). Today it sends a
   generic static S-curve for `filter`, `difference`, `sample`, `counter`, `anneal`, `expr`, `lookup` and `select`,
   a relay for `cusum`, and an ideal relay for any declared external law that is not the HPA's. Ported as is, the
   drawings would show a static nonlinearity on a linear filter and a relay on a drift test. **Recommend:**
   - dynamic or schedule blocks get no static sketch;
   - `cusum` gets its own sketch, or none until it is built;
   - `expr` gets its expression;
   - `lookup` gets its table (3.2 already says so);
   - a declared external law gets its own catalogue sketch, or none.

   The rest of 3.1 and 3.2 is right and textbook: the relay with its band and the ideal relay, saturation, dead zone,
   ZOH, *e*<sup>−sτ</sup>, a lookup's own curve, the samplers including Lebesgue sampling, the emit block's Dirac comb,
   and *x̂* for an estimator. Write a `limit` with `rate:` as "rate limit", not with d/d*t* under saturation, which
   reads as a differentiator in series.

### The resident's mark and the example

The 5.1 "after" drawing also depends on the loop fix (8.6), and that fix is wider than the resident. Live, zoo's
queue-short row lists `served2` under *d*. That is worker2's valve, at the end of the lookup → select → expr chain.
So other blocks' valves are drawn as disturbances too, not only the resident's, and that breaks invariant 7 in
general. The same zoo shows two more row faults the marks will expose:

- errs-none draws its two parallel actuators, `fixer` and `classifier`, **in series**. A textbook reads series as
  composition.
- queue-short's row leaves out `lim` and `dl`, between `pctl` and `server`. So the saturation and *e*<sup>−sτ</sup>
  marks would show in the system view and never in the row. "The row and the system agree" (section 4) cannot hold for
  parts the row does not draw.

These belong in the separate loop change (8.6), and that change should come before 5.1 is shown to the owner as the
result.

### One symbol, decided on the server

Agreed, and it is the most valuable part: it ends "the symbols come and go". Two changes:

- **Do not carry `tex` strings.** The caret and underscore bugs come from string-encoded maths (`e^(−sτ)`,
  `K_p = 0.5`). `block_fn` already builds a small maths tree for the side panel (`eq`, `frac`, `msub`, `msup`, `mi`,
  `mn`). Make `mark` that tree, a subset (identifiers, numbers, sub- and superscripts, one fraction, an accent for the
  hat), and draw it with one small tspan renderer in `Blocks.tsx`. That gives one encoding, no TeX parser, and a test
  can compare trees.
- Draw the hat on *f̂* and *x̂* as a positioned tspan or a path, not with the combining U+0302. The same goes for the
  subscript letters (ₚ, ᵢ): use `baseline-shift`, not Unicode subscript glyphs. Their placement and coverage vary by
  font, which matters most in dark mode and in Export SVG.

`control._block` keeps `LAWS` and `verb()` only as the fallback, as the proposal says. Also fix `verb()` so it never
cuts a word (`classifier` became `classifi`): a word it cannot make a verb of stays whole.

### Caption, name and legibility

- **`function:` moving out of the box reverses a recorded owner decision.** NOTES.md, 2026-11-29: "the word the Blocks
  diagram writes inside its box". Open question 4 should say so plainly, and the new place needs a NOTES.md entry.
- **Do not add a fourth item to the system view's caption band.** Today it says *name · kind · rung*, and at Fit it is
  already too small to read (the zoo screenshot). **Recommend:** when a mark states the law, drop the *kind*, because
  the mark is the kind. The band says *name · rung*. The `function:` word goes on hover in the system view, and on the
  row's second caption line ("integrate · AI, resident (sonnet)").
- **At small zoom, identity matters more than law.** Section 4 turns marks into one-line words below 60 % and keeps only
  the box and name below 35 %. But once the name has left the box, a whole system at Fit (about 40 % for aws-sim and
  zoo) would be a field of identical *f*(·) boxes. **Recommend:** in the system view, a **rung** mark (*f*, *f̂*,
  *f*(*x*, ·), Σ *f*) sits at the left of the box with the name to its right. That is the vanilla page's own layout
  for a sketch (`bdBody`: the sketch 38 px at the left, the name beside it), so it is also a port. Only a law (declared,
  identified or structural) takes the whole box. Below 60 %, show the name and drop the mark, not the other way round.
  In the row, the mark alone goes in the box, because the row's caption is legible.
- marks.svg is a mockup in fixed `#1a1a1a` on white. The build uses the ink and `--muted` tokens, as section 4 says.
  Check it in dark mode with the screenshots before and after.

### Scope of the first build

1. **The port, with no new decision needed:** `bdSketch`, the sampler's switch, raised sub- and superscripts (`bdPower`,
   `richSvg`, through the tree above), the ZOH and dead-zone nodes drawn, and the H sensor's `avg τ` and `e^(−sT)`,
   which are sent today and not drawn. This fixes the caret and the underscore. **Change 7 has to be in the same
   step**, or the port brings back wrong sketches. Add the `verb()` fix too.
2. **The `mark` field** on S7 and in the rows, read by both drawings. It carries 3.1 and 3.2 (amended above), the rung
   marks of 3.5 (amended: *f*(·), *f̂*(·), *f̂*(·) ∈ {*k*} for a decision, *f*(*x*, ·) with reset and *x*<sub>0</sub>
   for a resident, Σ *f*(*e*<sub>k</sub>) for an integrating agent), the source, and the legend lines. Also give the
   cases 3.5 leaves out a mark:
   - an `external` block with no law: *f*(·) with "not identified" above it, the same wording as P;
   - `judge`: its test, as a relay-like pass/fail, or *f*(·) ∈ {pass, fail};
   - `budget` and collectors: a collector measures and never acts, so it takes the sensor's mark and no controller
     mark;
   - ergostat's own `keep-*` relay that wakes a goal's actuators. Most AI loops then read relay → *f*(·) → 1/*s*, which
     is how ergostat really runs them. Say so in the legend.
3. **Later, each its own change:** the adaptation arrow (layout work in ELK and libavoid), cascades' *K* in the outer
   slot, `seek:` (not built), *x̂* (an estimator is a new part in the drawing, not a mark), PID, the retired role's plain
   wire (the model has to keep a retired role in order to draw it), and the owner's `symbol:` (agree: not now).

### Risks

- **A mark reads as a claim.** Every mark must trace to declared, identified or structural, and the test that draws the
  zoo should assert each node's `source` as well as its `data-mark`.
- **Flapping.** "An identified law replaces *f*(·) only for as long as it is identified" means a block's symbol changes
  as identification comes and goes. Show the identified mark with "identified" and its time above the box, and do not
  let a missing fit for one window revert it.
- **Two drawings in step.** The row and the system read one `mark`. A unit test should check that, for every block in
  the zoo, the row's mark equals the system's.
- **Fonts and Export SVG**, as above. Make the exported SVG use the same tspans, not glyphs that depend on the font.

## 10. The owner's decision

**Accepted, 2026-12-04** (recorded in NOTES.md, *Block symbols*, and in the Design Bible's decisions). The owner
decided the two questions the review put:

1. **The resident mark:** *"f(x, ·) normally, ∫ only if it truly integrates."* A resident with memory is *f*(*x*, ·),
   with the reset arrow and *x*<sub>0</sub>. A block of any rung, an AI one included, that actually steps a setting by
   its goal's error is Σ *f*(*e*<sub>k</sub>), with *K*<sub>i</sub> only when `gain:` declares it. ∫ and 1/*s* are not
   drawn for agents.
2. **The function word:** *"both inside, mark first."* The mark is on top and the owner's `function:` word small
   beneath it, both inside the box. The caption under the box is the name and the rung. This keeps the 2026-11-29
   decision (the word inside) and adds the mark above it.

The review's other changes are made as it wrote them (the table at the top). The open questions the owner did not rule
on separately keep their recommendations (section 8), and the first build follows them.

## 11. The first build, and what comes later

Scoped as the review scoped it. Each step is its own change, with its own tests, on main.

### 11.1 Step 1: the port, with the sketch table corrected (no new decision needed)

- `Blocks.tsx`: `bdSketch` ported from `static/blocks.js` at `81d486416^`; the sampler's switch, so the empty box
  goes; the sensor's switch with its `e^(−sT)` and its avg τ, which are sent today and not drawn; the ZOH and dead
  zone drawn as their sketches; raised sub- and superscripts.
- `blockdiagram.py`: the sketch table corrected as 3.2 says (no static sketch on `filter`, `difference`, `counter`,
  `anneal`; `cusum` its own sketch or none; `expr` its expression; `lookup` and `schedule` their tables; a declared
  external law its own sketch or none; `rate:` as "rate limit"). This is in the same change, or the port brings back
  wrong sketches.
- `control.verb()`: never cuts a word (`classifier` stays `classifier`). A word it cannot make a verb of stays whole.
- Tests: the zoo's sketches by kind; `K_p` and `e^(−sτ)` are drawn with raised sub- and superscripts (no caret, no
  underscore in the SVG's text); `verb('classifier')`.

### 11.2 Step 2: the `mark` field, a maths tree, and the rung marks

- `mark(spec, block, node)` → `{math, sketch, source, said}`, with `math` the side panel's tree subset (4). It is
  read by `block_fn` (S7's nodes) and by `control._block` (the rows).
- It carries 3.1 and 3.2 (the discrete form when sampled), and the rung marks of 3.5:
  - *f*(·), *f̂*(·), and *f̂*(·) ∈ {*k*} for a decision;
  - *f*(*x*, ·) with reset and *x*<sub>0</sub> for a resident;
  - Σ *f*(*e*<sub>k</sub>) for an integrating agent (*K*<sub>i</sub> with `gain:`);
  - `external` with no law, `judge`, collectors and the `keep-*` relay.

  The source is drawn on hover, and "identified" or "declared" above the box.
- The box: the mark on top and the `function:` word beneath (the owner's decision 2). The system view's band is
  *name · rung*, with the kind dropped when the mark states the law. Small zoom puts the name before the mark (4).
- The row's sign only on a linear mark.
- The legend's lines, one per mark present.
- One tspan renderer for the tree, used for the box, the row and Export SVG: `baseline-shift` sub- and superscripts
  and a positioned hat.
- Tests:
  - every zoo block's `data-mark` and `data-source`;
  - the row's mark equals the system's for every block;
  - a resident is *f*(*x*, ·) with its reset, and an AI stepping a setting is Σ *f*(*e*<sub>k</sub>), not *C*(*z*);
  - an identified law does not revert when one window has no fit;
  - screenshots of the zoo, the resident integrator and aws-sim at 1280 wide, light and dark.

### 11.3 Later, each its own change

- **The loop faults** (1.3), in `Spec.loop` and `loop_row`. They come before 5.1 is shown as the result:
  - a block's own valves (the resident's `merges` and `rejections`, the zoo's `served2`) are drawn as *d*;
  - parallel actuators (`fixer`, `classifier`) are drawn in series;
  - parts between the controller and the valve (`lim`, `dl`) are left out of the row;
  - a controller that reaches its goal only by `affects:` is drawn as "nothing acts for it".
- **The adaptation arrow** for `adapt:` and `anneal:` (3.4: layout work in ELK and libavoid).
- **`champion:`'s running extremum on the sensor.**
- **`seek:`** (when the goal type is built).
- **The estimator's *x̂*** (a new part in the drawing).
- **PID.**
- **The retired role's plain wire** (the model has to keep a retired role).
- **The owner's `symbol:`**: not now.
