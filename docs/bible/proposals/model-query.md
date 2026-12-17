# Proposal: the model query, a source with its own query language

> **The user guide is [docs/QUERYING.md](../../QUERYING.md)** (`ergostat help querying`): how to write a model query,
> every step, reading and shape as built, and a cookbook. This proposal is the design and its review rounds, written
> for reviewers; where the two differ, the guide and the code (`ergostat/modelquery`) are right.

> **Status: ACCEPTED (owner, 2026-11-29, D7), revision 3.** Section 9's three questions stay open for the
> component sheets to settle.
> Revision 1 called it a source; the review (section 10) asked for a generator, after the owner's rule of 2026-11-25;
> the owner then decided it is a **source**, because it has a query language written as text and answers in one of
> the Bible's shapes (NOTES.md, *Four sources*). Revision 3 gives it that language, makes the queries it writes
> unwritable by hand, and settles what drawing the component sheets turned up (section 11).

The owner, 2026-11-29: *"We have graph data to display. We already have the graph, it is our model. ... What we need
is a way to query the graph data, then dynamically generate the promql and sql."* *"'the subgraph must contain this
list of stocks and every stock that connects them' ... another common query would be 'shortest path'. Removing nodes
or edges by type or property."* And on what it is: *"A model query is a source, and it is a source because it has a
query grammar that can be written in text. It is a generator, but it is not a generator because it generates promql
and sql and event queries, it is a generator because it follows the source interface ... it hides the complexity of
generating those things, and it restricts the user's ability to break the data shape by making the promql / sql /
event queries itself in a way that the user can't edit directly. The user has to edit the queries by editing the
model query text."* *"The model queries will be the new interface for our UI components, the others will be
supported for edge cases. But the model should not be a lot of text entry boxes and drop-downs, it should be its own
grammar."*

## 1. What it is for

Every diagram on every page is **a subgraph of the one model** (invariant 8: one control system), drawn in one of
the three views. The Overview's compact diagrams, a goal's loop, an AI block's valve with its neighbours, an item's
path through the chain, a materialization's states: each is the same model with some parts selected. A panel needs a way
to say which parts, and nothing else. The readings each part shows follow from the part, so the panel never writes
them. The same selection serves the other components: "the rates of these three flows" (C3), "this system's stocks
with their levels" (C1), "modelling's goals against their setpoints" (C1).

## 2. A source, the fourth (D7)

ergostat's sources are its four query languages (Bible 5.1 as amended, NOTES.md *Four sources*):

| source | its language | answers |
|---|---|---|
| `promql` | PromQL | S1, S2 |
| `sql` | SQL over the item views | S1, S2, S3, S4, S5 |
| `events` | the record's expression language (eventquery.py: `type == 'valve.opened' and item == 'x'`) | S10, counts as S1 or S2 |
| `model` | the model query (this proposal) | S6, S7, S8, S5, and its parts' readings as S1 or S2 |

A model query **writes** the PromQL, SQL and event queries its answer needs, asks them, and joins their answers to
the structure it takes from the model. Those queries are shown (the editor's "Compiled", read-only) and are never
edited: to change what is asked, the owner changes the model query. So a model query's answer always has its shape.
An owner who wants a number the model query does not give writes a panel in PromQL, SQL or the events language;
"Copy as a custom panel" starts one from a compiled query, which is then that panel's own and not linked.

## 3. What exists today

There was never a query format for this. `GET /api/graph` (web/server.py, `head == "graph"`) takes these selections
as address parameters, and the `diagram` panel kind holds them as one `address` string (spec/dashboards.py):

| parameter | selects, today | where |
|---|---|---|
| `view` | the drawing: dynamics, blocks, process | server.py |
| `system` | without a systems tree, the system's members (graph.select); with one, fold's `focus`: the system drilled into. Ignored when `around` is set | graph.select, server.py, fold.py |
| `around` + `depth` | the parts near a part: undirected adjacency, no information links, 2 × depth rounds; `around=loop/NAME` a **goal's control loop** (its stock, controller, sensors, valves, every flow of the stock) | graph.py `select` |
| `item` | the parts one item passed through, with its numbers on each stock and runs on each valve | server.py `_subset` |
| `materialization` | the parts a materialization touches | `_subset` |
| `open` | the subsystems drawn unfolded; only in the whole-system drawing, never with `around` or `item` | fold.py |
| `internal=hide` | ergostat's own subsystems left out (the Overview's) | fold.internal_below |
| `materializations`, `by`, `paths` | the process view's selections | `_process` |

And two reductions that are not parameters: the panel's `compact` is the page's own (ui/.../diagram/reduce.ts: drops
auxiliaries, gap and desired parts, connectors), and the Blocks view ignores `around` and draws whole loops only.

Feedback loops (R1, B1) have no selection today: `causal_loops` only marks their edges. `/api/loop-control` is a
goal's *analysis* (identified process, law, Bode, proposals), not a drawing.

The readings are already ergostat's: the snapshot's stock values and flow rates (state.py), `graph.readings` (each
sensor's latest, each valve's position), r from the goal's `hold` (blockdiagram.py). No diagram has ever needed
PromQL. What is missing is a way to **say** a selection beyond these, to compose them, and to use one outside a
diagram.

## 4. Why it cannot be configured with what the Bible has

- **SQL**: the model is not in the index. The proposed model views (Bible C.0) make its parts rows, so "the stocks of
  chirp" is SQL; a path or "what connects these" would be a recursive CTE over an edge view, and the readings would
  still be written by hand per part.
- **PromQL** holds readings, not structure. `$system_stocks` (5.2, proposed) is the nearest: a list of names by
  kind and system.
- **The address parameters**: fixed, not composable (`around` and `item` cannot be combined), and only for the
  diagrams.

## 4. Why SQL and PromQL cannot say it

- **SQL**: the model is not in the index. The proposed model views (Bible C.0) make its parts rows, so "the stocks of
  chirp" is SQL; a path or "what connects these" would be a recursive CTE over an edge view, and the readings would
  still be written by hand per part.
- **PromQL** holds readings, not structure. `$system_stocks` (5.2, proposed) is the nearest.
- **The address parameters**: fixed, not composable, only for the diagrams.

## 5. The language

### 5.1 The graph it queries

One **directed graph of the model's parts**, built from the compiled spec, the same for all three views. Only model
parts are nodes, named `kind.name` as the model names them:

| node kind | what it is |
|---|---|
| `stock`, `flow`, `auxiliary`, `parameter` | the dynamics parts |
| `sensor`, `controller`, `valve` | the three roles (invariant 2) |
| `block` | an agent (person, AI, narrow AI, decision, program, rule), with its rung |
| `goal` | a goal: its setpoint and what it keeps |
| `materialization` | a materialization: what the process view draws the states of |

| edge kind | from → to |
|---|---|
| `flow` | a stock → its outflow; an inflow → its stock |
| `information` | a part a flow or auxiliary is driven by → that flow or auxiliary (`driven-by:`, with its sign) |
| `signal` | stock or flow → its sensor → the controller reading it → the valve it sets → the flow the valve moves; goal → its controller |
| `fills` | a block → the role it fills |
| `counts` | a materialization → the stock or flow it counts |

Everything else a view draws is **derived after the query**, never selectable: clouds, gaps, desired levels,
shadows (dynamics.py), summing junctions, setpoints and wires (blockdiagram.py), a materialization's states and moves.
Systems are not nodes: `fold` and `in` speak of them. **Blocks** drew every goal's loop a selected part belongs to,
whole; since 2026-12-03 it draws what is selected and no more (a narrowing step never grows the answer), a goal's
loop whole when the goal is selected, and the explicit widening step `loops` draws every loop through the parts
(docs/QUERYING.md *Narrowing and widening*; docs/proposals/control-queries.md). **Process** draws the selected materializations' states and moves; a selected stock or flow brings in the
materialization that `counts` it.

### 5.2 A query

A model query is a start and a pipeline of steps, `|` between them, as text:

```
chirp
| connecting stock.tasks-pending, stock.tasks-running
| drop edges information
| as dynamics
```

In a panel's YAML it is a string, as SQL and PromQL are:

```yaml
- panel: dynamics
  title: Stocks and flows
  query:
    model: |
      $system | drop edges information
  draw: {levels-only: true}
  on: {click: {stock: {set: stock, from: id}}}
```

The start is a system (`chirp`, `modelling`, `$system`) or `all`. A system's start is its **view** (docs/proposals/hierarchical-views.md, phase 2, the owner's decision of 2026-12-01): what it contains by spec/scope.py (its own parts and those an edge brings into it, ancillary there), through a system with nothing of its own to its one child, and a `system.C` part for each direct child, never what stays inside a child; `$system` at the top level (`""`) is the top level's view; `all` is every part of the user's systems. ergostat's own
bookkeeping (its built-in materializations, the systems of a template marked internal such as modelling, and their
parts: what `drop where internal` drops) is a system of its own named `ergostat` (owner, 2026-12-16): `all`, `$system`
and a user's system leave it out, `ergostat` starts from it alone, and the group `(all; ergostat)` is everything. It is
a separate scope of the one model (invariant 8), not removed: steps that read runs as evidence (`runs`, `made`,
`writers`, `lineage`, `causes`, `caused`, the work log) still read them, and `all | events` is the whole record. A cap (`budget`) is in every system above the blocks it covers (spend adds up), and `costs` still counts a system with everything inside it. "S and everything below it" is `all | where in S`. Steps apply in
order, each to what the last left. With no steps, a system is today's whole diagram of it. Line breaks are spaces;
`#` starts a comment.

### 5.3 The grammar

```
query      = start { "|" step } ;
start      = system | "all" | "ergostat" ;
step       = connecting | path | around | goal | loop | item | materialization
           | keep | drop | fold | as ;

connecting = "connecting" part { "," part } [ along ] ;     (* along flow, unless said *)
path       = "path" part "to" part [ along ] ;             (* shortest; along flow, information *)
around     = "around" part [ "within" int ] [ along ] ;    (* within 1, along every edge kind *)
goal       = "goal" name ;
loop       = "loop" name ;                                  (* a feedback loop: R1, B1, or its name *)
item       = "item" ref ;
materialization = "materialization" name ;
keep       = "keep" ( part { "," part } | "where" cond ) ;
drop       = "drop" ( "where" cond | "edges" kinds ) ;
fold       = "fold" system { "," system } ;
as         = "as" ( "dynamics" | "blocks" | "process" | "graph" | "parts" | "series" ) ;

along      = "along" kinds ;
kinds      = edgekind { "," edgekind } ;                    (* flow information signal fills counts *)
cond       = term { ( "and" | "or" ) term } ;
term       = [ "not" ] ( prop | prop op value | prop "in" "(" value { "," value } ")" | "(" cond ")" ) ;
op         = "=" | "!=" | "~" | "<" | ">" | "<=" | ">=" ;   (* ~ : a glob, tasks-*; < >: numbers, durations *)
part       = nodekind "." name | variable ;
system, name, ref = word | variable ;
variable   = "$" word ;
```

A bare property is a test of true (`drop where internal`). `as` comes last when given; without it the component
takes the answer it draws (C9 dynamics, C10 blocks, C11 process, C3 series, C1 parts).

**Variables are values, never text.** `$stock` holds a whole part (`stock.tasks-running`, set by B2 `from: id`) or a
name, and stands where a part or a name stands; it is a token of the parse, never spliced into the text, so no value
can change what a query means (as SQL's bound parameters: Bible 5.2). A repeat-by copy (B9) has `$row`, the `id` of
its row.

### 5.4 The steps

| step | selects | today |
|---|---|---|
| `connecting a, b, ...` | the parts named, and every part on a walk between two of them, `along` (default `flow`) | new |
| `path a to b` | the shortest path, fewest edges, `along` (default `flow, information`); ties by part name | new |
| `around a within n` | the parts at most n **stocks** away from a: a stock-to-flow-to-stock step is one; the flows, auxiliaries and roles of a kept stock come with it | `around`, `depth` |
| `goal g` | the goal's control loop: its stock, sensors, controller, valves, the flows of the stock | `around=loop/NAME` |
| `loop R1` | a feedback loop's parts | new |
| `item $item` | the parts one item passed through, with its numbers on them | `item` |
| `materialization p` | the parts a materialization counts; in the process view, its states and moves | `materialization` |
| `keep ...`, `drop where ...` | keep only the named or matching parts, or remove the matching ones | `internal=hide`, and new |
| `drop edges ...` | remove edges of these kinds | `compact`, in part |
| `fold s, ...` | draw each named system as one box, its edges to the rest kept | `open` (its inverse) |
| `as ...` | the answer's shape (5.7) | `view` |

**Walks, not simple paths.** The parts on some walk from a to b are those reachable from a *and* reaching b: two
breadth-first searches a pair, O(k(V+E) + k²V) over k parts, milliseconds on a model of hundreds of parts. ("On some
simple path" would be NP-hard.) Along `signal` edges every goal's loop is a cycle, so `connecting` two stocks of one
loop along signals returns the whole loop; that is why `connecting` follows `flow` unless told.

**A cut is marked, never silent.** A kept part that lost a neighbour gets a **stub** at the boundary: a short line
in the lighter tone ending in the removed neighbour's name, as `shadows()` marks what a fold hides. A part that lost
an edge to `drop edges` and has no line left gets a stub for each dropped edge ("information from task-arrivals").
So a query never draws as disconnected what the model connects (invariant 8).

**Cut until used** (each comes back with its second use): naming parts to drop, a `system` step, every path between
two parts (`connecting` of two is that), a direction on `around`, `open`.

### 5.5 What `where` can test

| property | on | values |
|---|---|---|
| `kind`, `name` | every part | the node kinds of 5.1; a name, or `name ~ tasks-*` |
| `in` | every part | a system; true when the part is in it or in a system inside it |
| `internal` | every part | in one of ergostat's own subsystems (from its system's chain: fold.py) |
| `rung` | `block` | person, ai, narrow-ai, decision, program, rule |
| `daemon` | `block` | the daemon ergostat runs for it (its `daemon:`, a collector's); none: false |
| `inferred` | `stock`, `flow`, `auxiliary`, `parameter`, `information` edges | invariant 11. Elsewhere not held yet: the query is an error that says so |
| `state` | `goal`, `system` | met, correcting, stuck, unmeasured (NOTES.md, *Goals*); a system's the worst of the goals inside it, at any depth (its own news: never its parent's state) |
| `scope` | every part | a system that contains it (spec/scope.py; through a system with nothing of its own) |

Examples: `drop where internal`, `where kind = block and rung in (ai, narrow-ai)`, `drop where in modelling`.

A `system` part's readings (phase 2): `goals inside` (its goals' state in its own words, quietly: "1 goal stuck inside: x", "3 goals met"), `stuck` (those stuck), `state`, `inside` (what it hides: "inside: 2 stocks, 4 flows, 3 goals, 1 subsystem"), `shows` (its `show:` parts, else what its own goals hold), `needs` (its `needs:`: the goals inside it its own working depends on, `goal.NAME` each), `goals`, `quiet`, `description`. A goal's `from` is the system it is in when the view's start has it from elsewhere (an edge, or the start system's `needs:`), none for its own and from `all`; an `attention` row's `from` the same. A goal in a system's view only by its `needs:` is in the start only while stuck (met goals never percolate); `where scope = S` is the structure and holds for it always.

### 5.6 The readings each part carries

Each part in the answer carries the readings of its kind. The query never names them; they are what the part is.
Each is **compiled** (a PromQL, SQL or event query the model query writes, shown read-only), **literal** (from the
model) or **computed** (ergostat's own number: no query text).

| part | readings | class |
|---|---|---|
| stock | level now; level over the window | computed (the snapshot: the newest of its sensors); compiled PromQL of each sensor's series for the window |
| flow | rate now, per hour; rate over the window | computed (state.py: from its sensor, from valve openings, or declared); compiled PromQL of its sensor's series when it has one, else (round 6) computed as the chart read it (series.rate: its items moving from the item index, its valves' openings in the window, declared, its stock's changes), the series' `how` saying which, its unit the flow's an hour |
| auxiliary, parameter | value | compiled PromQL of its sensor, or literal |
| sensor | latest reading | compiled PromQL |
| valve | position; openings | compiled PromQL `ergostat_valve_position{valve="NAME"}`; compiled events `type == 'valve.opened' and item == 'NAME'` |
| controller | output u, each decision | compiled events (`valve.opened` of its valves), as `/api/loops/NAME` reads it |
| goal | r; yₘ, e; state; where its loop is stuck (the step it stops at) | literal (`hold`); computed (state.py, stuck.py) |
| disturbance (a flow no valve controls) | its rate, or its estimate from the residual | computed (invariant 7) |
| block | runs today, their outcomes; spend today against `ai-daily` | compiled SQL over `ergostat.run` items `where block = :block`; compiled PromQL `ergostat_run_cost_usd{block="NAME"}` |
| materialization | items in each state now, median stays, moves with counts and times, lead times of items | compiled SQL over `item_list`, `item_spans`, `transitions`, `where materialization = :materialization` |

Every compiled SQL binds its words as parameters (Bible 5.2) and reads the stable views by `materialization =
:materialization`; `ergostat.*` materializations have no view of their own. What drawing the sheets asked for and had nowhere
to hang (section 11) hangs on a part: the lead-time ladder on its materialization, the loop's current step on its goal,
spend on its block.

### 5.7 The answer: `as`

| `as` | the answer | components |
|---|---|---|
| `dynamics`, `blocks`, `process` | S6, S7 or S8, with every part's readings | C9, C10, C11 |
| `graph` | S5 nodes and edges, readings as node fields | C6, C16 (its matrix), C1 (its edges) |
| `parts` | S2 table: a row a part, its properties, each reading now a column with its class | C1, C2 |
| `series` | S1: each part's readings over the window that have a series, roles `level` or `rate` | C3 (split by role) |

In `as series` a part whose reading is computed only ("no series") is listed, not dropped. A component draws the
readings it has a use for (a `levels-only` Dynamics draws levels and no rates); the query does not choose them.

### 5.8 The editor

The model query is edited as text, in the query box every source has (components/query/QueryEditor, CodeMirror):

- highlighted: steps, part names by kind, properties, variables;
- completed at the cursor: after `|` the steps; after a part's kind and `.` the model's parts of that kind; after
  `where` the properties, then their values; after a start, the systems; variables the dashboard declares;
- only what is valid there (the owner's 2026-11-30): after `|` and after `as`, the steps and shapes that take the rows
  the text so far gives (GET /api/query/follows: the kind of rows, from the steps alone); `as document` only for one
  row, counted on the model's graph (never a store or the record) or taken from the page's own answer to the same
  text, else offered as the step that narrows them (`where name = … | as document`); the answer's error says the
  same fix;
- checked as typed: an unknown part or step, a property a kind does not hold (`inferred` on a goal), underlined with
  the reason;
- beneath it, as for the others: the answer's shape and size ("dynamics · 6 of 23 parts · 9 readings"), the preview
  drawn, and **Compiled**, folded: each query it wrote, by source, read-only, with "Copy as a custom panel".

No form of boxes and drop-downs: the component's own drawing options stay a form (how it is drawn), the query is
text.

## 6. Uses (the mockups and the current pages)

| use | the model query |
|---|---|
| a system's Overview, compact (today `internal=hide` + `compact`) | `$system \| drop edges information` (ergostat's own left out by the start) |
| v4 Level 1, levels only | the above, with the component's `levels-only` |
| chirp's Diagrams, modelling folded | `all \| fold modelling` |
| v2 one loop; a goal's page | `modelling \| goal events-explained \| as control` |
| v2 three loops (repeat by goal, B9) | `modelling \| goal $row \| as control` |
| v1 the drafter's valve with its neighbours | `modelling \| around flow.changes-made-by-drafter within 1` (stubs for the rest) |
| v1 an unexplained item's share and its path | `modelling \| item $item` |
| v1 the rework loop named | `modelling \| loop R1` |
| v5 Overview, what `ergostat.unexplained` holds | `modelling \| materialization ergostat.unexplained \| as process` |
| v3, v5 `task`'s states | `chirp \| materialization task \| as process` |
| the owner's: these stocks and what connects them | `chirp \| connecting stock.tasks-pending, stock.tasks-running` |
| v1 the chain from arrivals to what modelling writes | `modelling \| connecting stock.unexplained-events, stock.accepted-changes` |
| the owner's: shortest path | `modelling \| path flow.unexplained-arrived to stock.accepted-changes` |
| modelling's goals against their setpoints (a table) | `modelling \| where kind = goal \| as table` |
| a system's AI blocks, their runs and spend today | `$system \| where kind = block and rung = ai \| as table` |
| three flows' rates (a time chart) | `chirp \| keep flow.task-arrivals, flow.task-starts, flow.task-stops \| as series` |
| an AI block's page: its valve, and a click sets `$stock` | `$system \| around $stock within 1` |

Not queries: v4's snake layout, v5's `spark: level`, v1's `pending` frames. They are the component's drawing options.

## 7. What it replaces

- The `diagram` panel's `address` string, and the page's client-side `compact`: a diagram panel holds a model query.
  The address parameters (`system`, `around`, `depth`, `item`, `materialization`, `open`, `internal`) are read as the
  steps they are, so the page's addresses keep working with no shim. `around`'s count changes from 2 × depth
  undirected rounds to stocks away (5.4), said in the commit.
- The Blocks view's ignored `around`: `goal` and the whole-loop rule.
- The hand-written readings in the component sheets (Dynamics' `levels:`, `rates:`; Blocks' r, y, u series).
- The derived words `$system_stocks`, `$system_flows`, `$system_blocks` (Bible 5.2, proposed) for diagram and chart
  uses; they stay for hand-written PromQL.

## 8. Cost

- The model's graph (5.1), built once a model load beside the compiled spec: about 150 lines.
- The parser of 5.3 (a small recursive descent, stdlib only, positions kept for the editor's errors) and the step
  evaluator replacing `graph.select`, with the stubs: about 400 lines, with a test for each step and each error on a
  small model (tests/test_model_query.py), including `connecting`'s cycle case.
- The source in `/api/query`, its answers the existing shapes, through the same cache and budget; the readings of
  5.6, mostly today's code called a part at a time; `compiled:` lists what it asked.
- The editor: the model language in QueryEditor (its highlighting and completion from the model's parts, as SQL's
  completes views and columns), the Compiled fold, "Copy as a custom panel".
- A browser smoke test of a diagram panel per view with a model query.

## 9. Open questions for the owner

1. The grammar (5.3): a pipeline with `|`, words over symbols (`connecting`, `within`, `along`, `where`). Right
   feel, or closer to something you know (Cypher's `MATCH (a)-[*]->(b)`, PRQL, Kusto)?
2. `around a within n` counts stocks away (5.4), so `within 1` is the neighbouring stocks. Right, or count edges?
3. "Copy as a custom panel" (section 2): the way out to hand-written PromQL or SQL from a compiled query. Wanted, or
   should a custom panel always start blank?

## 10. Review

Verdict: approve with changes

Reviewed 2026-11-29 against Bible sections 1, 2, 3 and 5, NOTES.md and the code cited. The need is real and the
answer shapes are the Bible's own (S6, S7, S8 already say "the model is the source": DESIGN-BIBLE.md:217); it is not
an option on C9–C11, since `as: parts` and `as: series` serve C1, C2, C3 and C6. But it is a **generator**, not a
source, and several "today" and "generated as" claims are wrong.

**Findings**

- **The `model` source was removed by the owner** on 2026-11-25 (NOTES.md:152; commit 3ab853cc7 deleted
  datasources/model.py). Section 2, 8.1 and 4.1 never mention this. The owner's own words here ("dynamically generate
  the promql and sql") describe a generator. The precedent already exists: `/api/query` has a `graph` generator
  answering S5 from ergostat's own analysis (query/parse.py:13-14, 299-304; query/graphs.py). But Bible 5.1 says a
  generator "expands to one query of one source" (DESIGN-BIBLE.md:543-548). A model query expands to many queries of
  both sources plus structure, so 5.1 needs an amendment the owner decides.
- **"today" column, wrong rows:**
  - `loop: R1` is listed as `around=loop/NAME`. That address selects a *goal's control loop* (model.loop: stock,
    controller, sensors, valves, every flow of the stock: graph.py:27-33), which is the `goal:` step. Feedback loops
    have no selection today; causal_loops only marks edges (graph.py:216-224).
  - `goal:` is listed as `/api/loop-control`. That endpoint is an analysis (identified process, law, Bode,
    proposals: control_api.py:1-4), not a drawing. The loop's parts are `around=loop/NAME` and
    blockdiagram.loop_parts (blockdiagram.py:1698).
  - `around`/`depth`: the adjacency is undirected, has no driven-by (information) links, and runs 2×depth rounds
    (graph.py:37-56). So `direction: up|down` and a "hop" are new.
  - `system` goes to `select` only without a systems tree. With one it is fold's `focus` (server.py:953-961). It is
    ignored when `around` is set (graph.py:25-27).
  - `open` applies only to the whole-system branch, never with `around` or `item` (server.py:953). `compact` is
    client-side (ui/src/components/diagram/reduce.ts: drops auxiliaries, gap and desired parts, connectors). The
    Blocks view ignores `around` and keeps whole loops only (server.py:937-945, blockdiagram.py:1716-1721).
  - Section 2 says "five fixed selections", but its table has eight rows.
- **Steps are not defined on one graph.** No directed model graph with typed edges exists today. The three views
  draw different node sets: dynamics adds gap, desired, decision, cloud, terminal, shadow and stub
  (dynamics.py:104-115, 461+); blocks builds its own nodes and wires (blockdiagram.py:1714); process nodes are
  materialization states (server.py:588+). The proposal mixes model parts (`stock.x`) with drawn ones (`cloud` in
  `drop: {kind}`, `loop.R1`, `information` edges, process states). Blocks cannot draw part of a loop. Process has no
  `kind.name` parts.
- **Linear time holds only with walk semantics.** reach(a) ∩ coreach(b) gives the parts on some *walk*. With signals
  included, every goal's loop is a cycle (stock → sensor → controller → valve → flow → stock), so `connecting` two
  stocks of one strongly connected component returns all of it. "On some simple path" is NP-hard in a directed graph.
  `connecting` over k parts costs O(k(V+E) + k²V), not O(V+E). `bridge` is a closure through the dropped region:
  O(K(V+E)) time, and up to K² edges out. `path` needs a tie-break to be deterministic.
- **4.4, readings not derivable as written:**
  - A stock or flow has a PromQL name only when it has a sensor (promnames.py:7-9). A stock with several sensors
    takes the newest of them (state.py:76-85), which `last_over_time` of one metric is not.
  - Flows have no `over:` (ir.py:816-837). A flow's reading is a gauge of rate per hour, time-weighted
    (state.py:196, 109-113), so `rate(...) * 60` is wrong twice. Without a sensor the rate is declared (state.py:200)
    or comes from valve openings in the index's `ticks` (state.py:211-213, spec/materializations.py:443), which is neither
    PromQL nor an item view.
  - An unmeasured disturbance is estimated from the residual (state.py:224+, invariant 7), not "PromQL as a flow".
  - Controller u is read from the event log (server.py:993-995): the record (D3), not SQL or PromQL.
  - Goal state, e and the identified process are computed in Python (state.py snapshot, control/loop.py). There is
    no text to show in `compiled:` or to edit.
  - Derivable as stated: valve position (`ergostat_valve_position{valve}`, promnames.py:33), a sensor's reading,
    r from `hold`, and process counts and stays (item_list, item_spans, transitions: datasources/_itemviews.py:71-73).
- **4.3, properties not held:**
  - `inferred` exists only on stocks, flows, auxiliaries, parameters and driven-by links (ir.py:775, 808, 831-832,
    856-857). It does not exist on goals, sensors, blocks, or flow and signal edges, so invariant 11's `where` cannot
    be answered for them yet.
  - `retired`: a retired agent has left the model (spec/modelitems.py:12), so against "the model as it is now"
    (4.6) it selects nothing.
  - `internal` belongs to a system (fold.py:32-35). A part's value would come from its chain: derivable.
  - Goal states are written as "holding, … not measurable yet". NOTES.md:79-85 says **met, correcting, stuck,
    unmeasured**, and "never holding".
- **Bound parameters (5.2):** the proposal does not say how `$item` and `$goal` reach the generated SQL. They must
  be bound (`:item`), and generated SQL must read the stable views by `materialization = :materialization`: `ergostat.*`
  materializations (v5's `ergostat.unexplained`) have no view of their own.
- **Invariant 8:** with `bridge: false`, a part whose neighbour is dropped reads as disconnected. The neighbour must
  be marked at the boundary, as `shadows()` does for folds (dynamics.py:461-475).
- **Inconsistencies and unused parts:**
  - 4.5's example uses `keep: [a, b, c]`, which is not in 4.2.
  - v1's "neighbours as shadows" is boundary marking, not `bridge`.
  - No use in section 5 needs `drop: {kind}`, `drop: [a, b]`, `fold`/`open`, `system:` as a step, `path: {all}`
    (the same as `connecting` of two parts), `direction`, or most `where` properties.
  - `as: parts` puts PromQL and SQL readings in one row, across both stores.

**Changes required**

1. Call it a generator (`{model: …, steps: …}` in `/api/query`, next to `graph`). Put the 5.1 amendment (many
   compiled queries of both sources, plus structure) to the owner explicitly, naming the removed `model` source.
2. Define one directed model graph: its node kinds (model parts only), its edge kinds and directions, and the
   view-specific nodes that are derived after selection, not selectable. Say what Blocks does with a partial loop
   and what Process takes as parts.
3. Specify `connecting`/`path` as walk semantics, with the cycle consequence, the real cost, and a tie-break.
   Settle open question 2 with that in view.
4. Rewrite 4.4 in three classes: compiled to PromQL or SQL (editable); literal from the model; computed by ergostat
   (snapshot rates, valve openings, estimated disturbances, u, goal state, identified process), marked as having no
   text. Fix the flow expression (per hour, gauge, no `over:`), the several-sensors stock, and sensorless flows.
5. Fix 4.3: the goal words; drop `retired` or source it from the record; say which parts `defined`/`inferred`
   applies to until goals, sensors, blocks and edges carry it.
6. Correct the "today" column (`loop` and `goal`, `around` and depth, `system`, `open`, `compact`, Blocks).
7. Bind generated SQL parameters; add a boundary mark in place of a silent cut; add `keep: [..]` or fix 4.5.
8. Cut the steps no use needs, until one does (Bible 4.4: two uses each).

**Answered in revision 2** (2026-11-29, by the author):

1. A generator, in `/api/query` beside `graph`; the 5.1 amendment put to the owner, naming the removed source:
   sections 2 and 9.1.
2. One directed graph of model parts, its node and edge kinds; the view-drawn parts derived after selection; Blocks
   draws cut loops whole and says so; Process takes materializations: 5.1.
3. Walk semantics, the signal-cycle consequence (and so `connecting` along flows by default), the real cost, the
   tie-break: 5.3.
4. 4.4 rewritten as 5.5, three classes: compiled, literal, computed. The flow reading is the snapshot's per-hour,
   time-weighted rate (computed), a part's PromQL name only through its sensor, several sensors handled as state.py
   does, sensorless flows from valve openings or declared.
5. The goal words met, correcting, stuck, unmeasured; `retired` cut; `inferred` only where the model holds it, an
   error elsewhere: 5.4.
6. The "today" column corrected (`loop=` is a goal's loop; `/api/loop-control` an analysis; `around`, `system`,
   `open`, `compact`, Blocks): section 3 and 5.3.
7. Generated SQL binds `:materialization`, `:block`; stubs mark a cut; `keep: [..]` added: 5.3, 5.5.
8. Cut until used: `drop: [names]`, `system:`, `path: {all}`, `direction`, `open:` (5.3); the steps kept have two
   uses in section 6 or were named by the owner (`connecting`, `path`).

## 11. Revision 3 (2026-11-29)

- **A source**, by the owner's decision D7, against the review's change 1 (a generator). The reason the review gave,
  the 2026-11-25 rule, is the rule the owner amended: section 2, NOTES.md *Four sources*, Bible 5.1 and D7.
- **A text grammar** (5.2, 5.3) in place of the YAML step list; the editor is the query box (5.8).
- **Compiled queries are read-only**; revision 2's `readings:` overrides are removed. A different number is a custom
  panel (section 2). The compiled queries include the events language (valve openings, controller output).
- What drawing the component sheets turned up:
  - `around` counted flows as parts, so the next stock was two hops away: `within n` now counts stocks (5.4).
  - Readings with no part to hang on (the lead-time ladder, a loop's current step, a session's spend): each hangs on
    a part, its materialization, its goal or its block (5.6).
  - Variables inside part names (`stock.$stock`) and repeat-by's `$row`: a variable holds a whole part or name,
    parsed as a token (5.3).
  - `drop edges` could leave a part with no line and no stub: it gets a stub per dropped edge (5.4).
  - Levels without rates: the component draws the readings it uses; the query does not choose them (5.7).
  - The owner's example named `stock.tasks-stopped`, a flow in the sheets' chirp model; the examples use two
    stocks, `stock.tasks-pending` and `stock.tasks-running`.

## 12. Revision 4 (2026-11-29): expanding to rows, shaping, `as` a data shape

From the owner's review of revision 3: *"I like the idea of 'show' and 'sort' and 'as'."* *"The 'as bars' thing is
really just saying the data shape, right?"* and *"We just have our model query source support 'as <data shape>' and
we write handlers for each data shape."* This revision extends 5.3 and replaces 5.7; where it differs from sections
5.2 to 5.7, it wins.

**A query reads: select parts → expand to rows → shape → `as` a shape.**

```
query      = start { "|" step } ;
step       = select | expand | shape | as ;
select     = connecting | path | around | goal | loop | materialization | budget | keep | drop | fold ;
keep       = "keep" part { "," part } ;                   (* the named parts only *)
budget     = "budget" name ;                              (* a budget part: ai-daily, draft-budget *)
expand     = "states" | "stays" | "fields" | "items" | "moves" | "kinds" | "runs" | "sessions" | "events"
           | "definition" | "inbox" ;
shape      = where | show | sort | first ;
where      = "where" cond ;                               (* filters the current rows: parts, or expanded rows *)
show       = "show" column { "," column } ;               (* readings of parts, or columns of expanded rows *)
sort       = "sort" [ "-" ] column { "," [ "-" ] column } ;
first      = "first" int ;
as         = "as" shape-name [ "of" ( "fields" | "readings" ) ] [ "per" "item" ] [ "(" option { "," option } ")" ] ;
                                                          (* 2026-12-16: of and per after datasheet alone; the bracket
                                                             after a shape with declared options: graph, datasheet *)
shape-name = "series" | "table" | "pivot" | "distribution" | "graph" | "dynamics" | "control" | "process"
           | "schema" | "log" | "document" | "points" | "response" | "datasheet" ;
option     = "nodes" "as" ( "schema" | "datasheet" ) | "first" int | "fields" int ;
column     = word { word } ;                              (* "spend today", "median stay" *)
```

- **`where` is the one filter.** Before an expand the rows are parts (revision 3's `keep where` is `where`); after
  one, the expanded rows. `drop where` stays for removing parts with their stubs.
- **`budget` is a part kind** (5.1 gains it): a budget the model declares (`ai-daily`, `draft-budget`), its cap, and
  the blocks it covers; its readings are `spent` (compiled PromQL over the covered blocks' `ergostat_run_cost_usd`)
  and `cap` (literal).
- **The expand steps** follow a link the model holds, never a general join, and each writes its own query:

| step | from | to rows of | columns, with their roles | compiled as |
|---|---|---|---|---|
| `states` | a materialization | its states | state (category), stage (waiting, working, stopped, done), items now, median stay, p90 stay (lo, hi), arrivals (an hour), wip (L), stay (W = L ÷ λ), finished; `show items \| as series`: a level a state over the window (`show stage, items`: a level a stage) | SQL `item_list`, `item_spans` |
| `stays` | items | each item's time in each state | state (lane), entered (start), left (end) | SQL `item_spans` |
| `fields` | a materialization | its fields | field, type, key, distinct, empty, spread (a distribution cell) | model fields + SQL `item_fields` |
| `items` | a materialization | its objects | id (link), state, first, last, and any field it declares (or, declaring none, any it holds) a `show`, `sort` or `where` names, typed as declared | SQL `item_list`, `item_fields` |
| `moves` | a materialization | its moves | from, to, count, median time | SQL `transitions` |
| `kinds` (added 2026-11-29, the owner's request) | a materialization | its kinds of event, in the order they are tried | kind (dim), when (its match expression as written), moves to (the state it sets; none: nothing), writes (a list: each field it writes with how, `priority ← data.priority`, `restarts ← add(1)`, `each field of data`), events (taken in the window); then `(the remainder)`: the events its query matches that no kind takes | literal from the model + SQL `materialization_events` (the index's per-kind counts) |
| `runs` | blocks | their runs | id, block (lane), started (start), ended (end), outcome, cost, session | SQL over `ergostat.run` items |
| `sessions` | blocks | their AI sessions | id (link), started, took, turns, tokens, cost | SQL over `session` items |
| `compared` (added 2026-12-01, the owner: the operator reviews shadow runs) | blocks | a role's comparisons on its move down the ladder (a candidate's: the role it shadows), newest first | time, item (link: what it was about), incumbent and candidate (what each did, in words), agreed (`agreed` or `disagreed`: `where agreed = $compared`), differed (the decision and each item's field that differed, `queue billing → support`), incumbent run and candidate run (links), role, by (the candidate), phase; computed | the role's newest 200 `ladder.compared` and 400 `ladder.decided` by its item (`ergostat.ladder/ROLE`), paired by what they were about: never a scan |
| `made` (added 2026-12-01, the owner's request: "what I actually want to see is the artifacts that it's produced") | blocks | the items their runs made: each an event of their runs landed on, newest first | materialization (dim), item (link), name (its materialization's `name:`, else its `name` field), title (its `title`, else `name`, `question`, `summary`), about (its other words: its title when it has a name, else its `question`, `summary` or `description` when not its title), state, events (its runs' events on it), first (start), last (end), run (the latest run that made it, link), block (lane), n (1: `show materialization, n \| as pivot` counts by materialization), computed | each block's newest 200 runs from SQL over `ergostat.run` items; each run's caused events by the record's `causedby` index, followed through events about no item up to four steps as the Process map's caused edges are (a run's start and end never followed), 2,000 lookups at most; SQL `item_list`, `item_fields` for the items |
| `next` (added 2026-12-01, story 7: "where it is going") | one item | the states its items are known to move to from the state it is in, the most first; none once it is finished; while the record has no move from its state, the states the model says it moves on to (`moves-from:`, a flow's `from:`, a drained stock's outflow), share empty and moves 0 | state (dim), share (0 to 1, measure), moves (measure), finished (bool), from (dim), computed | SQL `materialization_steps` (the item index's count of each move, all time) and `item_list` for its state |
| `lineage` (added 2026-12-01, story 7: "what fields are created or modified by which blocks") | one item; several items, or kinds of thing (`materializations`, `$system`, `all`): summed (2026-12-16) | one item's: a row per field (its state first, then each it holds, then each its materialization declares and it does not hold); summed: a row per kind of thing, field and writer that set it, then each field declared and set by none; `as graph` (kind `model`): one item's fields (a node per field, or past 40 nodes a node of the fields each run set) ← the run or event that last set each ← what that run took and what started it (the item index's link from a run to its item; its `cause`, looked up by id); summed: writer → field → kind (past 40 nodes, of one kind a node of the fields each writer set, of several kinds writer → kind) | field (dim), value, set by (the event's source: block, collector or person), kind (collector, block, ergostat, person, outside), rung, event (its type), as (its materialization's kind of event), run (link: the event's `causedby` when a run's start), when, changes, why (the writer's description and goal), declared (the kinds of event that write it, as written), seen (observed or declared), computed | the item's fold with its history (its events by its key, kept until something new of it is recorded), its run by the record's id index (300 lookups at most); summed: field (dim), materialization, set by, kind, rung, event (its most frequent type), as, items (how many of the items read it set it on), of (how many were read), changes, runs, when (the newest), why, declared, declared by, seen, link; each kind's newest items (20 for one kind, 60 shared among several, at least 5 a kind, while they hold at most 20,000 events), or the items given (50 at most, holding at most 60,000 events), said in the notes |
| `writers` (added 2026-12-01, story 7: "if other agents or blocks emit events for this item, which are they?") | one item, or a materialization; several items, or kinds of thing (`materializations`, `$system`, `all`): the production chain (2026-12-16) | a row per writer: block, collector or person whose events fold into it, the most first | writer (dim), kind, rung, types (list), events, moves, fields (list), runs, first (start), last (end), why, goal, declared (the model's: takes its items, emits a type its kinds name), link, computed | an item's: its fold; a materialization's: the item index's moves in the window by source (one indexed count per state, `moved_by_source`) and the folds of its newest 20 items; the production chain: a row per writer, way (`writes`, or `reads`: a block that takes its items, `takes:`, or is started by a type its kinds of event name, `on:`, beside the runs that took one of its items, the item index's links from a run to its item, one grouped query) and materialization, the columns otherwise as one's; each kind's newest items as `lineage` reads them; `as graph` (kind `model`, one materialization's or one item's too): program → kind (writes) → program (reads) |
| `readers` (added 2026-12-01, story 7: "if it's read by any other agents or blocks, that's a good sign they care about it") | one item, or a materialization | a materialization's: `counted`'s rows and the owner's dashboards whose queries name it; an item's: those narrowed to what reads it now | `counted`'s columns, with now (bool) and when (a flow's move, time) | the model (spec/footprint.py), the item's row and fields in `item_list` / `item_fields`, its spans in `item_spans`, its runs by the inverse `runs` (`run_links`) |
| `causes`, `caused` (added 2026-12-01, story 7: "what things affected it", "if it had an impact on other projections") | one item | upstream: the items (a run is one) and the events about no item that caused its events; downstream: the items its events caused | item (link), materialization, name, state, what (in words), source, type, caused (its events' types involved), events, hops, first, last, way, computed | its newest 200 events, each followed by the record's id index (`causes`, 300 lookups) or causedby index (`caused`, 2,000 lookups), through a run's start and events about no item, four steps, as `made` |
| `neighbours` (added 2026-12-01, story 7) | one item | its relations both ways, and `causes` and `caused`, as one table (50 rows at most); `as graph`: the item in the middle (S5, kind `lineage`) | item (link), materialization, name, state, way (related, upstream, downstream, both), how, events, last | as `relations`, `causes`, `caused` |
| `events` | blocks (as sources), items, sessions, made | their events | the log shape (S10); a session's with the *transcript* profile | the events language |
| `definition` | a materialization, block or goal | its text as written | the document shape (S11), `yaml` | literal from the model |
| `inbox` | parts | the Inbox entries about them | type, subject, verb, change, evidence, from, age, verbs (actions) | SQL over `ergostat.inbox` items |

- **`as` names a data shape (Bible section 2), never a component.** A component takes the shapes it can draw
  (2.15); the editor offers them. `as` is optional where only one shape fits. Revision 3's `as blocks` is
  `as control` (S7), its `as parts` is `as table` (S2). A handler per shape turns the current rows into that
  shape's answer; a shape the rows cannot make is an error that says why (`as series` of parts with no series;
  `as log` before `events`).

Examples, one per component (the owner's list):

| component | the query |
|---|---|
| Table | `$system \| where kind = goal \| show state, keeps, value, acting \| sort state \| as table` |
| Stat tiles | `modelling \| budget ai-daily \| show spent, cap \| as table` |
| Bars | `chirp \| materialization task \| states \| show items now, median stay, p90 stay \| as table` |
| Bars (histogram) | `modelling \| keep block.drafter \| runs \| show cost \| as distribution` |
| Time chart | `chirp \| materialization task \| states \| show items \| as series` |
| Time chart (response) | `modelling \| goal events-explained \| show r, y, u \| as series` |
| Spans | `chirp \| materialization task \| items \| where id = $item \| stays \| as table` |
| Log | `chirp \| keep block.ec2-feed \| events \| where unexplained \| sort -time \| first 50 \| as log` |
| Document | `chirp \| materialization task \| definition \| as document` |
| Transcript | `modelling \| keep block.drafter \| sessions \| where id = $session \| events \| as log` |
| Decisions | `$system \| inbox \| where state = waiting \| sort -age \| as table` |
| Page head | `$system \| keep $agent \| show rung, model, spend today \| as document` (drawn by C19, the Datasheet, since 2026-12-16) |
| Datasheet (C19, 2026-12-16) | `all \| item $item \| as datasheet`; `chirp \| materialization task \| as schema` |

**As built (2026-11-29):**

- `items` reads the fields its `show`, `sort` and `where` name, each a subquery of `item_fields` with the field's
  name bound, typed by its declared type (an undeclared one by its values). A materialization that declares its fields
  (`fields:`) may be asked those, its `show:` and its key; one that declares none (ergostat's own: `ergostat.unexplained`'s
  source, type, count, round, change ...) any. The `where` steps right after `items` and its first `sort` are
  compiled into its SQL, their values bound, so a filter or an order is never cut short by the rows' limit; a bare
  test (`where held`) is held against the rows read.
- `states` carries Little's law over the window, the process engineer's three readings: `arrivals` (entries an hour),
  `wip` (L, the time-weighted mean number in it) and `stay` (W = L ÷ λ), beside the median and p90 of the stays
  themselves. `states | where not finished | show items | as series` is a level a state over the window (role
  `level`; the Time chart stacks them with `style: stacked`), from the spans: the level at the window's start
  counted in SQL, and each entry and exit in the window swept, never every item read.
- An expand step over materializations with no part selected (`all | where kind = materialization and name =
  ergostat.unexplained`, in a model that has not it) answers no rows, so the panel says its empty words.
- `repeat: {by: QUERY}`: the repeat's query has the page's words filled as the panel's own query does, and a model
  query's words its text names (`$system`, `$materialization`) are sent beside it; a copy of a model query's parts is
  titled by the part's name (`ec2-feed`), its `$row` still the part's id (`block.ec2-feed`, which `keep $row` and
  `goal $row` take).

- `kinds` (2026-11-29, the owner on a materialization's page: *"Its fold rules ... this is just the yaml. This should be
  something better than just showing the yaml."*): a row a kind of event as the model defines it, `when` as written
  (never a repr), `moves to` none when it sets no state, `writes` each field with its value as written (a declared
  fold shows as the call it is, `restarts ← add(1)`). `events` is the window's count from the index's `kind_events`
  (per materialization, kind and minute, kept as it folds), never a scan of the record; the index counts a materialization's
  remainder too (ev 0, `kind` null in `materialization_events`: index layout 15). A built-in materialization (no `events:`) has
  a row a type it moves on (`when` `type == '...'`, its data spread in), and a row a type its objects folded that no
  kind names. A materialization's parts also read `query`, `key` and `id pattern` (literal): its page's head line,
  `materialization $materialization | where kind = materialization | show query, key, id pattern | as document`.

**Each shape's handler (an addition, 2026-11-29).** Every shape of the Bible's section 2 is now answered; the four
that answered "not answered yet" have their handlers (modelquery/answer.py), each from what the model gives meaning to:

| `as` | the answer | from | example |
|---|---|---|---|
| `pivot` (S3) | `dims` (outermost first), `measures` (each its `agg`), the leaf `rows`, `totals`; `columns` as a table's | the rows the query already has (parts, or expanded rows) | `$system \| where kind = block \| show rung, name, runs today \| as pivot` |
| `schema` (S9) | the materialization's `id`, `key`, `system`, `states` (in order, `finished`), `fields` (type, values, fold, unit, description, `key`, `computed`, `from`, `declared`) with what the objects hold (`distinct`, `empty`, `spread`: a distribution cell), `items`; the fields as a table's `rows` too | literal: the model (the `model_*` views' rows); compiled SQL over `item_fields` and `item_list`, `:materialization` bound. Since 2026-12-16 its rows also carry `type word`, `held`, `fill`, `inferred`, and it is drawn by C19 as a datasheet of the fields (C1 when the panel names `kind: table`) | `chirp \| materialization task \| as schema` |
| `points` (S12) | `x` and one series of `xs`, `values` (and `times`, `ids`) | of parts: two readings over the window, paired in time, `order: time`; of rows: two numbers of each row, a dot a row | `chirp \| keep stock.tasks-running, stock.tasks-pending \| as points`; `materialization task \| items \| show cost, events \| as points` |
| `response` (S13) | `frequency` (hz, magnitude, phase, re, im, coherence) and, from a model, `system` with its `poles` and `zeros` | the goal's declared `process:`, else the process control/loop.py identified (the goal page's analysis, as `/api/loop-control` keeps it) when told apart: worked out exactly (query/shaped.py `process_response`, lti.py); else estimated from the loop's u and y over the window (query/frequency.py); a record that cannot support one is `supported: false` with why | `chirp \| goal pending-short \| as response` |

- **A pivot's hierarchy is said by `show`, never by `by`.** The columns `show` names before its first measure (a
  number or a duration) are the dimensions, outermost first; the rest are the measures, and a text after a measure is
  an error that says to show the dimensions first. The leaves are grouped in the order the rows first hold each group,
  so a `sort` before `as pivot` orders the groups. A count (`number`) is summed at each level (`agg: sum`); a duration
  (a median stay) is not (`agg: none`), since its sum means nothing. Nothing is added up by the query: the component
  adds each level's subtotal (Bible S3).
- **Points pair two readings; X is the first named.** Of parts: X is the first part a `keep` (or `connecting`, `path`,
  `around`) named, else the first by id, or the first of two readings `show` names of one part (`goal g | show y, u |
  as points`); a moment where either has no value is left out. Exactly two are needed, and any other number is an error
  that says so. Of expanded rows: the two numbers `show` names (or the rows' only two), each row's `id` its link.
- **A distribution now carries its values too** (`form: samples`: the series of its values with their box, as
  query/shaped.py's category spread answers it), beside its buckets (`kind: buckets`, `rows`), so the Distribution's
  histogram and box plot draw it as the Bars and a table's cell do.
- **Candles are a series asked as candles, not a shape.** The candlestick (C17) asks a model query's series with
  `agg: ohlc` beside its text (the request's, as it asks a series generator: lib/forms.ts `ask`), never in the text:
  each series a compiled PromQL one reads is then read a bucket at a time by VictoriaMetrics (`first_over_time`,
  `max_over_time`, `min_over_time`, `last_over_time`, `count_over_time` over the step, each in `compiled`), its roles
  open, high, low and close. A goal's r, e and u (literal, or from the record) have none.
- **The chart families take them:** C13 XY (scatter, phase portrait) and C16 Heatmap draw `as points`; C14 Frequency
  (Bode, Nyquist, pole-zero) `as response`; C15 Distribution (histogram, box) `as distribution`; C17 Candlestick
  `as series` asked as candles (tests/test_react_model_forms.py, each drawn from a model query on a served model).

**The snapshot's values as readings (an addition, 2026-11-29, round 3 of the panels' consolidation).** What only the
engine's snapshot or status holds is read as readings of the part it belongs to, class **computed** (state.py,
stuck.py, faults.py, daemons/supervise.py: no query text; listed in `computed`), never as a view of its own (the Bible's
appendix B *Snap* views were not made):

| part | readings added | from |
|---|---|---|
| goal | `why`, `how far` (its off-by words), `time off` (the window's share), `off since`, `back in` (the median time back), `slowest back`, `times off`, `answers in` (off to its valve's first opening), `acted` (its sensor read and its controller or valve acted in the window); literal `control loop` (a link pair to it drawn alone on Blocks, on its system's Diagrams: graph.goal_loops) | the snapshot's loop |
| sensor | `health` (reads, never read, failing, unmeasurable), `failing` (why), `failed in a row`, `last read` | `sensors_failing`, `sensors_unmeasurable`, its newest reading |
| block | `failing` (why its last run failed), `fault` (the engine's faults open on its steps: its costs, claims, workspace), `alarm` (an alarm block raised: since when, what it watches, its bound), `running since` | the snapshot's agents, `faults.json`, `alarms` |
| daemon (a part kind: each `daemons:` entry, in the system of the first block it serves) | `state`, `why`, `serves`, `restarts`, `restarts in all`, `last line`, `in flight`, `concurrency`, `cpu`, `memory` (MB), `alarm` (within the hour); literal `object` (`ergostat.daemon/NAME`), `run` | `daemons.json` as the engine last wrote it, a warm one's processes together (`of_daemon`) |
| system (a part kind: each system, in itself and the systems it is within) | `quiet` (its sentence while every goal in it and within it is met, `state.quiet`; none else), `goals`; literal `description` | the snapshot's loops |

- **Daemons and systems are parts for their readings only**: no edges, never drawn (a drawing takes its own kinds of
  part), so `$system | as dynamics` draws what it drew; `fold` and `in` still speak of systems (5.1).
- **Two expand steps follow a goal**, each to rows while it misses (stuck or correcting; met or unmeasured: none, so
  a `quiet` panel is not drawn): `steps`, its loop step by step (step, says, stuck, first, stops, link: stuck.py's, kept
  with its loop), and `funnel`, its maker of changes' steps (step, says, changes, stopped by, link: correction.funnel).
- **An item's why and estimate are columns of `items`**, computed when a `show`, `sort` or `where` names them:
  `waiting`, `next`, `why`, `evidence` (`ergostat why`'s answer, of the record as it is now; none at a past moment,
  for ergostat's own bookkeeping, or for an item done or held by nothing known; the first 20 rows), and `expected
  done`, `expected by`, `expected why` (the forecast's p50, p90 and why, of now only). `item $item | items` is the one
  item's row in its materialization (round 6: an item no materialization reads has its row all the same, its id and the readings
  said beside it; the steps that fold it in a materialization, `spans`, `relations`, `compare`, `numbers`..., none).
  Round 6: `evidence` is a list of link pairs (`{text, to}`: each piece linked to what it is about, never the item's
  own page), and `why`, when nothing holds it, says why (it is done, it lives on, ergostat's own, a past moment).
- **What is said beside an item** (round 6, the item-summary kind it replaced): `materialization`, `notes` (a list of
  notes, each a line of link pairs: not in the model, seen by several materializations, a model change's drafts, a group of
  unexplained events, a finding), `belongs to` (a built-in's owner-facing object), `on the diagrams` (its path in
  System dynamics and Blocks, when anything in the model counts its materialization) and `examples` (a group of unexplained
  events' newest, whole, each read by its id), each from its row, its fields (`item_fields`) and the model, never the
  record. `item I | items | fields`: its own fields as one row (its materialization's shown first, a lease never), each
  column's `note` how it folds and `apart` a built-in's bookkeeping, an id of another item a link pair to it.

What is still not read (the kinds it keeps, docs/roadmap/panels-consolidation.md): a goal's performance (the
background's loop analysis), the loop analysis's proposals to accept or dismiss, and the status's housekeeping that is
about no part (messages, leases, workspaces, reports, relation cycles, remotes).

**Three extensions (approved 2026-11-29, built).** The owner: *"if you want me to approve model query extensions, then
yes."* Each says what the model gives meaning to, so the designs' SQL that said it by hand is gone (v3.json's
`why_sql` entries for them removed):

- **`follow FIELD`** (an expand step after `items`): from each row to the item its field names, allowed only where the
  materialization declares the field a relation (`relations:`; a link the item index keeps both ways), compiled through
  `item_links` with the relation, the materialization and the rows' ids bound, into the target materialization's `items` (so a
  `where`, `show` and `sort` after it read its fields as `items` does). `ergostat.unexplained` declares `change` a
  relation to `ergostat.model-change`. `items | where id = $item | follow change | show title, state | as document`.
  A field no relation is declared on is an error naming the relations it has. Since Story 4 (2026-11-30,
  docs/stories/04-item-work-log.md, gap 1): a relation is also followed from its other side, by its inverse's name
  (a task's `sessions`, Session's `task` from the task: one indexed `item_links` lookup by the id it names), and one
  naming several materializations or any (`ergostat.run`'s `item`, inverse `runs`: read from `run_links`, kept past the cap
  on a block's runs) is followed when what it reaches is of one materialization; else the error says to use `with`.
  Neither way: an error naming its relations both ways.
- **`with REL, ...`** (Story 4, gap 2; after `items`): the rows kept (`via` itself) and the items each relation names
  from each row, either way, one hop a relation (`with runs, sessions`: the item's runs, then the sessions of it and of
  those runs), each id once, at most 200 in all (past that cut and said); each added row its `materialization`, `via` (the
  relation it came by), `from` and its state and times. A row whose materialization has no such relation is left as it is.
  `events` after rows of several items (or after `with`) is each one's history merged by time (gap 4): its own events
  with their moves and changes, a session folded into one row (`row: session`: turns, tokens, cost, how long) and a run
  one row (`row: run`: block, rung, outcome, took, cost, its last line), newest first, a page at a time, `via` on each;
  a `where via = X` right after it is asked before anything is read. Its log is the profile `work`.
- **`field PATH`** (after `items`, or `follow`): a list or map field as rows, `PATH` the field and its part
  (`review.findings`, `edit`, `review.findings[0]`): a row an element of a list (a map's keys its columns, anything
  else `value`), one row of a map, none for an item that holds none (and a `show` after it names its columns, so the
  panel says its empty words). Compiled SQL over `item_fields` (`json_extract` at the bound path); `item` is the item
  each row came from, when they are of more than one. A field the materialization declares as other than a list or map is
  an error.
- **Step names in the model.** A materialization may say which of its states make up each step of its work and who fills
  it, and a `processes:` entry says it for one the model does not define (ergostat's own):

  ```yaml
  processes:
    unexplained-stream:                 # the modelling template's
      materialization: ergostat.unexplained
      steps:
        Draft: {queue: [unexplained], states: [sent-back], by: drafter}
        Judge: {states: [judging], by: judge}
        Review: {states: [reviewing], by: model-reviewer}
        you: {states: [waiting], by: owner}
        Write: {states: [explained], by: judge}
  ```

  Checked (spec/steps.py): each state one of the materialization's and in one step only, `by` a block or `owner`, a
  materialization given steps once. `states` and `items` then carry a `step` column (a step's states its name, its queue's
  `before NAME`, a state in none null: `where step` keeps the stepped), its words bound in SQL; the process answer
  carries `steps`, which C11's value stream draws when its `draw` gives none (the `by: owner` step as the owner's).
  A goal's loop answers `states` and `items` of the materialization its stock counts (the `counts` edge, which a stock's
  `items:` now makes too), and none when nothing counts it: `goal $goal | states | where step`.
- **A materialization's readings:** `objects` (compiled SQL), `open` (not finished), `events taken` (in the window, from
  the index's per-kind counts), `kinds of event` and `fields` (literal: as the model defines them), `arrivals` (its
  objects' first moves an hour over the window); `show arrivals | as series` is a count a bucket, grouped in SQL.
- **Round 4 of phase 6 (2026-11-30), built to retire old panel kinds:** the expand step `loops` (the feedback loops
  through the parts selected, a row each: `loop` its R1/B1 tag, `name`, `polarity`, `closes`, `drawn` named or minor,
  `parts`, `goals`, `systems`; computed once per model, never from the record) and `attention` (the status's attention
  list as rows: `group`, `heading`, `word`, `what`, `link`, `says`, `stops at` and its link, `acting`, `diagnosis in`;
  a whole system's what it contains (`scope`), never what stays inside a subsystem, the top level's goals too; `all` every entry; what is about no part at the top level only; a row's `system` where its part is defined); the `where` property `scope`
  (`where scope = $system`: the parts the system contains, its ancillary ones too, and those of the one child a system that defines nothing of its own is seen through to, at any depth); a goal's readings `behaviour`
  (the background's loop analysis, held a while before a new word shows; "being worked out" until ready), `open loop`,
  `urgency` (stuck first), `allowed lo` and `allowed hi`, `law`, `settling`, `saturation`; a materialization's `by state`
  (its objects in each state now, in its states' order) and `arrived` (arrived in the window, a count); one item's
  `events` its history (the events its materialization folds into it, each with its move, changes and refusal), and
  `items` paged, sorted and searched by the source when it is the last step before `as` (`:n`, `:offset`, `:sort`,
  `:q`, `:finished`; the answer's `total` and `hidden`).
- **Round 5 of phase 6 (2026-11-30, the owner's approval of model query extensions, 2026-11-29):** the expand step
  `refused` after one item's row (`item $item | items | refused`): its refused changes, newest first (`time`, `type`,
  `form`, `why`, `event`, and `link` the Query page's events at it), read from the item's fold as its history keeps it
  (spec/items.refused: one item's events, folded once and kept while nothing new of it is recorded; never the record's;
  its compiled query `key == 'ITEM'`); after more than one item an error. A block's readings `prompt` (its prompt or
  program as written: its prompt file's text, the prompt or ask written in its block, its program's first file, or
  the command it runs; class literal) and `log` (its log's last 40 lines; computed), each read as its agent page reads
  them (web/agent_spec: a file only from inside the project, never under the state directory, under the size limit;
  every text with the absolute paths taken out); a rule has no `prompt` (its law is its `definition`). A goal's
  `keeps` and `r` say its setpoint in its unit's words (a goal kept in hours: `oldest-running ≤ 21m`, never `≤ 0.35`),
  and its reading `unit` (its stock's; `h` for a setpoint written as a time) lets a table's number and indicator cells
  say each goal's value, setpoint range and ends in its own unit (`unit: "{unit}"`).
- **Round 6 of phase 6 (2026-11-30, the same approval):** two expand steps after a goal. `parts` (`goal G | parts`):
  its loop part by part, in its order (its sensors, its controller, its valves), a row each with `n`, `kind`, `name`,
  a valve's `mode` (and its most a run), the `agent` filling it and that agent's `rung`, `filled` (`unfilled`: no agent
  and it has not acted), its `last` reading's time and `reading` what it was (read 41, decided ..., opened 3 in 2
  openings); computed, read as /api/loops/G reads them (a sensor's latest from the metrics store, a controller's last
  decision from the snapshot, a valve's last opening by its key in the record's index). `decisions` (`goal G |
  decisions`): its controller's decisions in the window, alike when only their numbers differ (each number `N`), with
  `count` and `link` the Query page's events at them (state.decisions: the record's index by key and type). A goal's readings
  `trend` (computed: whether its distance outside the allowed region is closing, widening or not moving, a
  least-squares line over the window's last quarter of its stock's series, in words: `widening by 3 an hour over its
  last 13m`; none with fewer than four readings), `stock`, `sensors`, `measured from` (in words) and `measured by` (its
  SQL, PromQL or command, the absolute paths taken out), literal; `last read`, `remedy` (the ladder's hints about its
  loop), computed; `description`, literal. `runs` carries each run's `rung` (its start's, else its agent's in the
  model), `took` (seconds), `produced` (what it moved, in words), `error` and `tokens`, from the run's own fields in the
  item index. A block's readings, as the Agents list says them: `rung n` (0 a person to 5 a rule, 6 retired) and
  `rung hint` (literal); `roles` (a list), `hints`, `exception` and `exception why` (its daemon stopped, its last run
  failed, it never ran, or `behind: N of ~M` over the window's record), `not run` and `not run why`, `last run` and
  `runs when` (words), `runs in window` (the snapshot's), and `cost in window`, `cost known`, `tokens in window`, `cpu
  in window` and `peak memory` (costs.per_block over the window, once a query for every block), computed.
  Later in round 6: a block's `machine`, `serves`, `engaged`, `mode`, `defined at`, `definition` (its block as
  written), `about`, `commanded by`, `commands`, `working now`, `rung over versions`, `on blocks` (its Blocks
  address), `what` (what it is by its rung, Markdown) and `what heading`, read as its agent page read them
  (web/agent_spec.spec and the place, once a query a block); `ran`, `failed in window`, `durations` (S4's buckets),
  `took p50` and `took p90` (its runs' seconds in the window, from the index); `runs` carries a run's `lease`
  and `given back` (its lease's end, folded into the run as the index folds: layout 18), `item`, `cpu`,
  `memory`, `said`, `cost known`, `note` and `asked` (the actions it asked for, the index's action records);
  the expand step `proposals` after a goal (its loop's proposals: `id`, `kind`, `title`, `reason`, `diff`,
  `actions`) and a goal's `control says`, `process`, `fit` and `not proposed` (web/control_api.get, cached as
  /api/loop-control is).
- **Round 6 of phase 6 (2026-11-30):** an item's columns `latest` (its latest event's type: the `item_list` view's,
  as the index keeps it; compiled) and `name` (its materialization's `name:` over its fields, computed for the rows read
  alone from `item_fields`; none when it writes none), each the materialization's own field instead when it declares or
  shows one of that name; a `show` column `its fields` after `items` (the fields its materialization's `show:` lists, in
  order, those named in the same `show` once, one holding every row's own id left out); `:q` searched word by word
  (each word in its id or one of its fields) and `:finished hide` not applied while a `where state` the source answers
  or a search narrows them.
  A materialization's readings `title` (a built-in's plain title: Goals), `not finished` (its objects not in a finished
  state, none for one that lives on) and `description` (its definition's), literal or compiled as `open` is: a
  materialization's head is a fields document of them (the `materialization-summary` kind it replaced, deleted).
  The expand step `crossings` after a goal (`goal G | crossings`): its crossings in the window, the newest 20
  newest first, `time`, `crossing` (missed or met), `value`, `how far` (from the crossing's own data, its setpoint
  and error then, in its unit's words) and `link` (the Query page's events about it from it to the next); computed, read
  as /api/loops/G reads them (state.crossings_of: the record's index by key and type).
  Two expand steps after one item's row, each read from its fold (spec/items: that item's events, never the
  record's): `spans` (`item I | items | spans`: each state it entered, oldest first, `start` and `end`, open while it
  is there unless it is a finished state, `by` its materialization's kind of event, `source`, `why` its data says, `moved`
  those in words, `event`; from its moves, else its `state` field's changes) and `relations` (`item I | items |
  relations`: a row a related item both ways, `relation`, `rule` precedence, parent or derived, `way`, `other`,
  `name`, `title`, `materialization`, `state`, `done`, `waiting`, and on every row `waiting on` and `waits on` for a
  panel's words). The presets `item-state-timeline` and `item-relations` are these; both kinds are deleted.
  The expand steps `compare` and `placed` after one item's row (`item I | items | compare`, `placed`; after more than
  one an error): its time in each state it has been in that is not finished (`state`, `took`, `now` so far, `visits`,
  its materialization's `p50` and `p90` there over `stays` stays, `past` when longer than 9 in 10), and its fields whose
  place among its peers' says something (`field`, `value`, `as`, `placed` in words: `96: above 96% of them (the
  median 49.5, from 0 to 99)`); and `as schema`'s rows a field's `fold`, `description`, `from`, `unit`, `holds` (its
  values in words: min, median and max, earliest and latest, true and false, commonest keys, lengths) and `not its
  type`. Computed from spec/itemstats.py as the deleted item-compare and materialization-fields read it: the index's newest
  2,000 folded objects and its stays, kept until the index folds something new, never the record whole.
- **Round 6 of phase 6 (2026-11-30), what a system costs:** the expand step `costs` after a system
  (`$system | costs`): a row a consumer (a block, or a daemon serving blocks, a run it served counted there
  once), `name`, `kind`, `line` (ergostat's own subsystem it is in), `spend` ($ in the window), `cpu` (cores on
  average), `memory` (its largest peak MB) and `link`; `| show spend | as series` (or `cpu`, `memory`) a
  series a line, its own and each internal subsystem's. Computed (costs/overview.py): the window's run ends
  by the record's index and the daemons' own measurements, never a scan.
- **Round 6 of phase 6 (2026-11-30), the Overview's materializations:** a materialization's readings `finished an hour`
  (its items finished in the window, an hour: the card's "out") and `quiet` (it took no event in the window: `show quiet | where
  not quiet` gives the rows the Overview repeats).
- **Round 6 of phase 6 (2026-11-30), what counts a materialization:** the expand step `counted` after a materialization
  (`materialization P | counted`): `kind`, `name`, `why` (in words: `counts its items in review`, `takes every task in
  pending`, `keeps in-review ≤ 2, on stock in-review`, `a balancing feedback loop through ...`, `nothing in the
  model counts its items here`), `system`, `state` (a goal's, now) and `link` (a part the Dynamics diagram around
  it, a block the Blocks diagram, a goal its page); from the model alone (spec/footprint.kind_footprint), never
  the record. Several materializations add a `materialization` column.
- **Round 6 of phase 6 (2026-11-30), one item's life:** the expand steps after one item's row `numbers` (each
  change, `time`, `field`, `value`, of each numeric field that changed at least twice, its latest 200, with its
  `unit`; compiled SQL over `item_numbers`) and `buckets` (its own events per round bucket over its whole life, at
  most 30, `time`, `kind`, `events`, `size`, `total`; computed from that item's fold, spec/itemstats.item_events),
  each `as series` over its own times, not the window's grid (a field a level series in its unit, a kind a count
  series); after more than one item, an error. `item I` finds an item a materialization keys by its data in the item
  index (`item_list`) when its id names no materialization.
- **Round 6 of phase 6 (2026-11-30):** a materialization's state says its `stage` (`states | show state, stage`): waiting
  (its first state and those a block takes from), working, stopped (paused, dead) or done (its finished states), from
  the model alone (rows.stage_of, the Overview's grouping); `states | show stage, items | as series` sums its states
  by stage, a level each in that order, a stage none was in left out. Any states over time are summed in SQL by the
  step they count at (a row a state and a step, never a row a move: a long window, since start, was cut at the SQL
  source's 5000 rows and drew nothing), and with nothing to draw the answer's `empty` says why: none of its items in
  those states in the window, or its states not declared (its state field text with no values). A materialization's
  readings `finished` (its items that first reached a finished state in the window) and `median took` (how long
  they took from arriving; none finished: null), compiled SQL over `item_spans` reading only the window's spans and
  each one's own earlier spans by its id; and `process map` (literal: the address of its process map).
- **Round 7 of phase 6 (2026-11-30), the last of the Diagrams and Events kinds:** the expand step `sessions` after one
  item (`item I | sessions`, or an item's row: `items | sessions`): its AI sessions as sessionlog.sessions_of finds
  them, a session itself, a run's sessions, an agent's latest run's that started any (read by the run's id and the
  agent's item, indexed, never the record through), the rows `sessions` gives a block's; `| events | as log` their
  conversation, the transcript (C18) the item page draws (it replaced the events kind's `sessions: $item`). A
  materialization's readings of the process map of the system the query starts from, as the Diagrams page's Process view
  draws it with no choice of its own (computed: the diagram's own answer, kept a few seconds, never a second read of
  the record): `drawn` (how the map draws it, states, events or runs; none when the map does not draw it, so `where
  kind = materialization and drawn` keeps the map's), `read since` (the time the map reads the record from) and `capped`
  (what the map left out past the most it reads, events, items, nodes or edges, in words; none when nothing). A table
  of them, `views: [process]`, replaced the diagram-materializations kind.

- **Round 8 (2026-11-30), the guide's rough edges** (docs/QUERYING.md's writer found them; the owner approved model
  query extensions in general, NOTES.md 2026-11-29):
  - `where` compares numbers and durations: `<`, `>`, `<=`, `>=`, a value a number or a duration (`30s`, `5m`, `2h`,
    `1d`, `1w`: seconds); a row with none passes none, a text is an error; after `items` compiled to SQL (a number's
    value alone).
  - `items`' `took`: from its arrival to when it entered the finished state it is in, or to the page's moment while
    open; compiled SQL over `item_list`'s `arrived`, `entered` and `state`, kept by the item index as it folds (no
    new column, the layout as it was), the materialization's finished states bound. `show took | as distribution` is the
    items' histogram.
  - `goal NAME` keeps its loop wherever a loop is asked (drawn, listed, expanded); `as document`, one row, is the
    goal's own row (answer._goal_itself), and the editor offers it so.
  - `sort` orders by any reading the rows carry, shown or not: parts' readings are read for the sort when no `show`
    asked them (and a later `show` may name them); items' fields were already read for it.
  - An item's `sessions` (`item I | sessions`, `items | sessions`) are those a session names it by (its relation, as
    `items | follow sessions` reaches them: `item_links`) and those `sessionlog.sessions_of` finds (a session itself,
    a run's, an agent's latest run's); before, a task's were none, as no run of it started one.
  - `materialization NAME | definition` and `goal NAME | definition` are that materialization's or goal's own definition, not
    every definition of the parts the step brings (a bug: the stopper block's YAML came first).
  - `inbox` is narrowed by the selection: the entries whose parts (as `about` reads them: what it names, and the loop
    of a goal among them) meet the parts kept; `all` (the whole model) the whole Inbox. Its fields read in one ask of
    `item_fields`.
  - The editor's "Drawn by" lists the Diagram only for an answer whose own shape is a diagram's view (dynamics,
    control, process); a query with no `as` that ends in rows is a table.
  - `as` takes a kind of panel's name where it draws one shape plainly (parse.PANELS: `stat`, `bars`, `spans`,
    `decisions` a table; `time-chart`, `candlestick` series; `xy` points; `frequency` a response; `transcript` a log):
    the answer is that shape and says the kind (`panel`), which the page then chooses, once a query. A kind of
    several shapes (`heatmap`, `diagram`) is an error naming the shapes to write. The editor offers them after `as`.

- **The items drill-down (2026-12-15, docs/proposals/items-drill-down.md; the owner: "do it, then implement it")**:
  - `show REL.FIELD` after `items` (G4): a related item's field through a to-one relation its materialization
    declares (`cardinality: 1:1` or `N:1`, or none written and no item holding more than one link), compiled into the
    items' query over `item_links` (its relation, the related materializations and the field bound); `REL.state`,
    `REL.first`, `REL.last` the related item's own; a relation wins over a map field's path of that name. To many is an
    error naming `with REL` and `follow REL`; a field the related materialization does not have, an error. Before,
    such a path (and any JSON path in `show`) was read as a field of that whole name: a column of nulls. A JSON path
    no item's field holds, while some item holds the field, is now an error saying what the field holds.
  - `where $field = $value` (G3): a `where`'s column named by a variable, as `show $with`; none chosen, no test
    (select.unfiltered).
  - `blocking` (G5): one item's row, a row per block that could take it from its state, each with why it does not
    now (why/blocks.each_block: the reasons `why` works out, every block's, not the first alone; `would take it now`
    when nothing holds it; what holds the item before any block looks, a lease or what it waits on, said for each).
    Of the record as it is now, as `why`: none at a past moment.
  - `items | runs` (G6): the runs that touched the items, by the item index's `run_links`, never the slice's runs;
    more than 50 items is an error. Every `runs` row now carries `agent` and `who` (block, rung and agent in words: a
    lane that says the rung, invariant 4).
  - `its content`: in a `show` after `items`, its content fields (declared `about: content`, else inferred and
    said); after `follow`, the linked items' other ends by their words, as links (docs/QUERYING.md).
  - `its numbers` (G2): in a `show` after `items`, the fields it declares a number, else (inferred, said) those its
    items hold numbers in: a points panel's axes chosen by no field's name.

- **Writers and lineage over a wider slice (2026-12-16; the owner: "every query works on the whole system until it is
  filtered down"; filtering narrows and never converts one kind into another, and a step that accepts only one item or
  one materialization is "just tables", not a narrowed system)**:
  - `writers` of more than one materialization (`all | materializations | writers`, `$system |
    writers`) or of more than one item (`materialization P | items | writers`) answers the production chain: a row per
    writer and kind of thing it writes (`way` writes), and per block and kind it reads (`way` reads: the model's
    `takes:` and `on:`, and the record's runs that took one of its items), with `materialization` beside. Before, it was
    an error ("writers follows one materialization; these parts hold N"). One materialization's and one item's rows are
    as they were; their doc carries the blocks that read it, so `as graph` draws them too.
  - `lineage` of more than one item, or of kinds of thing (`all | materializations | lineage`), sums
    per kind of thing: a row per field and the writer that set it, on how many of the items it did, its changes and
    runs. Before, it was an error ("lineage follows one item"). One item's rows are as they were.
  - Both are drawn `as graph` (node.writers_graph, node.lineage_graph, kind `model`): the production chain program →
    kind → program; one item's fields ← the runs that set them ← what those runs took and what started them; many
    items' or kinds' writer → field → kind. A line back in a graph of kind `model` is said as a feedback loop, never a
    defect (query/graphs.CYCLE). Each answer is bounded: 40 kinds, each kind's newest items (20 for one, 60 shared
    among several, at least 5 a kind) while they hold at most 20,000 events, the items given at most 50 holding at most
    60,000 events, 300 lookups of a run by id; each cut said in the notes.
  - An id two materializations hold (a review keyed by its question's id) is folded as the materialization it was asked
    of, never the first that matches it.

- **The datasheet (2026-12-16, [record-shape.md](record-shape.md), adopted with changes by the coordinator on the
  owner's instruction; overturnable by the owner)**:
  - `as datasheet` answers a table (S2) with its columns' facts (S2's *datasheet* profile: `profile: datasheet`,
    `heads`, `of`, `total`), drawn by C19. `as datasheet` on a slice is one datasheet, for the slice's focus (an item,
    a goal, a materialization, a part); more than one row is an error that suggests `per item`. `as datasheet per
    item` is one per item, stacked (at most 20, then "and N more"), with no links between them. `of fields` (what it
    holds) and `of readings` (what is measured of it) say which attributes. `of` and `per` follow only `as datasheet`
    (no clash with `as of TIME`: that `of` comes straight after `as`).
  - The component's declared options are words after the shape, `as KIND WORD VALUE ...` (the owner, 2026-12-16: one
    way to choose a rendering in a query): `as datasheet fields 8`, `as datasheet per item fields 8`, `as graph nodes
    as schema` (also `nodes as datasheet`), each said once, in any order. After a shape with no declared options a word
    another shape takes is an error naming it. What changes the data is a step before `as` (`| first 5 | as
    datasheet`), never a word after it. The same option in the words and in the panel's `draw:` is a `check` error:
    "say it once, in the query or in draw:". The bracket after a shape (`as graph (nodes as schema)`) is gone: an error
    naming the words; the fork's bracket comes straight after `as` and stays.
  - `as schema` is drawn by C19 as a datasheet of the materialization's fields (each its name, type's word, "inferred"
    when not declared, description, values, and fill only when not full; the key in the head).
  - `as graph nodes as schema` on materializations is the ERD (C6's `node.datasheet`), and the default drawing of
    `associations | as graph`: each box its kind's datasheet, relation fields its edges, each edge its fan-out ("4 →
    12", "3 each (2–4)"); the layers from the relations' declared `precedence:`.
  - `items | as table` with no `show`: its columns are id, state, first, last and all the items' own fields (declared
    and held, then held but undeclared, by name; at most 40).

**Kept out:** `by`, `sum`, joins and arithmetic. They are SQL's: the model query says what the model gives meaning
to (which metric, which view, which states are finished, which cap), and SQL does the rest.
