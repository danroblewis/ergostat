# Model-shaped pages: the solver reads the model's shape

> **Status: a design note (2026-12-06); its first stage built as a prototype ahead of approval** (section 10). The
> analysis is the one the owner agreed to on 2026-12-06, with his corrections of the same day: the model's shape is
> **information the solver knows**, never a page structure laid down before the solve; and it is **a graph, not a
> tree** (section 3). Invariant 14 (*Solved, not composed*): the shape enters the solver as facts, freely added; any
> rule that reads them is a proposal, off by default until the owner decides (docs/solver/proposals/scope-terms.md).
> Any new component or composition named here is a Bible proposal (docs/DESIGN-BIBLE.md 4.4).

## 1. The principle, in the owner's words

On disconnected parts of a diagram (2026-12-06): if the things in a dynamics, control or process diagram fall into
isolated sub-graphs, *"they are not the same things."* We can split the graphs into several smaller graphs, and
*"those graphs can be used as scopes to scope other panels."* If an earnest model has no relationships between
subgroups, *"we can genuinely say that those are separable. Their separability is an emergent pattern that we derive
from our model, and it is an interesting and good pattern to use in our visualizations and layout planning."*

On what that means for the page (the same day, after the analysis in this note):

> *"Right. And it's supposed to only be as good as the model. When the layout doesn't make sense, it should be because
> the model needs to be better. The layout should get better as the model gets better. Improvements in the model
> should correlate with improvements in the layout. That is a good thing."*

And his correction, which sets how the shape is used:

> *"It could be a separate section per subgraph, but it isn't necessarily that. The layout engine can be aware of the
> segmentation. We don't need to artificially separate things, it can be emergently separated by the layout solver if
> the layout solver is aware of it and have constraints and rules related to it."*

This sits on three things already settled:

- **Invariant 8** (CLAUDE.md): one control system; *"disconnected parts are found by graph analysis, never separated
  by declaration."* This note takes it one step further: what graph analysis finds is not only a drawing split but
  something every panel on the page can be placed by.
- **Invariant 13** and DESIGN.md 8.1: the page looks like a textbook. Groups are told apart by space alone (no boxes,
  no cards, no stripes); a setpoint is a muted dash; chart lines are ink.
- **The solver is like CSS** (page-design-engine, 2026-12-05): *"it is a SOLVER like CSS, not a generator ... we give
  constraints, it solves; if we don't like a page we add constraints. It receives an unordered set of panels and
  decides order, sizes, padding, margins, positions; everything in YAML is a preference it may override."*

So: the model's shape goes into the solver as facts about each panel, and as terms and constraints that read those
facts. Sections, a parts-by-aspects grid, or one mixed grid are what the solve comes to when they score best. A small
model may well land in one grid; a large one in clear groups. Nothing is separated by hand.

## 2. Where the code is today

- **Diagrams are already cut by graph analysis, per drawing.** `ergostat/web/ui/src/lib/layout/split.ts` `partsOf`
  takes one answer's nodes and edges, joins them by union-find over its edges (and a node to its `parent`), sets aside
  *blank* nodes wired to nothing (a cloud, a collector, a sampler, an input or output alone) as `loose`, and gathers
  content wired to nothing into a last part, "the rest". `DashboardView.tsx` (the `parted` memo) turns a diagram whose
  answer has 2 to 4 parts into 2 to 4 panels, `draw: {part: K}`, each titled by `labelOf` (a loop's comparator, a
  subsystem, its stocks); the first says the loose line (`looseLine`), the others `draw.loose: quiet`.
  `DiagramPanel.tsx` draws only that part with the same function, so the two agree.
- **The cut is per view, not per model.** Dynamics, control and process are each split on their own edges. A stock
  that a materialization counts and a goal holds can fall in one dynamics part and one control part with nothing saying
  they are the same thing; and the charts, tables and stats on the page know nothing of either.
- **The model's graph exists, once.** `ergostat/modelquery/graph.py` is one directed graph of the model's parts
  (stock, flow, auxiliary, parameter, sensor, controller, valve, block, goal, materialization, budget, daemon, system) with
  edges `flow`, `information`, `signal`, `fills` and `counts`. Materializations' associations (item lineage between
  materializations) are read by `modelquery/associations.py`. `modelquery/coupling.py` already measures how coupled two
  sets of parts are by five signs (`events`, `readings`, `flows`, `stocks`, `explained`).
- **The solver's panels** (`lib/layout/facts.ts` `factsOf` → `PanelFacts`) carry their component, the answer's
  buckets, the dimensions they split on, the selections they can write (`emits`) and the narrowings they take
  (`accepts`), an importance, a signature `sig` (its query text, with `#part K`), and a `family` (panels of one row
  group with the same query but `show`). Nothing about which part of the model they are about.
- **The terms** (`lib/layout/terms.ts`): `adequacy`, `placement`, `position`, `hidden`, `waste`, `stretch`,
  `family`, `length`, `load`, `motor`, `stability`, `author`, `redundancy`, `omitted`, `coverage`. `family` charges a
  family spread over several rows; `redundancy` charges two panels with the same `sig`; `coverage` counts the
  *views* (questions) the page's query could answer that no shown panel answers. The solver's only sections today are
  a filter's group (`linkSection`: `by:WRITER`, the writer and its readers under the writer's name, a group gap
  around them) and the YAML's rows.
- **The candidates** (`ergostat/modelquery/candidates.py`): a system's questions are system-wide (`stocks`: all its
  stocks and auxiliaries as one time chart; `flows`: all its flows; `flows-of`: one dynamics drawing), plus the
  purpose questions (`purpose`, `purpose-rate`: the materializations whose items reach a finished state).
- **The critic** (`ergostat/layout/critic.py`, `ergostat check --layout`): legibility, targets, colour, group gaps,
  reading order, hidden data, as findings that vote or say they do not yet.
- **Findings as objects** (`ergostat/numbers/findingobjects.py`): what check finds is an object of the built-in
  materialization `ergostat.finding`, keyed `CODE@ABOUT`, with a `source` (`check`, `loops`, `residual`) and the modelling
  `request` it raised. This is the route section 8 uses.

## 3. The model's shape: a scope graph found, never declared

The owner, 2026-12-06: *"The dynamics model may be separable, but the control system may not be separable, and the
process diagram is often very separable when the other two are not, so it's not as simple as making the model query
result set separable and nesting the subqueries under the new segment, this is generating another graph instead of a
stricter hierarchy, there are still many options because its a graph to explore and not a tree to traverse, and that
graph gives the solver more things to explore and solve with."*

So the shape is not one hierarchy (parts > modules > loops > chains > elements) but **each view's own cut** of the one
graph (graph.py), and the overlaps between them:

| scopes | what is joined | a part is |
|---|---|---|
| `dynamics:NAME` | stocks, flows, auxiliaries, parameters by `flow` and `information` | a connected component of the stock-and-flow graph |
| `control:NAME` | goals, controllers, valves, the sensors a controller reads, the plant they measure and set, by `signal` and the plant's `flow` | a connected component holding a goal or a controller |
| `loop:NAME` | one goal's loop (select.py `goal_loop`) | inside a control part; two loops may share a valve or a stock |
| `process:NAME` | materializations by their relations (declared or inferred: the model's, not the record's), with what each counts | a connected component of materializations |
| `lifecycle:NAME` | one materialization and what it counts | inside a process part |
| `model:NAME` | every link kind but `fills`, and `counts` | a **truly separable** part: no relationship in the model to any other |

Each scope is an element set (node ids) and the truly separable parts it falls in. The **scope graph**: a node a scope,
an edge between two scopes that share elements, with how many, the Jaccard index and which contains the other. A
dynamics part and a control part overlap in the stocks a loop holds; a lifecycle and a dynamics part in the stocks a
materialization counts. Relations between panels are read from these overlaps, never from membership in a tree: a panel
about `loop:a` is near a panel about `dynamics:x` in proportion to what they share.

Named from its goal (the first by name), else its main stock (the most wired), else its materialization, else its most
wired node. A node wired to nothing in a view is loose there (a sensor alone, a valve no controller sets); content
wired to nothing (a stock, an auxiliary, a goal) is gathered into one last part of the view, `rest`.

The finer levels of the first analysis (loosely coupled modules; chains in causal order) are not computed yet: they are
more facts of the same kind, each a set of elements, and would join the scope graph as further nodes.

**Context.** Two kinds of node do not hold a part together, and are left out first:

- **Context.** A shared resource that touches everything (the AI budget, a daemon, a system's own node, a block that
  fills roles in two or more parts or in none, a collector wired to nothing, ergostat's own upkeep systems and
  materializations beside a slice that has parts of its own) joins every part to every other and says nothing about how any
  one of them works. Shown once, beside the parts, never the glue that makes the model one part. Any other node of a
  hub kind (parameter, auxiliary, materialization: a PLACEHOLDER list) whose removal leaves its neighbours in three or more
  parts is context too, and said (`hubs`). (Invariant 3: an agent fills roles and is not one; a block filling roles in
  one part goes with that part.)
- **Blank.** A drawing's part made only of clouds and collectors is not a scope; it is named in the loose line.

**Declared systems against emergent parts.** A system the owner declared and the parts found need not agree: one
system can hold two separable parts, or one part can run across two systems. The mismatch is a design hint, said
plainly ("`billing` holds two separable parts: `invoices` and `refunds`"), never a fault (section 8).

## 4. How the solver uses it: facts, terms and constraints

The shape is information about each candidate panel. The page structure is whatever the solve finds best.

### 4.1 The facts

*As built (stage 1): each candidate panel may carry one **scope** (`PanelFacts.scope`: its id, view, element set and
truly separable parts), from the scoped candidates and from a drawing's segments. The rest of this section is the
fuller footprint first proposed.*

Each panel's facts get its **footprint** in the hierarchy, from the parts its query is about (the model query knows
them: coupling.py's "a set of parts is the graph's node ids, as a slice holds them"):

```ts
// lib/layout/description.ts, PanelFacts (proposed)
shape?: {
  part: string | null;      // the separable part it is about (null: several, or none)
  module?: string;          // the module within it
  loops: string[];          // the loops it shows something of
  chains: string[];         // the chains it shows something of
  elements: string[];       // the elements, kind.name
  rank: number;             // its causal rank: the earliest of its elements in the condensation's order
  context: boolean;         // it is about the context band (a budget, a collector, modelling)
  aspect: string;           // what it says of them: structure | pv-sp | mv | dv | inflow-stock-outflow | end-rate | open
}
```

A panel about the whole model (the goals table, the decisions) has `part: null` and is placed by the terms it already
has.

### 4.2 The terms (soft: preferences, in demerits)

| term | prefers | charges |
|---|---|---|
| `together` | panels of one part near one another, contiguous in reading order, sharing column edges | each panel of a part separated from its part's others by a panel of another part (interleaving), and the distance in rows |
| `apart` | a group gap between panels of different parts where they meet (more space around a group than within it, critic.py's gap ratio ≥ 2) | a part boundary drawn with an in-group gap |
| `multiples` | parts of the same shape (the same aspects, the same kinds of loop) laid out aligned: the same aspect in the same column, parts by rows, a small multiple | the same aspect of two like parts in different columns or forms |
| `causal` | reading order (row by row, left to right) that follows causal rank within a part: upstream before downstream, a controller's panel above its plant's, feedback below | each pair read against its causal order |
| `context` | the context band's panels together, after or beside the parts, once | a context panel inside a part's run |
| `coverage` (re-meant) | every loop and every chain represented once: a loop by its PV against SP, a chain by its stocks and flows (section 6) | each loop or chain with no panel, by its importance |
| `redundancy` (re-meant) | — | two shown panels showing the same element with the same information (the same aspect of the same elements), not only the same query text |

`together` and `apart` are what make sections emerge: when a model has three parts of ten panels each, the cheapest
page puts each part's panels in a run with a group gap between runs, which reads as three sections. When a model has
one part, or two parts of two panels each, `length`, `waste` and `stretch` outweigh them and the page is one grid.
`multiples` is what makes a parts-by-aspects grid emerge when the parts are alike; `family` is its special case today
and can stay as one.

A part's heading: when a run of one part is long enough to need one, the solver may draw its name above it (as it does
for a filter's group, `linkSection`); the name is `labelOf`'s, from the model (its goal, its subsystem, its stocks).
Whether it draws one is the solve's choice, by `load` and `length`.

### 4.3 The constraints (hard)

- **No filter link across parts**, except on `time` and on an attribute both parts carry (a field both parts'
  materializations have, a system both are in). In the solver this is one more check where links are made, beside "one
  writer per name, no panel reads its own, writers before readers": a link from writer W to reader R is legal only if
  `W.shape.part === R.shape.part`, or its `dim` is `time`, or its `dim` is in both parts' attributes.
- **Each part owns its selection state.** A name a writer sets is scoped to its part (`picked@PART`), so a selection
  percolates to the readers of its part and no further; time is the page's. This settles how far a selection reaches.
- **Inside a part, the diagram is the filter.** A part's diagram is the first writer offered for its readers (a click
  on an element narrows the part's charts to it); the solver still chooses whether to use it (every panel can act as
  a filter; the solver decides).
- **Blank parts are not scopes**: no panel is made for one; it stays in the loose line.

## 5. Rows, re-meant

A row of the page is the solver's, not the model's. What the shape adds are three arrangements the terms can reach,
none required:

- **Parts by aspects** (small multiples): when two or more parts share a shape, `multiples` rewards rows of parts and
  columns of aspects (PV against SP, MV, DV; or inflow, stock, outflow), each cell the same component in the same form.
  Tufte's small multiples; what the owner loved in the tripartite cost panel.
- **Runs of one part**, one after another, with a group gap: when parts differ in shape.
- **One grid**: when the model is small and the other two would cost length and white space.

**Inside a part, the diagram as the frame.** The textbook way to show a loop with its behaviour is the drawing with
small charts beside the elements they describe, as margin notes: the stock's PV against SP next to the stock, the
valve's rate next to the valve. Today's components cannot do this: a diagram draws itself and a chart draws itself,
and the solver places rectangles. What it needs:

1. the diagram to say, after it is laid out, where each element is (its anchor boxes, in the panel's coordinates), as
   one more output of its skeleton;
2. a composition that places small charts at those anchors, beside the drawing, without crossing its lines (the
   layout rules' `line-through-part` and `label-collision` hold for the notes too);
3. the solver to treat a diagram and its notes as one unit with its own forms (the whole drawing with notes; the
   drawing alone with the charts beside it in a row; the charts alone, narrow).

That is a new composition: **a Bible proposal (4.4), flagged, not to be built from this note.** Until it is decided,
the nearest the solver can come is `together` and `causal`: a part's charts placed right after its diagram, in the
diagram's causal order.

## 6. Which charts, and how many

Per loop (control texts' canonical set; Åström and Murray):

- **PV against SP**: the controlled quantity with its setpoint as a muted dash (DESIGN.md 8.1). A goal and the stock it
  holds are the same quantity: one chart, never two.
- **MV**: what the controller sets (the valve's flow, or the controller's output).
- **DV**: the disturbance, measured or estimated (invariant 7), when the loop has one.

Per chain (Sterman): its **inflow, stock and outflow** on one time axis, rates and level told apart by tone and
named at their ends.

Per lifecycle (a materialization whose items reach a finished state): its **end-state rate** and **open count** (what
`purpose` and `purpose-rate` already say for the whole system, said per part).

Per part: **one diagram**, of the view that suits it: control for a part made of loops, dynamics for one made of
chains, process for one made of a lifecycle. The others stay one click away (its link), not on the page.

Redundancy is then exact: the same element with the same information. Coverage is exact: every loop and every chain
represented once. A loop whose PV cannot be charted (its sensor reads no series) is not a solver problem (section 8).

In candidates.py, this is a new set of questions per loop, chain and lifecycle, each a model query narrowed to its
part (for a loop, `goal NAME` or `loop NAME`; for a chain, `connecting A, B`), with its `shape` said. Whether the
model query can say each of them today (a goal's PV with its setpoint as one series answer, a valve's MV) is checked
in stage 4; where it cannot, the gap is said and the language is extended first (model queries first: CLAUDE.md).

## 7. Small pages, large pages

The hierarchy is also the order of detail. A narrow band, or a short glance, shows the upper levels: a part's purpose
number and its goals' state, one line or tile each. Opening a part (its heading, or a click on its diagram) shows its
loops and chains. In the solver this is folding by level: lower-level panels carry less importance in narrow bands,
so `length` and `omitted` fold them first; a part's summary is never folded while its details are shown.

## 8. The layout as a sensor of the model

The owner: *"When the layout doesn't make sense, it should be because the model needs to be better."*

### 8.1 Rules

1. **The solver is never tuned to hide a model defect.** No term, weight or special case that reads an example's
   names, or that is fitted to make a particular model's page look right. Terms read the shape; the shape comes from
   the model. (A test: the solver's code names no model part, system or example.)
2. **A page that does not make sense is first sorted**: on the bench, draw the same case's page from its true model
   (the benches have truths, below). If the true model's page makes sense, the defect is the model's: route it to
   modelling. If it does not, the defect is the solver's: fix the solver.
3. **What the solver cannot place well is said**, as a finding, never smoothed over.

### 8.2 What is routed, and how

Each is an object of `ergostat.finding` (findingobjects.py), with a new `source: layout`, keyed `CODE@ABOUT`, and
through it a modelling request when modelling is on (the route `check` and `residual` findings take today). The Inbox
sees a decision only when modelling proposes a change to the model, answered by policy as every other (no approvals
of layout findings themselves: they are evidence, not decisions).

| code | when | likely defect |
|---|---|---|
| `parts-co-move` | two separable parts whose readings move together (a correlation over the window, as numbers/discovery.py `_corr` measures; coupling.py's `readings` and `explained` signs) | a missed link between them |
| `part-only-blank` | a part of only clouds and collectors | a source or sink with nothing modelled behind it |
| `loop-without-pv` | a loop whose controlled quantity reads no series | a sensor missing, or a loop that is not real |
| `system-splits-part` / `system-holds-parts` | a declared system that cuts a separable part, or holds two | the boundary drawn in the wrong place (a design hint) |
| `context-everywhere` | a node that would join most parts and is not of a context kind | a hub the model leans on, or a link drawn too freely |
| `panel-of-nothing` | a panel whose query is about no part of the model | the query reads something the model does not hold |

The rule for wording is the Inbox's: something that is not broken is never shown as failing. These are "worth a
look", as `ergostat findings` says now.

### 8.3 The measurement: does the layout get better as the model does?

The claim to test: across models of one case, layout quality rises with model quality.

**Benches.** The insight harness (scratchpad `insight/harness`, branch `insight-harness`:
`research/materialization-inference/bench/e2e/fast.py` and `parts.py`), whose per-part grader scores a model against the
case's truth: materializations, keys, states, end states, fields, relations, stocks and flows (precision and recall), loops
found and each loop's sensor, valves, sign, lag and setpoint, each 0 to 1. Cases: `farm`, the seven `dyn-*` cases
(dyngen, known structure) and `aws` (loops only). Where the harness is absent, `e2escore.py` gives the same columns.

**A ladder of models per case**, two kinds:

- *natural*: the pipeline's own drafts, by budget and passes (`fast.py run CASE --work W --passes P` for a grid of W
  and P), and the true model at the top;
- *ablated*: the true model with known defects put in, one kind at a time and at three doses: links removed
  (`information`, `signal`, an association), two materializations merged, a loop's sensor removed, a system boundary moved.

**Measures per model.** Its grade (the mean of parts.py's columns, and each column alone). Its page, solved with the
weights frozen before the run (the Overview, at 1280 and at the medium band's narrowest): the solver's total demerits,
the critic's votes, coverage of loops and chains, redundancy, and the agreement between the model's separable parts and
the truth's (adjusted Rand index over the true elements). For the ablated ladder also: whether a layout finding
names the place of the defect put in (precision and recall of findings against the defects).

**Test.** Per case, Spearman's rank correlation between grade and layout quality across the ladder; the claim holds
when it is positive in most cases and clearly positive (ρ ≥ 0.5, the threshold chosen before the run) pooled. The
control: the same ladder solved by today's solver, blind to the shape; if it correlates as well, the shape is not what
does it.

**Run.** The solver is TypeScript running in a worker; the facts it was given are already captured in the page as
`window.__ergostatLayout`. The run needs a small runner that solves captured facts outside a browser (node over
`solve.ts`), the pages loaded on a copy with `ERGOSTAT_HOME` set to a temporary folder and its own VictoriaMetrics
(CLAUDE.md), AI off. aws takes about 12 minutes a replay; run it alone.

## 9. The build, in stages

Each stage is small, ships on its own, and waits for the owner's word on what is marked.

**1. A model-query step for the shape.** In the language's style (QUERYING.md: an expand step lists rows, the same
word with a name narrows, as `loops` and `loop NAME`):

- `separable`: a row for each separable part (`part`, `label`, `purpose`, `loops`, `chains`, `stocks`, `goals`,
  `systems`, `context` (what of the context band touches it), `blank`, `link`); `separable NAME` keeps that part;
- `chains`: a row for each chain (`chain`, `from`, `to`, `stocks`, `flows`, `rank`, `part`); `chain NAME` keeps it;
- `context`: the context band's parts;
- `modules` and `module NAME` later, when a page needs them.

Code: modelquery (select and expand steps, graph.py for the components and the condensation, coupling.py for the
modules), QUERYING.md, the goldens. The answer of any model query also says which parts it is about, so a panel's
footprint is read, not guessed. *Owner decides:* the words (`separable`, `chains`, `context`, and whether the unit is
called a "part" though `parts` is a step already); which edge kinds join a part (does a shared agent join, or is it
context); the context test's threshold.

**2. Shape-aware solver terms.** `PanelFacts.shape` filled by facts.ts from the answers' footprints and one
`all | separable` read for the page; the terms `together`, `apart`, `multiples`, `causal`, `context` in terms.ts,
weights placeholders as the others; split.ts's per-view parts replaced by the model's parts, so the diagram's cut and
the page's agree. No fixed sections anywhere. *Owner decides:* whether a part's name is drawn above its run when the
solve finds one; the screenshots on aws-sim (one grid or groups) as the first read.

**3. Filter links and selection state per part.** The cross-part link check in solve.ts beside the existing hard
rules; names scoped to a part; the diagram offered first as a part's writer. *Owner decides:* which shared attributes
may link two parts (time only, or also a field both carry).

**4. Chart choice per loop, chain and lifecycle.** New questions in candidates.py with their `aspect`; `coverage` and
`redundancy` re-meant in terms.ts; any query the model query cannot say yet added to the language first. *Owner
decides:* the canonical set (PV/SP, MV, DV; inflow/stock/outflow; end-state rate and open count) and whether a loop
with no DV shows nothing for it (yes, by the empty-panel rule) or says so.

**5. The diagram as the frame.** A Bible proposal (4.4): the diagram's anchors as an output, the margin-note
composition, its forms. Written up, reviewed by someone else, decided by the owner; built only then. *Owner decides:*
the proposal.

**6. The model-quality feedback and the measurement.** Layout findings as `ergostat.finding` objects with
`source: layout` (findingobjects.py), from the solver's facts and the critic; `check --layout` says them. Then the
experiment of 8.3: the headless runner, the ladders, the frozen weights, the report. *Owner decides:* which findings
raise a modelling request and which are only said; the threshold of the test.

## 10. What is built (2026-12-06, a prototype ahead of approval)

- **Determine** (`ergostat/modelquery/scopes.py`): the scope graph of a slice, per view, as section 3; computed from
  the model alone, once a slice, kept on the model's graph (made again when the model is loaded again).
- **Provide** (`answer.py`): a drawing's answer (`as dynamics`, `as control`, `as process`, and the bare slice's
  drawing sections) says its `segments` (the parts it draws apart, cut as split.ts cuts it, each with the model parts it
  draws, the scope of its view it is and every one it draws something of) and carries the `scope_graph` of the query's
  start. Each segment is the diagram shape over its nodes (docs/bible/proposals/diagram-segments.md). Steps:
  `scopes` (a row a scope; `scopes | as graph` the scope graph) and `scope NAME` (one part of one view, to scope any
  query): QUERYING.md *Scopes*.
- **Candidates** (`candidates.py` `scoped`): for a system's page, a diagram of each part of each view that has two or
  more parts, and the system's stocks, goals and runs questions asked of each part; one per element set and question;
  ranked (drawings first), the first 24 kept, the rest said (`scoped_dropped`). Each carries its scope and the question it is a version
  of (so the page's coverage counts it with the question asked of the whole).
- **The solver**: the scope as a fact on each panel (facts.ts), a drawing's parts given their segment's scope
  (DashboardView). The rules that read it are proposed and off by default (docs/solver/proposals/scope-terms.md):
  `together` (proximity by overlap; interleaving of separable parts), `multiples` (`family` generalised), `spine`
  (`coverage` over the model's parts, the organising view explored by the search), `sameParts` (`redundancy` over
  element sets), and the hard rule `separable-links`.

## 11. Open questions for the owner

1. The unit's name: "separable part", "piece", or another word, given that `parts` is already a step?
2. Does an agent filling roles in two parts join them, or is it context (this note's proposal)?
3. May a filter link two parts on a field both carry, or only on time?
4. When a long run of one part forms, should it carry its name as a heading, or be told by space alone?
5. Should layout findings raise modelling requests from the start, or only be said until the measurement (8.3) shows
   they point at real defects?
6. **What the first build found on examples/aws-sim (chirp, 2026-12-06).** chirp's own model is one part in every view
   (`model:router-budget`; dynamics 1, control 1, process 1), with modelling and the ten collectors as context: its
   Overview has nothing new to place, which is the model's shape, not the solver's. The `modelling` system is where the
   views disagree, as the owner predicted: 6 truly separable parts, dynamics 4 (and a `rest` of three lone stocks),
   control 5 (one a loop each), process 3; its scope graph 26 scopes and 63 overlaps (24 containments). Its control
   *drawing* is one connected segment (shared process blocks join the loops) where the model's control links make five
   parts: the drawing joins what the model keeps apart. Which is right is a question for the model or the drawing.
7. **Is a part worth its share of its view?** A part's panel's importance is scaled by its share of the view's
   elements (a fact), so the default rules keep the whole drawing over one part; without it they chose the most
   legible single loop and lost the rest.
8. **The proposed terms are weak against stability.** With them on, `together` charged the modelling Overview 2.6
   (a separable part interleaved) and the solve kept the remembered layout: `stability` (weight 3) and the reorder
   margin outweigh it. The weights are the owner's to pick.
