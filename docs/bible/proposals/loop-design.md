# Proposal: the loop-design page's additions (a query binding, four query steps, a write endpoint, two C3 options)

> **Status: built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
> (The owner, away until 6 pm on 2026-12-04, asked for a working prototype built completely; this proposal was written
> and reviewed by the Bible's 4.4 before it is built (section 6), and stays a proposal until the owner decides.) The
> feature: [docs/proposals/designing-loops-step-by-step.md](../../proposals/designing-loops-step-by-step.md); its story:
> [docs/stories/16-designing-a-loop-step-by-step.md](../../stories/16-designing-a-loop-step-by-step.md).
>
> **After the verifier's review (2026-12-04, later):** the item page's head is now asked of the design at the step
> shown (`all | definition | show name, goal, shown, said, by, rung, verdict_said | as document`, with the binding:
> `definition` with fields shown answers them as S11 fields, its YAML otherwise); the Step variable defaults to
> `none` (the newest step); the steps table gets an actions column (`Back`, the action set's verb `back`) and the
> candidates' first row is *put back the next part* (`expand`) while one is left out; a row's button asks every panel
> of its dashboard again (`state/refresh.ts`, provided by C-dashboard's EditableDashboard: ordinary reviewed code, no
> new component); a table answer's own `empty` words, when it has them, are said before the panel's; and the
> control sub-model of a bound design says no state word. No new shape, component or endpoint.

By the Bible's 4.4 this adds **no data shape and no component to section 3's list**. It is nonetheless **a real change
to the query surface**, and is named as one: a binding of a model query (`design:` and `version:`, beside `draft:`),
four model-query expand steps that each run a simulation when asked, a write endpoint a panel calls (`POST
/api/loop-design/NAME/VERB`, an action set beside `inbox` and `control`), and two options on C3 (`x: elapsed`, a
series' `ink: light`). It is written up because 4.2's rule 3 (data in neither store: a simulation, asked of a loop
design, not of the record) and rule 5 (it sounds like a new kind of panel: "a simulator page") both apply, and
because an endpoint a panel calls means stop (CLAUDE.md, *The page*).

## 1. What the page needs to draw

| Box | Data | Shape | Component |
|---|---|---|---|
| The loop | the design's goal's loop | S7 control sub-model | C10, `layout: row` (as the goal page) |
| How good it is | the test's scores, now and the step before | S2 table | C1 |
| What it does on the test | r, y, e, u over elapsed time; the step before; the test's moments | S1 series (roles r, y, e, u; x a number of seconds) + S2 marks | C3, `mode: response`, `x: elapsed`, `series` `ink: light`, `marks` |
| What you could do next | candidate moves, each tried, with buttons and a typed move | S2 table, profile *actions* | C1 with `answer: loop-design` |
| The steps | the design's history | S2 table (`field steps` of its item) | C1, a click sets a variable (B2) |
| The design at this step | its YAML | S11 document | C8, `format: code` |
| Every step | y and r per step | S1 per row | C3, repeated by the steps (B9, `$row`) |
| The process | stocks and flows, each level over the test | S6 | C9, `spark: level` |

## 2. Why it cannot be configured today (4.4 step 1)

- **The data is not in either store.** A design is simulated, not recorded. Tried: `draft: ID` answers model queries
  of the model with a draft projection in it; a loop design is a whole loop at a numbered step, so it needs its own
  binding, served by a scratch project holding the design at that step (`spec/trying.py` `scratch`'s pattern), with
  no record.
- **The test's series have no clock.** Tried, as the review asked: S1 already takes a numeric x (frequency answers,
  "x is a number: Hz"). So the answer needs **no new property**: its x is a number of seconds from the test's start,
  with its unit `s`. What is missing is on C3: it draws S1 against epoch times only, and has the `mode: response`
  reading (r's band, e and u panes on one axis) that C13's line over a number lacks. So **a C3 option `x: elapsed`**:
  a numeric x drawn as elapsed time (0 h, 3 h, 6 h; a hover "4 h 20 m"), the axis shared only with panels of the same
  clock.
- **The step before needs telling apart.** In `mode: response` the setpoint r is already a muted dash; a dashed
  "step before" would read as a second setpoint. So **a series option `ink: light`**: the same ink, a lighter weight,
  named in the legend ("step 3"). Monochrome, no hue (invariant 13).
- **A button that makes a step writes.** Actions are not queries: a write is an action set named in `ANSWERS`. Tried:
  `answer: control` writes to the model's change pipeline, not to a design. So **one action set `loop-design`**.

## 3. The additions

1. **Binding.** A model query entry may carry `design: NAME` and `version: N | latest` (bound, never spliced into the
   text). Checked by `spec/dashboards.py` as `draft:` is, and part of the query cache's key. With it, `$slice` is the
   design's goal and the query is asked of the design at that step. A design or step that does not exist answers
   empty, saying so ("no step 9: the design has 6"). Panels that read the design's item (its head, its steps) do not
   carry it: a scratch project has no record.
2. **Expand steps** (modelquery/rows.py, parse.py, complete.py), **only with a binding**: without one each answers
   empty, said (*"simulate needs a loop design: design: NAME"*). A model-side test of the model's own loop, with
   identified models, is a later proposal if the owner wants one.
   - `simulate`: `as series` the test's run, series with roles `r`, `y`, `e`, `u`, `v` (the valve's flow), `d`, and
     each stock's level (`kind: level`), x a number of seconds; `show` picks them;
   - `simulate before`: the same for the step before (empty at step 0, saying so);
   - `simulate | scores`: `as table`, a row per score: `score`, `now`, `before`, `said`, `better`;
   - `simulate | marks`: `as table`, the test's moments: `at` (seconds), `said` ("ceiling 10 → 6");
   - `candidates [PART]`: `as table`, a row per candidate move: `id`, `said`, `kind` (design or reality), `part`,
     the predicted scores, `verdict`, `verbs` (`make`); no PART, or an empty one, means every part.
3. **C3 options** `x: elapsed` and a series' `ink: light` (lib/timechart.ts and the series drawing; the readout and the
   crosshair; `SHARED_AXIS` only between panels of the same clock).
4. **Action set `loop-design`** in `spec/dashboards.py` `ANSWERS`; `web/loopdesign_api.py`, `POST
   /api/loop-design/NAME/VERB` with `{id, input}`. Verbs: `make` (a candidate's id), `step` (a move typed in the CLI's
   words), `back` (a step's n), `expand`. The maker is the person signed in; a public reader is refused, as every write.

## 4. Uses (4.4 step 2: at least two)

1. The loop-design page (the show dashboard of `ergostat.loop-design`), every box of section 1.
2. The Query page: `goal queue-short | simulate | scores | as table` with `design: tonight` beside it answers "is this
   design any good?" in one line; `candidates` lists what could be done next.
3. `x: elapsed` on its own: any S1 over elapsed time (a step test's response, a run's own timeline from its start).

## 5. What it replaces, and its cost

Replaces nothing. Cost: the binding (about 60 lines, after `draft:`), four expand steps (about 150 lines over the
feature's `ergostat/loopdesign/` functions), two C3 options (about 40 lines of TypeScript), one action set and its
endpoint (about 80 lines), their checks, and the feature's `test_loop_design_query.py` and browser smoke tests. The
editor offers `loop-design` among `answer:`'s words and `design:` / `version:` as a model query entry's keys, from
`GET /api/panel-kinds`.

## 6. Review (4.4 step 3)

Two reviewers who did not write it reviewed this proposal with the feature (2026-12-04):

- **Review A:** approve the `design:`/`version:` binding and the `design` action set. Change `clock: elapsed` into
  S1's existing numeric x, with any drawing it needs as a C3 option; restrict `simulate` to bound designs; name the
  endpoint and query steps as a change to the query surface; do not draw the step before dashed beside a dashed
  setpoint.
- **Review B:** the endpoint, the binding and the elapsed clock are exactly what CLAUDE.md says to stop for; with the
  owner's instruction to build ahead, the review must be filled in before the page is built. The head panel must not
  carry the binding; check `$row` (B9 binds a repeated copy's first column as `$row`: checked); pick one set of score
  columns; make the address a built-in projection's item with its own dashboards rather than a new default.

All taken: `clock:` is gone (S1's numeric x and C3's `x: elapsed`), `simulate` needs a binding, the change is named,
the step before is `ink: light`, the head and steps carry no binding, the score columns are this section 3's, the
action set is named `loop-design` (the word "design" alone is taken), and the address is the projection's (the
feature's section 9).

## 7. The owner's decision (4.4 step 4)

*Pending. Built as a prototype ahead of approval at the owner's instruction of 2026-12-04.*

Built on 2026-12-04 as section 3 says, with three differences found while building: the page's queries start from
`all` (`all | simulate | ...`, `all | as control` with the binding: the design holds only its own loop), so no `$slice`
is bound to the design's goal; the show page's head and steps read `$slice | items` (the item page's own); and
`definition` with a binding answers the design's YAML (no new step for the C8 box). `ink: light` is a lighter grey
of the same ink (`--ink-2`), and in `mode: response` a second query's `y` and `u` are drawn in the same panes.

## 8. Round 2 (2026-12-04, evening): built as a prototype ahead of approval, owner's instruction 2026-12-04; the owner decides

The owner's core ask, *see the plots change as each component is added*, and the structural moves. Reuse first: no new
component, no new shape, no new endpoint. What was added, each ordinary reviewed code on an existing component:

- **C3, a new option `y: {same: true}`**: every pane of the chart drawn on one scale (its values over all panes), so
  small multiples read against each other. With `split: series` (built) and the new model-query form `simulate steps`
  (every step's y on the test, oldest first, a series a step named by its move and verdict: S1 with a numeric x, as
  `simulate`'s) it is the **Every step** panel (`3b Every step` on the design's page). Considered first: a panel
  repeated by `{by: QUERY}` with `version: $row` (B9, built): it draws the same, but each copy is its own chart with
  its own scale and a copy per step (at most 24 requests), and C3 has no way to share one scale between copies;
  `split: series` is one query and one chart. The shown step over the step before (light ink) was built in round 1.
- **C9 (the Blocks diagram's `layout: row`), the row of a loop design**: while a query is bound to a design
  (`loopdesign/drawing.py`), the row is drawn from the design's own wiring: the integral its own block under the
  controller (marks.py's `Kᵢz/(z − 1)`), the error picked off to both, their outputs added by a summer; every summer of
  the design a circle with its signs (never a box saying f(·)); a feedforward's `K_ff` above the summer before the
  valve, fed from the measured disturbance in the lighter line; a cascade's inner loop (its summer, controller, valve
  and return) in a dashed frame where the outer controller's output becomes its setpoint (the inner goal not drawn as
  a row apart); a filter's `1/(τs + 1)` in the sensor's box and a second sensor's summer (or a small block saying mean,
  max, min) on the return path. A goal's page draws its rows as before (a test says so). New marks: `filter`,
  `feedforward` (marks.py's `mk`, monochrome).
- **C9's `on: {click: {set: VARIABLE, from: part}}`** on the row, as the Process grid's `{set, from: state}`: a click
  on a block sets the dashboard's variable to its part (`desk`, `desk-i`, `sensor`, the stock), the block drawn in the
  blue accent (interaction only, invariant 13), a second click lets it go; the panels that read it say *Part desk ×*
  (the panel frame's, built). The design's page declares `part` (values none) and asks `all | candidates $part`.

Cost: one C3 option, one loop-row branch (only for a bound design), one row click, one query form. The owner decides;
undoing it is deleting the `3b Every step` panel and the `on:` of `1 The loop`.

## 9. Round 3 (2026-12-04, late afternoon): built as a prototype ahead of approval, owner's instruction 2026-12-04; the owner decides

What the verifier found against the owner's ask, fixed on the same components (no new component, shape or endpoint):

- **C3, a new option `head: below`** (with `split: series`): each pane's head under its chart, a caption, as small
  multiples are captioned: the owner asked for each step's move *under* its chart. With it, a series of role `r` in
  the answer is drawn in every pane as the setpoint (the muted dash, stepping where it changed), and the chart's
  `marks:` (built) mark the test's moments in every pane, their words in the first. A test's run (`x: elapsed`) never
  says "now N" in a head: its last value is where the test ended, not a reading now. `simulate steps` now answers the
  newest step's r beside the steps' y, each in y's own unit (a wait's hours, not "items").
- **C9, the loop design's row**: a cascade's inner loop drawn as the outer row is (its integral its own block under
  its controller, its Σ a circle, its valve with the same mark as in a plain row, its return through a sensor block
  naming what it measures); an outer loop's frame holds the process, d and the stock's summer, the outer goal's
  auxiliary drawn after the frame as `f(·)`; a second sensor its own block (`× 0.5 h`, *arrivals, measured*); d is
  clickable as the blocks are, narrowing the next moves to the disturbance's (the feedforward, the second sensor, its
  noise), and the process box to the stock's (its lag, the outer loop, the cascade, the filter).

Undoing it: `head: below` off the `3b Every step` panel (its heads go back over the charts), and the branch in
`InnerLoop`.

## 10. Round 3, hands-on (2026-12-04, late afternoon): built as a prototype ahead of approval, owner's instruction 2026-12-04; the owner decides

The owner asked for "a human user developing a control system themselves, piece by piece, adding and removing
components and connections in the block diagram" and to "see the behaviour step by step". No new component and no
new shape: two options on C1 and one more word in the query binding.

- **The binding `move: $move`** beside `design:` and `version:` (bound, never text, as they are): with a move typed and
  not made, every step answers for the design *after* it (a preview): `as control` draws the part added, `simulate`
  runs it and `simulate before` is the step shown (drawn in the lighter ink), `scores` judge it against now,
  `definition` says *a preview of MOVE on step N: not recorded until Make*, `simulate steps` adds its pane last. Nothing
  is recorded until Make (the existing action set's `make`, its id the design and the move's words).
- **`candidates`** answers the typed move first (*MOVE (typed)*, its verdict, Make; or refused, saying why), and its
  answer's `complete`: what the line could become (the move names while the first word is typed, then that move's
  blocks, parts and keys, a block's numbers at their values now, the catalogue's moves that start so). A click on a
  block now also offers its removal (`remove BLOCK`, or refused with why: the valve, a cascade's inner controller).
- **A new step `tunables [PART]`**: the clicked block's numbers (every block's with none), each with the move that
  sets it (`tune desk.gain={}`).
- **C1 `input: {set, label, placeholder}`**: the typed move's line above *4 What you could do next*; the words set the
  variable as they are typed (debounced), Tab takes the first completion, Escape lets it go, Clear too. A datalist
  offers the completions.
- **C1 column format `edit` (`set`, `move`)**: *1b Its numbers*, a number in a small field; changed, it sets `move` to
  `tune BLOCK.KEY=N`, so the plots redraw before Make.
- **C9, the loop design's row**: second sensors mixed onto each other drawn nested on the return path, one summer
  each (the first mixed nearest the sensor), also inside an inner frame (an outer loop's); a design's row is scaled to
  its panel's width (`lr-fit`), never scrolled past 1280.

Considered first and not taken: a new panel kind for the move box (a component of its own: 4.2 says stop); a Make
button beside the line (the table's first row is already the move with Make, its verdict beside it).

Undoing it: drop `input:` and the `numbers` panel from `current.json`, and `move:` from the bindings; the steps and the
completion are unused then.

