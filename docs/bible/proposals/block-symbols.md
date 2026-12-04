# Proposal: what is written inside a block (the Blocks view's symbols)

> **Status: PROPOSED (2026-12-04).** Nothing here is built. The section on what exists today (1) was checked against
> the code at `b8ebef585` and seen live. Sections 2 to 6 are proposals. Each **Recommended** line is the writer's
> recommendation for the owner to decide, and none is settled until the owner says so and NOTES.md records it. This
> adds no component and no shape (Design Bible 4.4). It changes what C10, the Blocks diagram, draws inside a block and
> adds one field to S7 that carries it. It still goes through 4.4 because it changes how every control drawing reads.

The owner, 2026-12-04: *"If there are some fancy symbols for integrator blocks I would really like to see that on our
AI blocks that are serving as integrators."* And: *"If there are other symbols we can use for controllers, or some
way to assume math symbols, I know we already have some but I really don't know when or how they show up, but I want
to see more of them."*

The marks proposed below, drawn at twice a block's size ([block-symbols/marks.svg](block-symbols/marks.svg)):

![The proposed marks](block-symbols/marks.svg)

## 1. What exists today, and when each symbol shows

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
  proportional is `K_p = 0.5` written literally. The external `hpa` with its declared law is not drawn at all: it
  reads nothing (`identify:` is not a read) and nothing commands it, so it is taken for the world.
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

## 2. The proposal in one paragraph

**One mark per block, decided once on the server and drawn the same way by both drawings.** A mark is the block's
law written as the textbooks write it, either a transfer function (*K*<sub>i</sub>/*s*, *e*<sup>−sτ</sup>) or a
sketch of a static nonlinearity (the relay with its band, saturation, a lookup's curve). For a part whose law is not
known it says what kind of operator it is: *f*(·) for a memoryless map, *f̂*(·) for a fitted one, and ∫ for one with
memory. Each mark says where it came from: **declared** (the model wrote the law), **identified** (fitted from the
record), or **structural** (ergostat read it from the wiring, like a stock's 1/*s*). The owner's one-word
`function:` moves to the caption whenever there is a mark to draw, and stays inside the box when there is none.

## 3. The marks, by block type, law and goal type

Monochrome throughout: one ink, the lighter line for a sketch's axes, italic for variables and upright for operators
and numbers, as Åström & Murray set them. No fill and no colour (invariant 13).

### 3.1 Linear laws: transfer functions

| Block | Mark inside | Discrete form, when sampled | Source | Textbook |
|---|---|---|---|---|
| `proportional` | *K*<sub>p</sub> (with `−` when its valve lowers the stock) | the same | declared (`gain:`) | Åström & Murray §10.1 |
| a machine block with `gain:` and `integral-time:` (PI, declared) | *K*<sub>p</sub> + *K*<sub>i</sub>/*s*, two lines in the box; on hover, *K*<sub>p</sub>(1 + 1/(*T*<sub>i</sub>*s*)) | *K*<sub>p</sub> + *K*<sub>i</sub>*T z*/(*z* − 1) | declared | Å&M §10.2; Ogata §8 |
| PID (none in ergostat yet: written for when one is) | *K*<sub>p</sub> + *K*<sub>i</sub>/*s* + *K*<sub>d</sub>*s*, three lines | the velocity form | declared | Å&M §10.3 |
| `integral` (what `adapt:` adds), or any block ergostat sees stepping a setting by its error alone | *K*<sub>i</sub>/*s* as a fraction (1/*s* when the gain is 1 or not written) | *K*<sub>i</sub>*T z*/(*z* − 1), today's, kept in the side panel | structural, or declared with `gain:` | Å&M §10.2; Franklin, Powell & Emami-Naeini §4.2 |
| `delay`, and a block's `after:` | *e*<sup>−sτ</sup> with the exponent raised | *z*<sup>−d</sup> | declared | FPE §5.6.3 |
| `filter` with `alpha:` (EWMA) | 1/(τ*s* + 1), with τ ≈ *T*(1 − α)/α in the side panel | α/(1 − (1 − α)*z*<sup>−1</sup>) | declared | Ogata §2; Å&W ch. 7 |
| `filter` with `last: N` (moving average) | (1 − *z*<sup>−N</sup>)/(*N*(1 − *z*<sup>−1</sup>)) on hover; in the box, avg<sub>N</sub> | | declared | |
| `difference` | 1 − *z*<sup>−L</sup> | | declared | |
| a stock | 1/*s* (today's) | | structural | Sterman; Å&M §2 |
| a goal's `process:` | its fraction (today's), with `declared` or `identified` above | | declared, identified | FPE §3 |
| a sensor that polls every T | *e*<sup>−sT</sup> under *H* with the sampler's switch (port back) | | structural | FPE §8.1 |

**Recommended:** when the box is too narrow for a fraction, write it on one line (*K*<sub>i</sub>/*s*). A fraction
gets a 56 × 44 box only for one-symbol numerators and denominators: *K*<sub>i</sub> over *s*, 1 over τ*s* + 1.

### 3.2 Nonlinear laws: sketches

Each is a 28 × 24 sketch on the lighter axes, left of or above a short word, as Å&M (§3.1), Khalil (§1.2) and
Slotine & Li (ch. 5) draw them. Every one of these is a port of `bdSketch` except where it says *new*.

| Block | Sketch | Its word | Notes |
|---|---|---|---|
| `onoff` with `until:`, or a goal with `tolerance:` | the relay **with hysteresis**: a rectangle loop, an arrow up its right edge and down its left | the band under it in the caption: "on > 20, off ≤ 12" | Å&M §3.1, Åström & Hägglund's relay. With `min-on`/`min-off`, a dwell. **Recommended:** the band on hover, not in the box |
| `onoff` at one threshold | the ideal relay (a step) | | |
| `onoff` with `when: met` (a gate) | the ideal relay, mirrored | | |
| `compare` | the ideal relay; the relay with hysteresis when `back-above`/`back-below` | | A comparator is a relay. It is not a summing junction: the junction stays the error's alone (e = r − y) |
| `alarm` | the ideal relay with "alarm" | | |
| `limit` with `min`/`max` | saturation | | |
| `limit` with `rate:` | the rate limiter: saturation on the slope, written d/d*t* under it | | *new* |
| a dead band (an integral's `deadband:`) | the dead zone (today's node, drawn) | | |
| `sample` | zero-order hold, the staircase | | |
| the hold after a discrete controller | the staircase (today's ZOH node, drawn) | | |
| `lookup` | its own table as a polyline through its points, scaled to the box | | *new*: the real curve, not a generic one |
| `schedule` | its table against the clock, the same way | | *new* |
| `select` | `max`, `min` or `first`, upright | | Simulink's MinMax block writes the word. A switch is Simulink's switch symbol, if ergostat ever has one |
| `expr` | the expression itself when it fits (`2a − b`); else *f*(·) | | the expression is the law |
| `timer` | ≥ *T*, upright | | |
| `counter` | Σ, with "reset 1d" under it | | |
| `budget` | its levels as a staircase | | |

### 3.3 The samplers

| Part | Mark | Source |
|---|---|---|
| sampled every T (a discrete controller's input) | the switch, closed once every *T*, with *T* under it (port back: today it is an empty box) | structural |
| sampled on events (`on: {event: …}`) | the switch with a short impulse train over it in place of *T* | structural |
| sampled on a level (`on: {level: …}`) | the switch with Δ = 2 (send-on-delta) or ↑ 12 (level crossing) in place of *T*: Åström & Bernhardsson's Lebesgue sampling | structural |
| a sensor polling every T | the switch drawn in the sensor (port back) | structural |

### 3.4 Goal types

A goal type adds parts, and the parts get the marks above. What is new is how the parts relate to each other.

| Goal type | What it adds | Mark | Textbook |
|---|---|---|---|
| `adapt: {setting: …}` | an `integral` block stepping a setting that another block reads as `${NAME}` | *K*<sub>i</sub>/*s* on the integral (ln when `scale: log`: *K*<sub>i</sub>/*s* on ln σ), and **the adaptation arrow**: a diagonal arrow through the block whose parameter it sets, which then shows *C*(θ). The setting's wire runs into the arrow's tail | Åström & Wittenmark, *Adaptive Control* §1.2: an adjusted parameter is drawn as an arrow through the block. MRAS (§5) and gain scheduling (§9) draw it this way |
| `adapt: {sets: goal.G}` | a cascade: the outer loop sets the inner loop's setpoint | the inner loop's frame *T*<sub>G</sub>(*s*) (today's) and *K*<sub>i</sub>/*s* in the outer slot | FPE §4.4, cascade |
| `anneal:` | an `anneal` block: *T* ← *c T* per event | **Recommended:** *c*<sup>k</sup> (a geometric schedule) in the box, with the adaptation arrow into the block that reads the temperature. Not a controller of an error, as SPEC already says | Kirkpatrick et al.; drawn as a schedule |
| `champion:` | a projection, no block | a mark on the **sensor**: min<sub>k</sub> (or max<sub>k</sub> with `better: higher`), a running extremum, because the goal reads the winner's score | |
| `drift:` | a `cusum` block that gates its goal's reopening | its sketch: a sum rising and floored at 0, with the threshold *h* dashed, and CUSUM under it. It sits between the sensor and the summing junction, because it decides when the error counts | Page (1954); Basseville & Nikiforov ch. 2 |
| `seek:` (proposed, not built) | extremum seeking | the cost curve *J*(θ) as a parabola with its point, and *k*/*s* under it. Open, it shows the textbook loop: dither *a* sin ω*t*, high-pass *s*/(*s* + *h*), ×, *k*/*s* | Krstić & Wang (2000); Ariyur & Krstić |
| an estimator (`identify:`, a Kalman filter in modelling, `structure discovery`) | a block that puts out a state estimate | *x̂* in the box, its inputs *u* and *y*, and its output wire *x̂* | FPE §7.7; Å&M §7.2 (observer) |
| a goal's setpoint | *r* on the wire into the summing junction, as today; when a `schedule` or another block sets it, that block's mark feeds *r* | | |

### 3.5 Who fills it: a mark for each rung

Invariant 4: never just "agent". The rung stays in the caption under the box, as today. The mark inside says what is
known of the agent's **law**. Ergostat cannot know an AI's or a person's law, so it never invents one: it says what
kind of operator the agent is.

| Rung | Mark when no law is declared or identified | Why |
|---|---|---|
| **AI, resident** (`resident:`) | ∫ with a reset mark and *x*<sub>0</sub> (3.6) | a controller with state: what it was given accumulates, and it is reset at handoff to its note |
| **AI, a run each time** | *f*(·) | memoryless across runs: each run starts fresh from its prompt and what it reads, so it is a static map sampled on its trigger. Its sampler in front of it says when |
| **narrow AI** | *f̂*(·) | a map fitted from data (the hat is the textbook's mark for an estimate). With a prediction's confidence, nothing more inside |
| **program** | *f*(·); its law's mark when it declares one (`gain:`, `integral-time:`) or one is identified | |
| **rule** (the built-ins) | its law, 3.1 and 3.2 | the law is the rule |
| **decision** (a written decision) | the lookup's mark, its table drawn | a decision table is a lookup |
| **person** | *f*(·) | the same honesty as AI: a person has memory, but ergostat does not model it. **Alternative** (not default): the human-operator crossover model, *K e*<sup>−τs</sup>/*s* (McRuer), only as an identified law |
| **retired** | the box is gone, and its path is drawn as a plain wire with "retired" in the caption | invariant 4: a retired role is shown as a success. A gain of 1 with no work in it |
| **an emit block** (an event rule) | an impulse train: three arrows up from a base line (Σ δ(*t* − *t*<sub>k</sub>)) | an event rule puts out events, not a level |

With `function:` the owner's word goes to the caption ("integrate · AI, resident (sonnet)") whenever a mark is drawn.
**Recommended:** in the row, where the caption is only the name and the rung, the word replaces the name only when
the owner asks for it with a `draw:` option. The default keeps the name.

### 3.6 The resident AI controller: what to draw (the owner's main ask)

A resident (`resident:`) is one long-lived session. Each turn adds what it was given to its context. When the context
grows past `handoff:`, it writes a note for its successor and a fresh session starts from that note. So it is a
controller **with state**, which no other AI block in ergostat is.

The options, honestly:

1. **1/*s*.** This is the transfer function of an integrator. It is wrong here for three reasons. It claims a
   linear law. It claims the output *is* the integral of the input. And in ergostat 1/*s* already means a stock, so
   the resident would read as a stock. **Not recommended.**
2. ***K*<sub>i</sub>/*s* (integral action).** This claims the resident steps its output by the error with a gain. It
   does not. **Not recommended,** except when ergostat sees it doing exactly that (below).
3. ***z*<sup>−1</sup> (a memory element).** This is faithful to "state", but a textbook reads it as one step of
   delay, and a resident remembers much more than one step. **Not recommended.**
4. **The state-space form, *x*<sup>+</sup> = *g*(*x*, *w*), *u* = *f*(*x*, *w*).** This is the most exact, but it is
   too long for a box and unfamiliar to most readers. **Kept for the side panel.**
5. **∫ with a reset and its initial condition *x*<sub>0</sub> (Simulink's resettable integrator).** ∫ is an
   operator's sign, not a transfer function. It says "accumulates" and claims nothing linear. What a resident does to
   its inputs is accumulation: each turn's batch is added to the context. A handoff is a reset, and the note is the
   new initial condition. That is exactly a resettable integrator with an external initial condition. What it does
   **not** say is that the output is the integral. So the side panel says *u* = *f*(*x*, *w*): the decision is the
   agent's own and is not identified. **Recommended.**

**Recommended mark:** an upright ∫ in the box, a small reset arrow on its bottom edge (drawn only when the block has
`handoff:`, which every resident has by default), and *x*<sub>0</sub> at its top right. The caption is "integrator ·
AI, resident (sonnet)". The side panel's math reads: *x* = ∫ *w* d*t* (its context: what it was given, turn by turn),
reset to *x*<sub>0</sub> (its handoff note) at each handoff; *u* = *f*(*x*, *w*), *f* not identified. Its hover says
the same in words: "a controller with memory: it keeps what it was given (∫) and starts again from its note at each
handoff; what it does from there is its own".

**The other integrator.** An AI block, resident or not, that steps a setting by its goal's error alone is doing
integral action. Ergostat already detects this structurally (`setting_of`, reads only the error, 1.1) and draws
*C*(*z*). Then the mark is *K*<sub>i</sub>/*s* (structural), with ∫ added only when it is also resident. So the two
marks never mean the same thing. *K*<sub>i</sub>/*s* means it integrates the **error**. ∫ with a reset means it
**remembers** its inputs.

A note on the example. `examples/resident-integrator`'s block is an integrator in the software sense: it merges
changes. Its loop holds `ready-changes ≤ 0` by acting on each ready change, which makes it an on/off-like actuator
of a stock that is itself the integrator (1/*s*). The ∫ mark is right for it because it is resident, not because it
merges.

## 4. When a mark is shown, and how it sits with the name

- **Inside the box:** the mark only. **Under it** (row) or **in the top band** (system): the name, then the
  function word if there is one, then the rung. Today's places for name and rung are kept.
- **No mark when nothing is known:** a block with no law, no rung mark that fits and no `function:` keeps its name
  inside, as today. **Recommended:** none is left once every rung has a mark (3.5).
- **Where the mark comes from** (invariant 11). The S7 node gets one field, `mark: {tex, sketch, source, said}`:
  - `tex` is the symbol in a small fixed subset: italic letters, sub- and superscripts, fractions.
  - `sketch` is a named sketch or a table's points.
  - `source` is `declared`, `identified` or `structural`.
  - `said` is the words used on hover and in the legend.

  An identified mark carries "identified" above the box (today's word), with when and how it was fitted on hover. A
  declared one carries "declared" when it states an assumption about the world (an external block's `law:`), and
  nothing when the block is ergostat's own and simply executes its law. A structural mark carries nothing. An
  identified law replaces *f*(·) or ∫ only for as long as it is identified. Removing it brings the rung's mark back.
- **The row and the system agree.** `control.py` reads the same `mark` as the system view does. `LAWS` and `verb()`
  are then used only when there is no mark and no `function:`.
- **Size.** A mark is drawn at the block's text size: 13 px in the system view and the row's 15 px. A sketch is
  28 × 24 at 100 % zoom. A fraction needs a 44-px-high box, which every block has. Below 60 % zoom, sketches and
  fractions become their one-line word (`relay`, `Kᵢ/s`) so they stay legible. Below 35 % only the box and the name
  are drawn, as a map reads at that scale. A mark is never wider than its box: a long expression falls back to
  *f*(·), with the expression on hover.
- **Light and dark.** Marks use the ink token. A sketch's axes use `--muted`, as `.bd-sketch .bd-axis` already does.
  There are no fills, so dark mode is only a change of tokens. Grey still means "nothing moved in the window" (C10),
  and a mark greys with its block.
- **The legend** ("How to read the block diagram") adds one line per mark shown in the drawing, and only those: "∫,
  reset: a resident, a controller with memory"; "a relay with its band: on/off with hysteresis"; and so on.

## 5. Before and after

Each pair shows one loop row. Boxes are 56 × 44. The caption under each is unchanged unless it says so.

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

After (the loop as it is: the resident is the controller, its valves are *v*, and only `suites-passed` is *d*):

```
 r ─►( Σ )─ e ─►┌────────┐── v ─►( Σ )─►┌──────┐── y ─►
 ≤0    −▲       │  ∫  x₀ │   −    ▲ +   │  1   │
       │        │   ↑    │        d     │  ─   │
       │        └────────┘   suites-    │  s   │
       │        integrator    passed    └──────┘
       │        integrate · AI,        ready-changes
       │        resident (sonnet)       stock, changes
       └──────────── yₘ ◄─ [ count ] ◄────────────┘
```

(The controller slot and *d* are fixed by the loop analysis's own fix, which is outside this proposal. The mark is
this proposal.)

### 5.2 A PI loop (a program with `gain:` and `integral-time:`)

```
 Before:  ─► [ scale ]     caption: scaler · program
 After:   ─► ┌──────────┐  caption: scaler · scale · program
             │ Kₚ +     │  above: declared
             │   Kᵢ/s   │  hover: u = Kₚ(e + (1/Tᵢ)∫e dt), Kₚ = 0.4, Tᵢ = 10m, every 1m: Kₚ + KᵢT z/(z − 1)
             └──────────┘
```

### 5.3 On/off with hysteresis (`onoff`, `until: "<= 12"`, goal `depth <= 20`)

```
 Before (system):  [ relay ]                  (row:)  [ on/off ]
 After  (both):    ┌──────────┐
                   │   │ ┌──  │   caption: relay · on/off · rule
                   │ ──┼─┘↑   │   hover: u = 1 while y > 20, 0 once y ≤ 12 (a relay with hysteresis)
                   │   ↓ │    │
                   └──────────┘
```

### 5.4 A cascade (`adapt: {sets: goal.inner}`)

```
 Before:  r ─►(Σ)─►[ C(z) 0.5 z/(z−1) ]──►┌ T_inner(s) ─────────────────────┐
                    (row: adapt)          │ (Σ)─►[ relay ]─►[ pump ]─►[P] │
                                          └────────────────────────────────┘
 After:   r ─►(Σ)─►┌──────┐── r_inner ─►┌ T_inner(s) ─────────────────────────────┐
                   │  Kᵢ  │             │ (Σ)─►[⎍ relay]─►[ f(·) ]─►[ 1/s ] │
                   │  ──  │             │       rule      pump·program       │
                   │  s   │             └──────────────────────────────────────┘
                   └──────┘  caption: outer-adapt · rule; hover: KᵢT z/(z−1), once per reading
```

### 5.5 An adapt loop (`adapt: {setting: sigma}`; `mutate` reads `${sigma}`)

```
 Before:  r ─►(Σ)─►[ ▭ ]─►[ C(z) ]   (the setting's wire ends here: nothing shows that mutate reads it)
          ... ─►[ mutate ]─►[P]─► y
 After:   r ─►(Σ)─►[ T ]─►┌──────┐── σ ──┐
                   sampler │ Kᵢ/s │       │ (the adaptation arrow)
                          └──────┘   ┌───╱──────┐
                       on ln σ        │  C(σ)╱  │  caption: mutate · program
                                ... ─►│   ╱     │─► ... ─► y
                                      └──────────┘
```

## 6. What it costs

- **Server.** One function, `mark(spec, block, node)`, in `blockdiagram.py`, used by `block_fn` and by
  `control._block`. It adds the `mark` field to S7 nodes and to rows. About 200 lines, and the unit tests for each
  row of 3.1 to 3.5.
- **Page.** `Blocks.tsx` gets the sketch port (`bdSketch`, about 20 lines), the sampler's switch, raised sub- and
  superscripts (a small `MathText`, as `richSvg` and `bdPower` were), the adaptation arrow and the reset mark. These
  are options of C10, not a new component. Its legend lines go in the same file.
- **Tests.** A browser test that draws the zoo model and finds each mark (`data-mark` on the box), and the existing
  smoke suite.
- **Nothing in the YAML changes.** `function:` keeps its meaning and only its place.

## 7. Alternatives considered

- **Leave the names inside and put symbols only on hover.** It costs nothing, but it fails the owner's ask and
  invariant 13: the textbooks put the function in the block.
- **A legend of icons by rung (a robot, a person).** Decoration, not math. It would be the chips and badges
  invariant 13 forbids.
- **Draw the resident as 1/*s* or *K*<sub>i</sub>/*s*.** See 3.6 options 1 and 2: it claims a law the agent does
  not have.
- **One symbol for every AI (*f*(·)).** This is honest, but it loses the one real distinction an AI has in the loop,
  memory or none.
- **Let the owner write the mark (`symbol: "∫"` on the block).** This is tempting and simple. But a mark is a claim
  about the law, so an owner's mark would read as declared. **Recommended:** not now. `function:` already gives the
  owner a word, and a declared law (`gain:`, `law:`) gives the mark.
- **MathML in the SVG.** The server already writes MathML for the side panel. In the box, a small subset drawn with
  tspans is lighter and is what the vanilla page did.

## 8. Open questions for the owner (with recommendations)

1. **The resident's mark: ∫ with reset and *x*<sub>0</sub>?** Recommended: yes (3.6). The alternative is the
   state-space form in the box, which is exact but long.
2. **An ad-hoc AI's mark: *f*(·), or its name as today?** Recommended: *f*(·). The name stays in the caption.
3. **A person: *f*(·), or the crossover model?** Recommended: *f*(·). The crossover model only as an identified law.
4. **Does `function:` stay inside the box when there is a mark?** Recommended: no, it moves to the caption. Inside
   only when there is no mark.
5. **Port the sketches first, as a separate change, before the new marks?** Recommended: yes. It is a port (CLAUDE.md)
   and needs no decision, and it shows the owner most of 3.2 at once.
6. **The resident's loop (1.3: its controller slot and its valves as *d*).** That is a fix to `Spec.loop` and
   `loop_row`, not to marks. Recommended: a separate change, made before 5.1 can look as drawn.
7. **The `adapt:` arrow** needs the block that reads `${NAME}` to be found from the model. It is already known
   (`made_by`, the setting's readers). Is a diagonal arrow through a block acceptable in ergostat's drawings?
   Recommended: yes. It is the textbooks' mark, and nothing else in the drawing uses a diagonal.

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

*(left blank)*
