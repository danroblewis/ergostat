# Control queries: what `as control` draws (findings and the semantics chosen, 2026-12-03)

The owner's report: `all | as control` showed almost nothing, and `all | goal X | as control` showed more. "I
expected `all | goal X` to return a submodel that is centered around that goal ... I would expect a longer query with
more filters to have less content than the more basic one." This page is what was measured, what was decided, and
what changed. The language itself is in [docs/QUERYING.md](../QUERYING.md), *Narrowing and widening*.

## How it was measured

Each query was asked through the Query page's entry point (`modelquery.answer.answer`, what `GET /api/query` calls
with `source: model`) in each view, `$system` bound to the top level (`""`), on five models in their own
`ERGOSTAT_HOME`: `examples/aws-sim` with AI off (164 parts; its own goal `router-budget`, modelling's five),
`examples/aws-sim/handover` (one goal), `examples/modelling3-farm` (modelling3's twelve goals and nothing of its own),
the model query's fixture `chirp` (one goal beside modelling's three), and `shop`, a small model with a system `web`
inside `shop`, two goals on one stock in `web` and one in `shop`. Counts are the answer's: `nodes` and `edges` of the
drawing (ports included), `rows` the loop rows (`layout: row`), `parts` the parts selected.

## Findings (before the change)

| query | before | a reasonable user expects | |
|---|---|---|---|
| `all \| as control` (aws-sim, AI off) | 19 nodes: ten unconnected feed blocks, the router's loop, modelling as one box | every control loop of the model | surprise |
| `all \| as control` (modelling3-farm) | 2 nodes: one box, one feed; 12 rows | the twelve loops | surprise |
| `all \| goal model-fits \| as control` (aws-sim) | 20 nodes, more than `all`'s 19; modelling opened | model-fits' loop | **grows** |
| `all \| goal structures-placed \| as control` (farm) | 17 nodes against `all`'s 2 | its loop | **grows** |
| `all \| goal pods-enough \| as control` (shop) | 11 nodes: pods-few's loop too (they share stock `pods`), "drawn whole" said | pods-enough's loop | widens implicitly |
| `all \| goal events-explained \| as control` (chirp) | 20 nodes: three loops (they share the block `judge`) | one loop | widens implicitly |
| `all \| keep stock.pods \| as control` (shop) | both loops through `pods`, whole; 0 rows | the stock's own blocks | widens implicitly |
| `all \| goal pods-enough \| keep stock.pods \| as control` | 11 nodes, the same as `goal pods-enough` (pods-few's loop too) | less than the goal's loop | **grows** past its goal |
| `all \| goal model-fits \| goal events-explained` | 0 parts, but 2 rows | nothing | rows **grow** (1 to 2) |
| `all \| where kind = goal and system = chirp \| as control` | the whole diagram, 4 rows | that goal's loop | `where` did not narrow a drawing |
| `all \| where internal \| as control` | the whole diagram, modelling folded | modelling's loops | `where` ignored |
| `all \| where kind = goal \| as dynamics` | the whole diagram | nothing a stock-and-flow diagram draws | `where` ignored |
| `shop \| goal pods-enough \| as control` | 0 parts, 1 row | the goal's loop, or a word | rows from nothing; the goal is inside `web`, not in `shop`'s view |
| `all \| goal model-fits \| drop where internal \| as control` | nothing drawn, 1 row | nothing | rows from nothing |
| `all \| goal X \| as control`, any | `loops` listed every goal of the model | the drawn loops | the answer's `loops` not narrowed |
| `all \| goal X \| as control` on the Query page | the whole block diagram style, not the goal's row | the goal's row, as its goal page draws it | default drawing |
| `all \| goal X \| as table` | the graph's loop: missed blocks along the loop's long way round (`judge`, implied controllers) | every part of its loop | parts missing |
| `goal X \| around stock.S within 1` | never more than `goal X` (`around` walks only the parts left) | | holds; `around` narrows |
| `$system \| as control`, `SYSTEM \| as control` | the system's view, folded | the same | holds |
| `as process` | unchanged by goals (it draws materializations) | | not about loops |

Monotonicity was checked by appending each of `goal`, `keep`, `where`, `drop where`, `around`, `materialization` to `all`,
`$system`, a system and a goal, in `as control`, `as dynamics` and `as table`. Before: `as table` held (parts never
grew); `as control` grew in nodes, loops and rows (above); `as dynamics` held in node counts, but drew parts inside a
folded box that `all` drew as the box.

## The semantics chosen

- **Narrowing and widening.** Steps are narrowing (`goal`, `keep`, `where`, `drop`, `connecting`, `path`, `around`,
  `loop`, `item`, `materialization`, `budget`, `about`, `first`), widening (`loops` before a drawing or a select step,
  `with`, `follow`, `neighbours`), a change of shape (the expand steps, `show`, `sort`, `as`), or drawing only (`open`,
  `fold`, `drop edges`). A narrowing step never grows the answer: its parts, its rows, the loops drawn and the nodes
  drawn are each a subset of what the query without it answers. No step widens without saying so.
- **`all | as control`** is every control loop of the model, every system open, ergostat's own (modelling's)
  included, since `all` is everything and its parts already included them. `drop where internal` leaves them out. The
  Diagrams page and the Overview use `$system`, which is unchanged: the system's view, a system inside it one box.
- **`goal X | as control`** is X's loop and nothing else: its stock, sensors, controllers and the blocks along it (the
  long way round too), its valves, flows and disturbances. A block or a stock it shares with another loop brings no
  other loop. Its answer says `layout: row`, and a diagram panel that says no `layout` draws it as the goal's row (the
  goal page's drawing); `layout: system` draws the block diagram. This is the Design Bible's split: the query makes the
  data (the goal's loop and its row), and the answer's shape (centred on goals) chooses the default drawing; no new
  component.
- **Any other narrowing step** (`keep`, `where`, `drop where`, `item`, `materialization`) draws the blocks of the parts it
  left, a wire to a part left out ending at a port; a goal's loop is drawn whole only when the goal is among the parts.
- **`loops`** (the owner's choice of name) is the explicit home of the old picture: before a drawing or a select step
  it widens the parts to every loop through them, by loop membership: each goal's control loop holding a selected
  part, each feedback loop through one. `all | keep stock.X | loops | as control` is every loop through X;
  `all | goal X | loops | as control` is X's loop and every loop sharing its parts. Before anything else (`as table`,
  `show`) it is still the expand step listing the feedback loops, so every existing `| loops | as table` is unchanged.
  `around` is distance (stocks away, among the parts left); `loops` is membership.

## What changed

- `modelquery/answer.py`: `where` on parts narrows the drawing; `loops` widens before a drawing or a select step;
  `all | as control` opens every system; a narrowed Blocks drawing draws only what is selected (the implicit
  whole-loops widening, `_whole_loops` and the "drawn whole" note, removed); the rows and the answer's `loops` are the
  goals the steps left; the answer says `layout: row` when centred on goals.
- `modelquery/select.py`: `goal_loop` holds every block along the loop and its long way round (as Blocks draws it);
  `loops_through`, the widening.
- `blockdiagram.py`: `only_kept`, the nodes standing for the parts selected; `GET /api/graph`'s item and kind
  drawings keep their loops whole (that is the address's own drawing, not a query).
- `web/ui/.../DiagramPanel.tsx`: with no `layout` said, the answer's own; `spec/dashboards.py`: the option's words.
- Dashboards: every page design's `goal $row | as control`, `goal $goal | as control` and `about $item | as control`
  panel already said `layout: row`, and `$system | as control` is unchanged, so none needed a change.

## Open questions

- **A union of two queries.** There is no union or join of two selections in the language, and this change adds none:
  `goal X | goal Y` is the parts the two loops share (nothing, usually). Two goals' loops can be written
  `where kind = goal and name in (X, Y) | loops`.
- **`all | as dynamics`** still folds modelling into a box, as `$system` does; `all | goal X | as dynamics` then draws
  parts that `all` hides inside the box (fewer nodes, but not a subset of what `all` drew). Opening everything for
  `all` in Dynamics too would make the two views agree; left as it is, since no one asked.
- **A goal inside a subsystem from its parent** (`shop | goal pods-enough`) is empty: the parent's view holds only the
  subsystem's box. It now answers no row either; a word saying "start from web, or all" would read better.
