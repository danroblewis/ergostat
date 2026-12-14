# Proposal: the model forms inferred dynamics still lack

Status: proposed (2026-12-03), for the owner's decision. **Sections 2 and 4 decided and built** (2026-12-06, the
owner: "Model-language additions, yes sure"; NOTES.md, *Four model-language forms*): the `events:` sensor (SPEC §6), a
cascade's outer loop judged on what it hands on and written, two loops on one controller, and an assumed setpoint at
the median, asked (SPEC §8). Sections 1 and 3 remain proposed. Context: modelling3 (docs/MODELLING3.md, SPEC §12e3a) drafts
what `numbers/dyninfer` (stage 1 of the joint structure search, docs/proposals/joint-structure-search.md §14) infers
into the model. Section 14 of that proposal lists what was missing for drafting. modelling3 built the forms that fit
the model language as it is; this proposal is the rest, each a change to the language's concepts that only the owner
makes.

## What modelling3 drafts today, with the language as it is

| dyninfer found | drafted as | built |
|---|---|---|
| a materialization's count stocks and flows | stocks sensed `{materialization, state}`, flows sensed entering a state (`from:` where a state has several sources), a finished state a cloud | `lsqdynamics.proposal`, extended for clouds, sums and other materializations' stocks |
| an outflow's law of stock levels | its `equation:` (`c + k·stock.X`, any materialization's stock) when its forecast beat persistence held out | yes |
| a quantity an object carries | a stock sensed by SQL over the materialization's view (the field summed over its objects in its states), its flows `sum: FIELD` | yes |
| an observed controller (a loop) | an `external` block on an agent whose `kind:` is the rung its decisions show, commanded by a goal at its implied setpoint, `out:` its valves' flows, `identify:` its law, the valves `driven-by` the sensed stock | yes, with `inferred:` now allowed on goals, blocks and agents |
| a cascade | the outer controller's external block setting the inner goal (`out: goal.INNER`) | yes |
| a loop judged | its decisions held out against the line they followed (`loopjudge`), and verified the same way after it is written | yes |

## 1. Laws the equation language cannot write

dyninfer's laws choose among: levels of any stock (written today), **its time-of-day profile**, **its own recent
count** (the last step's, and the mean of the last four) and **a loop's sensor at a lag**. A law that reads one of the
last three is drafted as a measured flow, its law said in its description, so a replay or a what-if loses it.

- **Time of day.** Proposed: a function of the model's clock, `HOUR()` (0 to 24, the replay's and the live engine's
  time), and a lookup parameter called on it (`arrivals-by-hour(HOUR())`, a `table:` of 24 points). It needs the
  replay (`spec/livedyn.py`, `numbers/replay`) to carry absolute time, not only hours since the start, and the
  dimension check to know `HOUR()` is hours.
- **A flow's own recent rate.** An equation naming its own flow is refused today (a part cannot read itself). Proposed:
  `SMOOTH(flow.self, T)` allowed on the flow itself (an information delay of its own past rate breaks the algebraic
  loop, as any delay does), or a `PREVIOUS(flow.x)` of one step. Either changes the algebraic-loop check.
- **A sensor at a lag.** `DELAY3` and `SMOOTH3` are material and information delays of order three; a reading
  delivered 30 minutes late is a pure delay. Proposed: `DELAYFIXED(x, T)` (Vensim's), a ring buffer of the replay's
  steps. Until then a lagged sensor's law is drafted measured (an approximation by `SMOOTH3(stock.X, T)` would change
  its phase and is not drafted).

## 2. A flow that sums a field over events no materialization takes (built, 2026-12-06)

A quantity read off a gauge (units on hand: received in, shipped and adjusted out) is a stock whose flows are sums of
fields of raw events: `order.shipped`'s `qty`, `stock.adjusted`'s `delta`. No sensor reads that: `sum:` sums a field
over a materialization's objects as they move, and the SQL views count raw events by type (`events(type, source, at, n)`)
but carry no field. modelling3 keeps the finding (the gauge, its terms, the share of its change they explain and the
residual) as an object, `unexpressed`.

Proposed: a flow sensor `events: {source: S, type: T}` with `sum: PATH` (or none: a count) and `over:`, read from the
record by the engine as an items sensor is, kept as a running total so a reading never rescans; and the gauge's own
reading as a stock sensor `events: {source, type}, value: PATH` (its newest). This is a new kind of sensor (SPEC §6
lists exactly one of `run`, `query`, `manual`, `items`, `changes`, `builtin`, `daemon`, `journal`): the owner's
decision. Its alternative, a materialization of one object per family, is refused by modelling2 (one-event records).

## 3. Loops as first-class objects

A drafted loop is today a goal, an external block and an agent: drawn as a loop, judged and verified, but not an
object with its own page and history (section 7 of the joint search proposal names first-class loops). The objects of
`ergostat.structure` (one per loop, found to written) carry its history meanwhile. Proposed: a loop's object folded from
its draft, its judging and its verifications, linked from the block's page.

## 4. A loop seen in one regime, or a cascade's outer loop judged on its own (the outer loop built, 2026-12-06)

- A loop that acts only after a failure (the bench's `fulfil` retry) needs the failure as a state of the model (a
  valve out of action): stage 3's structure move, not a form.
- An outer loop's decision is a setpoint it hands on; modelling3 judges it by its inner loop and leaves its own
  verdict to the owner (`loopjudge`: it waits). Proposed: judge the outer by the handed value against its own
  sensed level held out, as the inner is judged by its valves.

## What the owner decides

1. `HOUR()` and lookups on it; `PREVIOUS`/self-`SMOOTH`; `DELAYFIXED`.
2. The `events:` sensor (section 2).
3. Loops as objects with a page (section 3).
