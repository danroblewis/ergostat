# Proposal: the loop-design page's additions (a query binding, an answer property, an action set)

> **Status: built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
> (The owner, away until 6 pm on 2026-12-04, asked for a working prototype built completely; this proposal is written
> and reviewed by the Bible's 4.4 before it is built, and stays a proposal until the owner decides.) The feature:
> [docs/proposals/designing-loops-step-by-step.md](../../proposals/designing-loops-step-by-step.md).

By the Bible's 4.4 this adds **no data shape and no component to section 3's list**. It adds one property to an
existing shape's answer (S1's `clock: elapsed`, drawn by C3), one action set (`design`, beside `inbox` and `control`),
one binding of a model query (`design:` and `version:`, beside `draft:`), and five model-query expand steps. It is
written up because 4.2's rule 3 (data in neither store: a simulation, asked of a design, not of the record) and rule
5 (it sounds like a new kind of panel: "a simulator page") both apply.

## 1. What the page needs to draw

The loop-design page (the feature's section 9) shows, for one design at one step:

| Box | Data | Shape | Component |
|---|---|---|---|
| The loop | the design's goal's loop | S7 control sub-model | C10, `layout: row` (as the goal page) |
| How good it is | the bench's scores, now and the step before | S2 table | C1 |
| What it does on the bench | r, y, e, u over 12 simulated hours; the step before; the bench's moments | S1 series (roles r, y, e, u) + S2 marks | C3, `mode: response`, `series` dash, `marks` |
| What you could do next | candidate moves, each simulated, with buttons | S2 table, profile *actions* | C1 with `answer:` |
| The steps | the design's history | S2 table (`field steps` of its item) | C1, click sets a variable (B2) |
| The design at this step | its YAML | S11 document | C8, `format: code` |
| Every step | y and r per step | S1 per row | C3, repeated by the steps (B9) |
| The process | stocks and flows, each level over the bench | S6 | C9, `spark: level` |

Every box is an existing component drawing an existing shape. What is missing is how the data reaches them.

## 2. Why it cannot be configured today (4.4 step 1)

- **The data is not in either store.** A design is simulated, not recorded: its series exist only when asked. No
  SQL or PromQL query reaches them, and the model query asks the model, not a design. Tried: `draft: ID` (the
  projection editor's binding) answers model queries of the model with a draft *projection* in it; a design is a
  whole loop at a numbered step, so it needs its own binding: **`design: NAME, version: N`** beside `model:`, served
  by a scratch project holding the design at that step (`spec/trying.py` `scratch`'s pattern), with no record.
- **The bench's series have no clock.** C3 draws S1 against epoch times: a bench answered as times from 1970 would
  read "Jan 1 1970", and as times from now would read as a forecast, which it is not. Tried: C13 XY `form: line`
  with x in hours draws y against elapsed time, but has no `mode: response` (r's band, e and u panes on one axis), the
  reading a control engineer expects. So **S1 gains an answer property `clock: elapsed`** (times are seconds from 0),
  and C3, when the answer says it, writes its axis and readout as elapsed time (0 h, 3 h, 6 h; a hover "4 h 20 m").
  Data, not an option: the answer knows its clock; no configuration can get it wrong.
- **A button that makes a step writes.** Actions are not queries: a write is an action set named in `ANSWERS`. Tried:
  `answer: control` (accept or dismiss a loop's proposal) writes to the model's change pipeline, not to a design.
  So **one action set `design`**, verbs `make`, `back`, `expand`, `reduce`, posted as the others are (`{set, id,
  verb, input}` to `POST /api/design/NAME/VERB`), refused to a public reader.

## 3. The additions

1. **Binding.** A model query entry may carry `design: NAME` and `version: N | latest` (bound, never spliced into the
   text; `$design` and `$version` from the address and the page's variables). Checked by `spec/dashboards.py` as
   `draft:` is (a name, a version a whole number or `latest`). With it, `$slice` is the design's goal (`goal G`), and
   every model query is asked of the design at that step. A design or step that does not exist answers empty, saying
   so ("no step 9: the design has 6"), never failing.
2. **Expand steps** (model query, modelquery/rows.py; each with a design binding, and also without one, of the
   model's own goal, its valve ideal and its inputs at their declared rates, so the goal page may use them later):
   - `simulate`: `as series` the bench's run, series with roles `r`, `y`, `e`, `u`, `v` (the valve's flow), `d`,
     and each stock's level (`kind: level`), the answer `clock: elapsed`; `show` picks them;
   - `simulate before`: the same for the step before (empty at step 0, saying so);
   - `simulate | scores`: `as table`, a row per score: `score`, `now`, `before`, `said`, `better`;
   - `simulate | marks`: `as table`, the bench's moments: `at` (seconds), `said` ("setpoint 10 → 6");
   - `candidates`: `as table`, a row per candidate move: `id`, `said`, `kind` (design or reality), `part` (the block
     it is about), the predicted scores (`missed`, `offset`, `overshoot`, `swings`), `verdict`, `cost`, `best`,
     `verbs` (`make`).
   Completed and checked in the query box as every step is (modelquery/complete.py).
3. **`clock: elapsed`** on an S1 answer; C3 draws its axis as elapsed time. lib/timechart.ts, one branch.
4. **Action set `design`** in `spec/dashboards.py` `ANSWERS`; `web/design_api.py`. C1's buttons already answer
   through a set (`answer:` on `table` is offered today).

## 4. Uses (4.4 step 2: at least two)

1. The loop-design page (`/loop-designs/NAME`), every box of section 1.
2. The goal page, later and only if the owner asks: "how this loop answers a step" (`$slice | simulate | show r, y,
   u | as series`, no binding: the model's own loop on the bench), beside the record's response.
3. The Query page: `goal queue-short | simulate | scores | as table` answers "is this loop any good?" in one line;
   with `design: tonight` beside it, of a design.

## 5. What it replaces, and its cost

Replaces nothing. Cost: the binding (about 60 lines, after `draft:`), five expand steps (about 150 lines over the
feature's `ergostat/design/` functions, which do the work), one C3 branch (about 20 lines of TypeScript), one action
set (about 60 lines), their checks, and the tests of the feature's section 14 (`test_loop_design_query.py`, the
browser smoke test of both pages). The editor offers `design` among `answer:`'s words, and `design:` / `version:` as
a model query entry's keys, from `GET /api/panel-kinds` as it offers the others.

## 6. Review (4.4 step 3)

*To be written by a reviewer who did not write this proposal: their verdict (approve, reject, or "an option on C-N
instead") and what to change.*

## 7. The owner's decision (4.4 step 4)

*Pending. Built as a prototype ahead of approval at the owner's instruction of 2026-12-04.*
