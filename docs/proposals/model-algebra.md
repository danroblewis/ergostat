# Proposal: the model algebra, a query language about one type

> **Status: a proposal for the owner, revision 3 (2026-12-03). Nothing here is built.** Revision 1 was the first
> draft ("I like most of the model algebra document ... good first draft"). Revision 2 took the owner's five points
> on it (section 1.2). Revision 3 records the owner's answers to the open questions (section 19) and rewrites what
> they change, most of all section 12: a query with no `as` renders the whole slice, bounded. Revision 4 adds groups
> after a pipe, the fork `as (…)` and `against` (D9 to D11), records the last six answers (D12 to D17), and a section for whoever builds it (20: the grammar and
> the type rules). Section 21 (approved 2026-12-04, built) adds the aggregations and what the design sets still needed (D18 to D25). It builds on the model query as it is ([docs/QUERYING.md](../QUERYING.md), the user
> guide; [model-query.md](../bible/proposals/model-query.md), the design and its history) and on this week's fixes
> ([control-queries.md](control-queries.md)). Where this page says "today", it means the code in
> `ergostat/modelquery/` at `bdc68adb8`. Every number was measured on Story 1's fixture (`tests/fixtures/story1`,
> the AWS simulators' example with its drafted `task` materialization) in a scratch `ERGOSTAT_HOME`, or counted over the
> 261 distinct model queries saved in the page designs, the presets, the templates and the examples. A query
> marked `# proposed` does not run yet. One marked `# runs today` does.

## Summary

The model query reads well, but it is not yet a language about one thing. A query passes along a set of parts, then
rows of one of thirty kinds, then a shape, and several steps quietly change which of these they hold. This proposal
makes it a language about one type, the way SQL is about tables, and makes almost every step one that makes the
model smaller.

| # | decision | section |
|---|---|---|
| 1 | **The one type is the slice**: some of the model's structure, the data it covers, a window. `all` is the whole model with all its data. | 3 |
| 2 | **Coverage is a union of per-part covers**, read from today's indexes, never by scanning the record. | 4 |
| 3 | **Widening is the exception.** After the audit, two steps grow what they are given: a group (a union) and `with`. Every other step narrows, converts or shapes. The `loops` widening becomes the narrowing `loops through`. A test fails when a new widening step appears. | 6 |
| 4 | **Parts are named by plural nouns**, `all \| goals stuck` for `all \| where kind = goal and state = stuck`. `where` stays for comparisons. | 7 |
| 5 | **A union is a group in brackets**, one member a line, at the start or after a pipe, where it is an OR filter. Intersection and difference narrow: `\| in (…)`, `\| drop (…)`. Several renderings of one slice are `as (…)`, a fork; comparison is `against`. | 9 |
| 6 | **Coverage is an algebra over the record**: a slice's cover, its complement (`unexplained`), and the overlap of two slices, a measure of how coupled two systems are. | 10 |
| 7 | **No `as` renders the whole slice**, every rendering it has data for, each bounded, on the Query page and in the panel editor only. `as X` restricts what is computed. A panel requires `as`; its kind is inferred from it. | 12, 13 |

The owner's answers to the open questions are recorded in section 19.

## 1. The owner's ideas

### 1.1 The first round

1. **A language about one type.** "Our dataset is the model ... we could think of `all` as returning the entire model
   itself including all metrics and events ... the query language is about filtering it down. Then some of the query
   features change the data type ... the chart type is almost unnecessary at that point, we could just add a final
   filter to change the chart type. We might also want to include union rules, which would be like combining
   subsystems. A grammar of modeling systems."
2. **The data is events and metrics with structure over them.** "`all` refers to all of the events and metrics data
   we have including all of the structure around them; `all | materializations` refers to the subset of events and metrics
   that have structure, which includes the structures; `all | goals` a subset of events and metrics and structures
   that have goals related to them; `all | goal some-specific-goal` the set of events and metrics and structures
   related to that goal."
3. **No `as` is the whole composition.** "What would a raw query for `all` show ... there is no one format for it, so
   it might return a dynamics diagram, control diagram, process diagram, all of the materialization items into their
   tables grouped by materializations, every related metric, etc. `all | subsystem asdf | goal some-goal` would show that
   large composition but only in subsystem asdf and only related to some-goal, and `... | as control` would only show
   the control diagram."
4. **Narrowing never grows the answer.** "A longer query with more filters should have less content."
5. **Sub-queries.** "If someone wanted to get a control diagram for a set of goals, and that set of goals is dynamic,
   they might want a nested query."
6. **Model queries in the YAML, later.** "A pretty good way to find a value for a particular stock ... shorter and
   easier to understand than a long promql or sql query, and it hides the internals."

### 1.2 The second round, on revision 1

1. **A union is a group, not a step.** `tasks | union (modelling | goal events-explained)` reads as an operation on
   `tasks`. A group of queries in brackets is the union. It is "the prettier form of
   `union(tasks, modelling | goal events-explained)`".
2. **Be suspicious of expansion.** "We do want most of the operations to filter and reduce the size of the model ...
   there are some cases where we would expand the model based on what's in it, but when we find things that expand
   the model we need to be suspicious, those are probably anti-patterns sneaking in."
3. **Plural nouns, not `where kind = X`.** The owner has "never liked" `where` clauses: `all | goals`, `all |
   blocks`. `all | materialization task` stays, meaning the submodel of everything related to that materialization.
4. **Coverage is an algebra.** "I might use a feature like this to check how interrelated two systems are: if they
   have their own projections that are based on a lot of the same events, or if they share a lot of metrics, they
   might have flows in common as well, or if they use stocks from a parent system ... there's an algebra part to this
   as well that was not covered in the document."
5. **Panels named, their kind inferred from the shape.** A panel always has a name. Its kind is usually left out
   and inferred from the shape its query answers.

## 2. The language today, as the code answers it

### 2.1 What a query passes along today

`modelquery/answer.py` `evaluate` walks the steps left to right over a `State` that holds two things in turn:

| stage | what it holds | where | steps that work on it |
|---|---|---|---|
| a selection | `Selection` (select.py): a set of part ids, plus drawing flags (`folded`, `open_`, `dropped_edges`, `internal`), plus what the steps named (`goals`, `item`, `materializations`) | `_select` | the select steps, `where`, `show` |
| rows | `Rows` (rows.py): a `kind` (one of about thirty: `items`, `runs`, `events`, `states` ...), typed columns, the rows | `_expand`, then `_where`, `_show`, `_sort`, `_first` | the expand steps, then the shape steps |
| an answer | one of the Bible's shapes, made by its handler | `as_drawing`, `HANDLERS` | `as` |

The data a selection covers is never part of the selection. Each expand step finds it again, each in its own way:
`items` goes through the `counts` edge to a materialization, `events` uses block names as event sources, `runs` goes
through blocks, and `steps` through goals. So "what `goal X` covers" exists today, but it is spread over thirty code
paths instead of being said once.

### 2.2 What `all` is today

`all` selects every node of the model's graph (`start_parts`): 170 parts in Story 1. A system's name (or `$system`)
selects that system's view: its own parts and those an edge brings in, plus a `system.C` node for each child. That is
54 parts for `chirp`, which is seen through to its only child, `tasks`. "S and everything below it" is written
`all | where in S`, which is 55 parts for `tasks`. (Since 2026-12-16 `all` is the user's systems only, 64 parts in
Story 1; ergostat's own are the system `ergostat`, and `(all; ergostat)` is every node: 3.2.)

### 2.3 What was measured

Each query was run on Story 1 through `modelquery.answer.answer`, the function `GET /api/query` calls.

| query | answer | what it shows |
|---|---|---|
| `all \| as table` | 170 rows | `all` is every part |
| `all \| as control` | 69 nodes, 6 loop rows | every control loop, every system open (this week's fix) |
| `all \| goal tasks-running-held \| as control` | 11 nodes, 1 row, `layout: row` | the goal's loop alone |
| `all \| goal tasks-running-held \| as table` | 9 parts | the loop's parts |
| `all \| materialization task \| as table` | 20 parts | the materialization, the stocks and flows that count it, the blocks that take its items and the flows they move |
| `all \| goal model-fits \| goal tasks-running-held \| as control` | nothing drawn | two narrowing steps intersect |
| `all \| goal tasks-running-held \| keep stock.tasks-pending` | **error**: "not among the parts the steps before left" | a narrowing step that empties the slice is an error |
| `all \| keep stock.tasks-pending \| goal tasks-running-held` | 0 rows | the same two steps in the other order: empty, no error |
| `all \| where kind = goal \| first 2 \| as control` | **error**: "as control draws parts: it comes before the rows are expanded" | `first` on parts turns them into rows |
| `all \| sort name \| goal tasks-running-held` | **error**: "goal selects parts ..." | so does `sort`; `show` does not |
| `all \| costs` and `all \| goal tasks-running-held \| costs` | 2 rows each, the same | `costs` ignores the selection |
| `all \| events \| as log` | 18,128 events | the record holds 18,162: the 45 of source `ergostat` and the 6 of the session hook (`claude`) are reached by no part |
| `all \| goal tasks-running-held \| events \| as log` | 32 events, **2.2 s** | the events of its two blocks (`stopper`, the implied `keep-tasks-running-held`); `all \| keep block.ecs-feed \| events` takes 8 ms. Not looked into |
| `all \| materialization task \| items \| where state = running \| readers` | **error**: "readers follows one item" | `readers` takes one item only |
| `all \| goal tasks-running-held \| as process` | 10 nodes of `all`'s 16 | the process view picks the materialization counting the loop's stock, not the parts |
| `$system \| loops \| as table` against `all \| goal X \| loops \| as control` | rows of feedback loops against a widened drawing | `loops` means two things, chosen by the step after it |

**What surprised me.** Four things, none of them visible from the guide:

- Three steps change the type without saying so: `first` and `sort` turn parts into rows, and `loops` either widens
  or lists, depending on what follows it (`_widens`).
- Narrowing steps do not commute. The same two steps answer empty in one order and fail in the other.
- `all` does not cover all the data. `all | events` reaches only events whose source is a block of the model, and
  `all | sessions` is every session only because of an equality test against the whole graph (`sel.parts ==
  set(g.nodes)`).
- Selecting an item or a materialization, and every drawing, go through `web/server.py` (`_subset`, `drawn`). Part of the
  language is answered by the web server's code.

## 3. One type: the slice

### 3.1 What a slice is

A slice is a description, not data. It has four fields:

| field | what it is | today's nearest |
|---|---|---|
| **structure** | a set of the model's parts (nodes of graph.py's graph); the edges are those between them | `Selection.parts` |
| **restriction** | the items it is narrowed to: all of them, or a set of item ids (`item X`, a sub-query's items) | `Selection.item`, one only |
| **time** | a window `[since, until]`, and the moment it is read *as of* (now, or a past time) | the request's `since`, `until`, `past` |
| **lens** | how it will be drawn: systems folded or opened, edge kinds left out | `folded`, `open_`, `dropped_edges` |

A slice may also have a **focus**: the one part its last naming step named (`goal X`, `materialization P`, `block B`, `item
I`). The focus is the part a one-row answer (`as document`) and a goal's steps (`crossings`, `parts`) are about, as
`goal X | as document` already answers "the goal's own row" today.

The **data** of a slice is not stored in it. It is a function of the first three fields:

```
data(slice) = cover(structure) ∩ restriction ∩ time
```

`cover` is defined in section 4. The lens never changes the data, only the drawing.

### 3.2 `all`, a system, `$system`

- **`all`** is every part of the user's systems, every item, all time (the page's window narrows it: section 11),
  opened. Its data is all of the record and all the metrics. ergostat's own bookkeeping (its built-in materializations,
  the systems of a template marked internal such as modelling, and their parts: what `drop internal` drops) is a system
  of its own named **`ergostat`** (owner, 2026-12-16): `all`, `$system` and a user's system leave it out, `ergostat`
  selects it alone, and the group `(all; ergostat)` (9.1) is every part. It is a separate scope of the one model, never
  removed from it (invariant 8 and 10.4): `drop internal` after `all` is a no-op, and the steps that read runs as
  evidence (`runs`, `made`, `writers`, `lineage`, `causes`, `caused`, the work log) still read them. A singular naming
  one of ergostat's own parts from `all` answers empty with a note (5.4 item 3).
- **A system's name** is its view, as today: what it contains (spec/scope.py) and a box for each child. A box is a
  part, `system.C`. What it covers is said in section 4.4.
- **`$system`** is the page's system, or the top level's view at the top. Unchanged.

### 3.3 The owner's phrases, as slices

| the owner's phrase | the query (section 7's words) | what it covers |
|---|---|---|
| `all` | `all` | every part, every event, every series |
| `all \| materializations` | `all \| materializations` | the materializations, every event they fold, their items and their series: the data that has structure |
| `all \| goals` | `all \| goals` | the goal parts and what each covers: their own events and r, y, e, u |
| `all \| goal some-specific-goal` | `all \| goal tasks-running-held` | the goal's loop and everything its parts cover (4.3) |

Note the third row. `goals` keeps the goal parts alone, and a goal part's own cover is small. The data "that has goals
related to it" is the cover of the goals' *loops*: `all | loops through (all | goals)` (a narrowing, section 6). The
plural selects parts and the singular selects a submodel. Section 7.2 has the rule.

A slice stays small whatever the size of the record: it is about as big as the model, hundreds of part ids. It is
resolved to data only by a converting step, and then only as much as that step reads (section 14).

### 3.4 The OLAP comparison, and where it stops

Slicing an OLAP cube on its dimensions picks the cells at those coordinates. Here, choosing parts picks the events,
items and readings those parts cover. The comparison stops in two places:

- **The dimensions are a graph, not a set of hierarchies.** `connecting`, `path`, `around` and `loops through` walk
  edges. A cube's dicing has nothing like them.
- **A cell can be covered by several parts.** An event can be a block's (its source) and an item's (folded into it)
  at once. Coverage is a union, so a cell is in the slice if any part left covers it. The laws (section 8) and the
  coverage algebra (section 10) both rest on this.

## 4. Provenance: what each part covers

### 4.1 The rule

The cover of a set of parts is the union of each part's own cover:

```
cover(S) = ⋃ { cover(p) : p ∈ S }
```

So removing parts never adds data (monotone), and `cover(A ∪ B) = cover(A) ∪ cover(B)`: a group covers exactly the
data its members cover (section 9). A rule that looked at the whole set at once would lose both properties, for
example "the events of the blocks that fill a role in a loop that is entirely selected". No such rule is allowed.

### 4.2 Each kind of part

A part covers four kinds of data:

- **events**, in the record;
- **items**, folds of events, in the item index;
- **readings**, metric series in VictoriaMetrics;
- **runs and sessions**, items of `ergostat.run` and `session`.

Each cell below says what is covered and the index that answers it. Nothing in the table needs a scan of the record.

| part | events | items | readings | runs, sessions |
|---|---|---|---|---|
| `stock` | those folded into its items | the items of the materialization that `counts` it, while they are in the states it counts, within the window | its sensors' series | none |
| `flow` | the moves it counts (`transitions` of its materialization between its states) | the items that made those moves | its sensor's series; else the rate as `how` says it | none |
| `auxiliary`, `parameter` | none | none | its sensor's series, if any | none |
| `sensor` | its `sensor.*` events (refused, failing) | none | its series (by its part's name; a sensor with `metrics:`, its own series by `ergostat_sensor`) | its runs if it is a `run` sensor |
| `controller` | its decisions (`valve.opened` of its valves) | none | none | none |
| `valve` | its openings (`valve.opened`, by `item`) | none | `ergostat_valve_position{valve=…}` | none |
| `block` | those it recorded (`source` is it or starts `it/`), and those about it (`key` is it); not the events of the items it made (`made \| events` reads those) | the items its runs made (`made`) | `ergostat_run_cost_usd{block=…}`, `ergostat_block_output{block=…}` | its runs; its AI sessions |
| `goal` | its own events (`goal.*` about it: crossings, alarms) | its item in `ergostat.goal` | its r, y, e, u (literal r; y its sensor's series; u its valve's) | none of its own |
| `materialization` | the events it folds (its kinds and its remainder) | all its items | `MATERIALIZATION_items`, `MATERIALIZATION_transitions_total` | none |
| `budget` | none | none | the spend of the blocks it covers | none |
| `daemon` | its `daemon.*` events | its item in `ergostat.daemon` | its cpu and memory | none |
| `system.C` (a box) | the cover of everything inside C (4.4) | the same | the same | the same |

**How each is read, bounded.**

- **Events** by source come from `ev(source, time)` in `eventquery.db`. By item they come from `events(item, seq)`
  and from the item index's `item_events(rid, seq)`.
- **A materialization's events** are counted per minute in `kind_events`.
- **Items** come from `item_list` by `(materialization, state)`, and their spans from `item_spans`.
- **A flow's moves** come from `transitions`. `run_links` gives runs by item.
- **Readings** are a PromQL selector per part, each named in the model. rows.py already writes these as `compiled`.
- **Totals** come from the count tables (`kind_events`, `event_counts`, `steps`, `stays`), never from counting rows
  of the record.

### 4.3 A goal, worked through

In Story 1, `goal tasks-running-held` is 9 parts (`all | goal tasks-running-held | as table`):

- its stock, `tasks-running`, and the stock's flows;
- its sensor, its controller and its valves;
- the goal itself;
- the blocks `stopper` and `keep-tasks-running-held`, which fill its roles.

Its cover is the union of theirs:

- **its loop's parts:** the 9 above (the structure itself);
- **its stock's items and their events:** the `task` items while they are in the states `tasks-running` counts, and
  the events folded into them (`goal tasks-running-held | items` reads these today, through the `counts` edge);
- **its sensors' readings:** the series of `tasks-running`'s sensor, and the goal's r, y, e, u;
- **its blocks' runs:** the runs and sessions of `stopper` and `keep-tasks-running-held` (`| runs` reads these today:
  4 runs).

`all | goal tasks-running-held | events` is then the union of the stock's items' events (the events its materialization
folds into them: decided, D3), the blocks' events and the goal's own events. `where via = block` right after
`events` keeps the blocks' own, as the work log's `via` does. Today it is only the blocks' events (the 32 above). This is the main change a reader would
see. Because it reads more, it is bounded as section 14 says.

### 4.4 A box covers what is inside it

A system drawn as one box (`system.C` in a view, or a system `fold`ed) covers everything inside it. So `$system |
events` at the top level counts modelling's events too, the way `costs` already counts "a system with everything
inside it". This keeps both of these true:

- a parent's view does not draw its child's inside (the owner's 2026-12-01 decision);
- a parent's totals still add up.

A child's inside parts cannot be chosen through the box. `open`, `all | system C`, or starting from `C` reaches them.
This is data reaching past the structure drawn, so section 6 audits it as a widening.

### 4.5 What nothing covers

Three kinds of data are covered by no part:

- **events no materialization takes**: the record's `unexplained()` postings (eventquery.py), the set modelling's
  `unexplained-events` stock counts;
- **events of a source no block is**: in Story 1, the engine's own (`source: ergostat`, 45) and the session hook's
  (`claude`, 6);
- **series no part reads**: a collector's free series (freemetrics.py), which modelling's structure finder already
  calls "free series".

`all` covers them anyway, because `all` is defined as everything, not as the union of its parts' covers. That makes
`all` the one place where `cover(all)` is bigger than `⋃ cover(p)`, and the difference is the complement (section 10).
After any narrowing step, the slice covers only what its parts cover.

### 4.6 Defined and inferred; events and metrics

- **Invariant 11.** Each datum carries the provenance of the part that covers it: a row of `items` says whether its
  materialization was declared or inferred, and a series says whether its flow was. When two parts cover one datum, it is
  *declared* if either of them is.
- **Invariant 10.** A slice points into both stores and merges neither. Its events and items resolve to the record
  and the item index (SQL, the events language), and its readings resolve to PromQL selectors. A conversion produces
  one or the other, as each expand step does today.

### 4.7 Narrowing the data, not only the structure

Today `item X` narrows the structure to the parts the item passed through. Under a slice it also narrows the
**restriction** to `{X}`. So `all | item X | events` is X's events, not every event of the blocks it passed. A `where`
on rows after `items` narrows the rows, not the slice. To carry an item set back into a slice, use a sub-query
(`item in (…)`, section 9.4).

## 5. Types and step signatures

### 5.1 The types

| type | what it is | made by |
|---|---|---|
| **Slice** | section 3 | a start or a group; every narrowing step |
| **Rows(kind)** | typed rows of one kind (items, runs, events, states, readers ...) | a converting step |
| **Series**, **Log**, **Graph**, **Response**, **Document**, **Pivot**, **Points**, **Distribution**, **Schema** | the Bible's data shapes (DESIGN-BIBLE section 2) | `as`, or inferred (section 13) |
| **Drawing** | a dynamics, control or process sub-model (S6, S7, S8) | `as dynamics`, `as control`, `as process` |
| **Slice view** | every rendering the slice has data for, each bounded (section 12) | no `as`, on the Query page and in the panel editor |

The shapes and the Drawing are the Bible's. The slice view is a list of them, so it adds no shape and no component.

### 5.2 Five kinds of step

| kind | signature | promise |
|---|---|---|
| narrowing | Slice → Slice | the result's structure, restriction and time are each within the input's |
| widening | Slice → Slice, Rows → Rows | grows what it is given on purpose; rare, listed, and justified (section 6) |
| converting | Slice → Rows(kind), or Rows(k) → Rows(k′) along a link the model holds | reads only the data the slice covers |
| shaping | Rows → Rows | keeps, orders or names columns of rows it was given; never reads new data |
| viewing | Slice → Drawing, or a lens option on a Slice | never changes the selection |

### 5.3 Every step, mapped

The steps as proposed, with today's spelling where it differs:

| step | kind | signature | notes |
|---|---|---|---|
| `goals`, `blocks`, `stocks`, `flows`, ... (today `where kind = …`) | narrowing | Slice → Slice | section 7 |
| `connecting`, `path`, `around` | narrowing | Slice → Slice | walk only the parts left |
| `goal NAME`, `goal X, Y`, `goal in (…)` | narrowing | Slice → Slice | ∩ the goals' loops; focus X when one |
| `loop NAME` | narrowing | Slice → Slice | ∩ a feedback loop |
| `loops through …` (today `… \| loops` before a drawing) | narrowing | Slice → Slice | ∩ every loop through the parts named (section 6) |
| `item ID` | narrowing | Slice → Slice | ∩ what it passed through; restriction ∩ {ID} (4.7) |
| `materialization NAME` | narrowing | Slice → Slice | ∩ its submodel (7.2) |
| `block NAME`, `budget NAME`, `keep A, B` | narrowing | Slice → Slice | ∩ the parts named |
| `about ENTRY` | narrowing | Slice → Slice | ∩ what the entry names and its goals' loops |
| `where TEST` (on parts) | narrowing | Slice → Slice | comparisons the words cannot say (7.4) |
| `drop …`, `drop (…)` | narrowing | Slice → Slice | with stubs |
| `in (…)` | narrowing | Slice → Slice | intersection with another query (9.3) |
| `unexplained`, `shared` | narrowing (data) | Slice → Slice | section 10 |
| `during`, `since`, `between`, `as of` | narrowing (time) | Slice → Slice | section 11 |
| a group `( … )` at the start | widening | Slices → Slice | the union (9.1) |
| a group `( … )` after a pipe | narrowing (widening if a member is) | Slice → Slice | OR filters (9.7) |
| `as ( … )` | viewing | Slice → several answers | the fork, Query page only (9.8) |
| `against` | converting | Slice or Rows → the same, then and now | later (9.9) |
| `with REL` | widening | Rows(items) → Rows(items) | section 6 |
| `follow FIELD` | converting | Rows(items) → Rows(items of another materialization) | a join along a declared relation |
| `neighbours`, `causes`, `caused`, `relations`, `readers`, `writers`, `lineage`, `next`, `associations` | converting | Rows(items) → Rows | rows about other things; the slice does not grow |
| `items`, `states`, `moves`, `fields`, `kinds`, `counted` | converting | Slice → Rows | from the materializations the slice covers |
| `runs`, `sessions`, `made`, `compared` | converting | Slice → Rows | from the blocks |
| `steps`, `funnel`, `parts`, `decisions`, `crossings`, `alarms`, `proposals` | converting | Slice → Rows | from the goals (the focus, when there is one) |
| `events` | converting | Slice → Log; Rows(items, runs, sessions, made) → Log | |
| `feedback` (today `loops` before rows), `definition`, `attention`, `inbox`, `costs` | converting | Slice → Rows | |
| `overlap` | converting | Slices (a group) → Rows | section 10 |
| `stays`, `spans`, `compare`, `placed`, `refused`, `numbers`, `buckets`, `field PATH`, `assist`, `questions` | converting | Rows(items) → Rows | most take one item |
| `where TEST` (on rows), `show`, `sort`, `first` | shaping | Rows → Rows | on a slice: `show` names readings; `sort`, `first` order and cut its parts (5.4) |
| `fold`, `open`, `drop edges` | viewing (lens options) | Slice → Slice, lens only | never which parts |
| `as SHAPE`, `as KIND` | viewing or converting | Slice or Rows → a shape | section 13 |

### 5.4 Steps that do not fit today, and what to do

1. **`loops` has two meanings.** It widens before a drawing or a select step, and lists feedback loops before
   anything else. *Do:* the widening becomes the narrowing `loops through` (section 6), and the listing becomes
   `feedback`. Two saved queries list loops. None widens.
2. **`first` and `sort` turn a slice into rows.** *Do:* on a slice they stay narrowing and ordering. Then
   `all | goals | sort -urgency | first 3 | as control` draws the three most urgent goals.
3. **`keep A` fails when A was narrowed away.** *Do:* answer empty, with a note. That makes narrowing steps
   commute. A name the *model* does not have stays an error.
4. **`costs` ignores the slice.** *Do:* read the blocks and daemons the slice covers, boxes included (4.4). Every saved
   use is `$system | costs`, so none changes.
5. **`events` on a slice reads only blocks as sources.** *Do:* use the slice's cover (4.2).
6. **`all | sessions` is "every session" by an equality test.** *Do:* let the cover rule give it.
7. **`readers` takes one item.** *Do:* allow up to `MOST_IDS` (50) items, as `sessions` does.
8. **`as process` picks materializations, not parts.** *Do:* draw the materializations the slice covers, always. For `all`
   that is every materialization of the user's systems; `(all; ergostat)` adds ergostat's own (3.2).
9. **`all | as dynamics` folds modelling, while `all | as control` opens it.** *Do:* `all` is opened in all three
   views, and `fold modelling` folds it.
10. **`goal X` from a start that does not hold X answers empty with no word.** *Do:* keep it empty, with a note naming
    the system that holds X.
11. **`item`, `materialization` and the drawings call into `web/server.py`.** *Do:* move `_subset` and `drawn` under
    `modelquery/`, or into a module both import, so the property tests can call the language without the web server.

## 6. Widening is the exception

### 6.1 The principle

A step makes the model smaller, turns it into rows, or shapes rows. **A step that grows what it is given is the
exception.** It needs a reason that no narrowing form or group can give, and that reason is written beside it in this
section. The owner: "when we find things that expand the model we need to be suspicious, those are probably
anti-patterns sneaking in."

The principle is kept by code, not by memory:

- **One list.** `parse.py` holds `WIDENING`, the steps allowed to grow what they are given. Every other step is held to
  the never-grows law (8.1) by the property tests.
- **A guard test.** `tests/test_model_algebra_laws.py` asserts `WIDENING` equals the known set. A new step that grows
  its input fails the never-grows law unless it is added to the list, and adding it fails the guard, whose message
  points here. A new widening step therefore needs a deliberate edit to two places, and a reviewer sees both.
- **Said in the answer.** A query that used a widening step says so in its answer line ("widened by with: 12 related
  items added"), the way a cut is said today. `check` does not refuse a saved query that widens: the language allows
  the listed widenings, and the owner's queries are the owner's.

### 6.2 The audit

Every step and rule that adds something the steps before did not select:

| what widens | what it adds | verdict | instead |
|---|---|---|---|
| `loops` before a drawing (`keep stock.X \| loops`) | every loop through the parts, from the whole start | **goes** | `loops through stock.X`: the input ∩ the loops through X. From `all`, the same answer; after a narrowing step, never more |
| `goal X \| loops` | X's loop and every loop sharing a part with it | **goes** | `loops through (all \| goal X)`: a narrowing with a sub-query (9.4) |
| `where kind = goal and state = stuck \| loops` | the stuck goals' loops | **goes** | `goal in (all \| goals stuck)`, or `loops through (all \| goals stuck)` |
| `union (Q)` (revision 1) | Q's slice | **goes** | a group (section 9) |
| a group `( A ⏎ B )` at the start | the members' union | **kept** | the one way to combine two queries; its brackets mark it |
| a group after a pipe `x \| (a ⏎ b)` | nothing, when its members narrow | not widening | each `x \| a` lies inside `x`; a member holding `with` makes it widening, and the guard counts it |
| `with REL` (after `items`) | the related items, one hop a relation, beside the item | **kept, watched** | a group of `follow`s would give the items but not one work log merged by time with `via` on each row. It follows only declared relations, is capped at 200, and says each row's `via` |
| `follow FIELD` | the items a relation names, *instead of* the rows | not widening | a join to another kind of row (converting) |
| `neighbours`, `causes`, `caused`, `relations`, `readers`, `writers` | rows about other items or parts | not widening | converting: rows of another kind, bounded (story 7's caps) |
| `about ENTRY` | what the entry names, and the loops of the goals among it | not widening (input ∩ that set) | kept; its loops are the entry's goals' submodels, as `goal X` |
| `goal X` | the loop's long way round and the blocks filling its roles | not widening (input ∩ the loop) | kept: the loop is defined by the model |
| a view's start adding a part's sensors, controller and valves (`_view`) | the roles of what the system contains | not widening | the start defines the slice; nothing before it to grow |
| a box covers its inside (4.4) | data of parts not drawn | **kept, watched** | totals that add up (`costs` does it today); `drop (all \| system C)` leaves C's data out |
| `as process` drawing the materialization counting a selected stock | a materialization not selected | **kept, as a view** | a view draws the slice's cover; that materialization is the stock's cover |
| a goal's cover including its stock's items' events (4.3) | events of parts' items | not widening | the cover is defined per part; it never grows the structure |
| the old implicit whole-loop drawing of `as control` | other goals' loops | **gone** (2026-12-03) | already removed by this week's fix |

After the audit, `WIDENING` is `with`, the group at the start, and a group after a pipe with a widening member. The two watched rules, a box's cover and the
process view's materialization, are kept with their reasons and listed in the guard test's message, so they are never
mistaken for precedent.

## 7. Words for parts: plural nouns

### 7.1 Plural nouns select parts

A plural noun keeps the parts of its kind. Each is a narrowing step:

| noun | today |
|---|---|
| `goals`, `blocks`, `stocks`, `flows`, `sensors`, `valves`, `controllers`, `auxiliaries`, `parameters`, `materializations`, `systems`, `budgets`, `daemons` | `where kind = goal`, `where kind = block`, ... |
| `goals, blocks` | `where kind in (goal, block)` |

None of these words is a step name today, so none collides (`parts` stays the goal step it is; `items` stays a
conversion, since items are not parts).

### 7.2 A singular noun and a name select a submodel

The singular noun with a name selects **the submodel of everything related to that thing**, and makes the thing the
slice's focus:

| step | its result set (the input ∩ ...) |
|---|---|
| `goal X` | X's control loop: its stock, sensors, controller, valves, the flows of the stock and the blocks along it (the long way round too), the goal, and the blocks filling those roles (select.py `goal_loop`) |
| `materialization P` | P itself; each stock and flow that counts it (`counted_in`); each block that takes its items, and the flows those blocks move (spec/footprint.py `kind_footprint`, graph.py `touched`). Story 1's `task`: 20 parts. Its data is all of P's items and the events it folds, plus what those parts cover (4.2) |
| `block B` *(new)* | B and the roles it fills (its `fills` edges: the sensors, controllers and valves it acts as) |
| `item I` | what I passed through, and the restriction `{I}` |
| `loop R1` | a feedback loop's parts |
| `system S` *(new)* | everything in S and in the systems inside it: today's `where in S`. The owner's `all \| subsystem asdf` is `all \| system asdf` |

Readings and one-row answers after a singular are its focus's. `all | goal $goal | show state, keeps | as document`
reads the goal, not its eight other parts. Today this is written `all | goal $goal | where kind = goal | ...` (19
saved queries).

### 7.3 Property words after the noun

A property test reads as words after the noun, all of which must hold:

```
all | goals stuck | as control                                      # proposed: where kind = goal and state = stuck
all | blocks ai failing | show name, failing | as table             # proposed: where kind = block and rung = ai and failing
all | goals stuck, correcting | show name, stuck at | as table       # proposed: state in (stuck, correcting)
all | materializations not internal | as table                           # proposed: where kind = materialization and not internal
all | blocks in $system | as table                                  # proposed: where kind = block and scope = $system
```

The rules:

- **A word is a value of one property of that kind, or a reading that is true or false.** The property values are a
  goal's state (`met`, `correcting`, `stuck`, `unmeasured`), a block's rung (`person`, `ai`, `narrow-ai`, `decision`,
  `program`, `rule`), `internal` and `inferred`. The readings are any yes-or-no reading the kind carries (`failing`,
  `daemon`, `alarm`, `quiet`, `ran`, `drawn`).
- **A comma joins values of one property** (either holds). **`not`** comes before a word. Words in sequence all hold.
- **`in S`** after a noun is "S contains it" (today's `scope = S`). That is the one prepositional word.
- **`check` refuses a word that means two things for that kind**, naming both. If the model's own names collide with
  a word (a goal named `stuck`), the name is still written after the singular, `goal stuck`. Words follow only the
  plural.

**The options weighed:**

| option | example | for | against |
|---|---|---|---|
| a. a step per word | `goals \| stuck` | each step is one narrowing | three pipes for one idea; `stuck` alone after `blocks` means nothing |
| b. **words after the noun** | `goals stuck` | reads as the owner wrote it; one step, one idea; the editor completes the words of that kind | needs one word list per kind |
| c. adjectives before | `stuck goals` | plainest English | the noun, which says the kind, comes last, so completion cannot offer the right words |
| d. `where` kept, shorter | `goals where state = stuck` | no new rule | keeps what the owner never liked |

**Decided (D12): b.** It is the owner's own example, and completing after the noun is easy because the noun says which words
fit.

### 7.4 `where` survives, for comparisons

`where` stays for what words cannot say:

- **comparisons and patterns on parts**: `where name ~ 'tasks-*'`, `where exception ~ 'behind*'`, `where urgency > 3`;
- **every test on rows** (after a conversion): `where state = waiting`, `where took > 1h`, `where outcome = failed`.

`where kind = X` stays valid as an alias, answered the same. `check` suggests the noun form, and nothing breaks.

### 7.5 Today's `where`, mapped

Over the 261 saved queries, 178 have a `where`, 211 `where` steps in all:

| today | count | proposed |
|---|---|---|
| `where kind = X` alone (on parts) | 61 (goal 36, block 10, materialization 7, flow 3, stock 3, budget, system, daemon 1 each) | `goals`, `blocks`, ... |
| `where kind = X and name = …` | 38 (`$agent`, `$row`, literal names) | `block $agent`, `materialization ergostat.inbox`, ...: the singular (7.2) |
| `where kind = X and scope = $system …` | 16 | `blocks in $system …`; first checked against `$system \| blocks` (7.6) |
| `where kind = X and` a rung, `daemon`, `alarm`, `failing`, `ladder` ... | 18 | words: `blocks daemon`, `blocks alarm`; an `exception ~ …` pattern stays a `where` (4) |
| `where id = $row` | 3 | `keep $row` |
| another test on parts (`objects`, `quiet`, `log` ...) | 6 | words where the reading is yes-or-no |
| `drop where internal` | 19 | `drop internal` |
| `where` on rows (state, `item = $look`, `counted` ...) | 50 | unchanged |

About three quarters of the `where` steps on parts become nouns and words (142 → about 10 left). Every `where` on
rows stays.

### 7.6 One question the words raise

`all | where kind = block and scope = $system` (16 saved queries, the Agents page) and `$system | where kind = block`
should be the same set: a system's view is what it contains (`start_parts`), and `scope = S` is "S contains it". They
differ in two corners: a system seen through to its only child, and a goal in a view only by `needs:`, shown only
while stuck. The 16 are rewritten as `$system | blocks` only after a test shows the same rows on Story 1 and on the
nested `shop` model. Until then, `all | blocks in $system`.

## 8. The laws

### 8.1 Stated

For any slices `s`, any narrowing steps `n`, `m`, any viewing step `v`, and any queries `A`, `B`:

| law | statement | compared on |
|---|---|---|
| L1 never grows | `n(s) ⊆ s` | parts; rows' ids after the same converting step; loops drawn; nodes drawn; events, items, series counted |
| L2 idempotent | `n(n(s)) = n(s)` | the same |
| L3 commute | `n(m(s)) = m(n(s))` | the same |
| L4 views select nothing | `parts(v(s)) = parts(s)`, and every converting step after `v` answers as without it | parts, rows |
| L5 union | `A ⊆ (A ⏎ B)`, `B ⊆ (A ⏎ B)`, `(A ⏎ B) = (B ⏎ A)`, `(A ⏎ A) = A` | parts, data |
| L6 intersection and difference | `A \| in (B) = A ∩ B`, `A \| drop (B) = A ∖ B`, `(A \| drop (B) ⏎ A \| in (B)) = A` | parts, data |
| L7 a step distributes over a group | `(A ⏎ B) \| n = (A \| n ⏎ B \| n)` for `n` an intersection with a fixed set (`goals`, `goal X`, `drop internal` ...) | parts, data |
| L8 only listed steps widen | a step not in `WIDENING` satisfies L1 | the guard (6.1) |
| L9 a step distributes into a group | `x \| (a ⏎ b) = (x \| a ⏎ x \| b)`; and when `a`, `b` are `FIXED`, `x \| (a ⏎ b) ⊆ x` and the group commutes with any `FIXED` step | parts, data |
| L10 a fork is its members | member *i* of `x \| as (a₁ ⏎ … ⏎ aₙ)` answers as `x \| as aᵢ` (under the fork's bounds) | each answer |

`⏎` stands for the newline between a group's members (section 9). `FIXED` and `WALKING` are the lists of 20.2. L3, L7
and L9 hold for the steps that are an
intersection with a fixed set: the nouns and words, `goal`, `keep`, `where`, `drop`, `loop`, `item`, `materialization`,
`block`, `budget`, `about`, `in (…)`. They do not hold for the walking steps (`around`, `connecting`, `path`), whose
result depends on what is left. Those satisfy L1 and L2 only.

**Drawings.** L1 on drawn nodes has one exception, a box. `$system` draws `modelling` as one box, and a narrowing step
can open what the box held. The test compares drawn nodes after mapping each one to its box in the input. The same
mapping is used by `test_a_narrowing_step_never_grows_the_answer`, which today skips the check when a box is present.

### 8.2 As property tests

A new test file, `tests/test_model_algebra_laws.py`, generalises today's table-driven
`tests/test_model_query_control.py` (two models, eleven steps) to generated ones.

**The model generator** uses seeded `random`, stdlib only, with no new test dependency. It makes:

- 2 to 4 systems, nested at random to depth 3, one of them marked internal (as modelling is);
- 3 to 12 stocks spread over them, chained by flows, some flows across systems;
- 0 to 4 goals, each on a stock, with a sensor, the implied controller and a valve block. Sometimes a second goal
  shares the stock, or a block is shared by two goals: the cases that broke this week;
- 0 to 3 materializations, each counting one or two stocks by state, two of them sometimes taking the same events (for
  `overlap`, section 10).

Each model is written as YAML and loaded through the ordinary loader, so `check` must pass it. A model that fails is
redrawn, never tested.

**The record generator** makes 200 to 2,000 events from two feed blocks, folding items through the materializations'
states over two hours. A tenth of them are of a type no materialization takes (the complement), and there are a few runs.
It is built with the helpers `tests/fixtures/story1/build.py` uses.

**The query generator** builds:

- a start (`all`, a random system, `$system` at the top, or a group of two of these);
- 0 to 3 narrowing steps valid on the model;
- a probe: one of `as table`, `as control`, `as dynamics`, `items`, `runs`, `events`, `as series`, `overlap`.

Each law is checked on one query and its variants: with a step added, doubled, swapped, a lens step inserted, a second
query grouped with it, intersected or dropped.

**The oracle** compares only what the law names: part ids, row ids, the `rows` of a control answer, drawn node ids
mapped to boxes, and the totals an answer states. It never compares the readings' values, which depend on the clock.

**Size and time.** Answers on Story 1 took 1 to 250 ms. A unit-suite run (50 models, fixed seed) is marked
`@pytest.mark.slow`. A full run (200 models, any seed) is done by hand or nightly. A failure prints its seed, the
model's YAML and the queries, so it can be kept as a plain test.

### 8.3 What the laws would find today

Run against today's language:

- L3 fails on `keep` (5.4, item 3).
- L1 fails on `costs` (item 4) and on `loops` before a drawing (item 1).
- `first` and `sort` (item 2) show up as errors where the variant expects a slice.

That is phase 0's check (section 17): the failures should be exactly the list in 5.4.

## 9. Combining: groups

### 9.1 A group is a union

Queries in brackets, one a line, are one slice: the union of theirs.

```
(
  tasks
  modelling | goal events-explained
) | as control                                     # proposed: a system, and one loop beside it
```

It is `union(tasks, modelling | goal events-explained)`, written so that no member reads as an operation on another.
On one line, members are separated by `;`:

```
(tasks; modelling | goal events-explained) | as control                         # proposed
(all | goal tasks-running-held; all | goal model-fits) | as control             # proposed
```

### 9.2 The separator, and the rules that settle it

**The separator is a newline, or `;` on one line. A comma is not a separator.** Commas already join values inside
steps: `goal X, Y`, `keep A, B`, `show a, b`, `goals stuck, correcting`. In `(all | goal a, b)`, `b` could be a
second goal or a second member, so a comma cannot do both. The owner asked for newlines or commas, and newlines are
the one that is never ambiguous. `;` is offered only for one line.

Inside a group's brackets a newline ends a member, **except**:

- when the next line begins with `|` or `)`: the house style already breaks a long query before its pipes, so a long
  member is written as today;
- when the line ends with `|`, `,` or `(`: the member is plainly not finished;
- inside a nested bracket (a `where (a or b)`, a value list, an inner group), whose own rules apply;
- on a blank or comment-only line: no member.

Outside a group, line breaks are spaces, as today. No existing query changes meaning, since no saved query starts
with `(`.

```
(
  tasks
    | goals stuck
  modelling
    | goal events-explained
) | as control                                     # proposed: two members, each continued by its pipes
```

### 9.3 Intersection and difference narrow, so they are steps

A union grows, so it is a group: a shape of its own, symmetric, marked by brackets. An intersection or a difference
only narrows what is on the left, so each reads naturally as a step that filters it:

| operation | written | kind | today |
|---|---|---|---|
| union | `( A ⏎ B )` | widening (the group) | none |
| intersection | `A \| in (B)` | narrowing: keep what B also holds | `A \| goal X` is already an intersection, with one loop |
| difference | `A \| drop (B)` | narrowing: leave out what B holds | `drop where …`, by a test |

```
all | in (all | system tasks) | as control                                    # proposed: tasks' own parts
all | goals | drop (all | system modelling) | as table                        # proposed: = all | goals | drop where in modelling
(tasks; all | goal model-fits) | drop (all | goals met) | as control          # proposed
```

Intersection is commutative, so `A | in (B)` reads as a filter of A without implying an order. Difference is not
commutative, and the step form says which side is kept.

### 9.4 Sub-queries are semi-joins only

A narrowing step may take its values from a query, `in (…)` where a name goes:

```
all | goal in (all | goals stuck) | as control                                          # proposed
all | goal in (all | materialization task | readers | goals) | as control                    # proposed
all | goal in (all | materialization task | items | where state = running | readers | goals) | as control   # proposed
```

The owner's example, `all | goal in (all | materialization ticket | items | where age > 1d | readers) | as control`, is the
third, with Story 1's names (`task` for `ticket`; items carry `took`, not `age`). Its inner query fails today with
"readers follows one item" (5.4, item 7). The second query's inner part runs today as
`all | materialization task | readers | where kind = goal | as table` (3 rows).

- **What the inner query may return:** a slice, or rows whose `id` names parts (`readers`, `counted`, `attention`, a
  parts table), or rows of items (`item in (…)`, which narrow the restriction). The step keeps the values of its own
  kind and says how many it ignored.
- **Evaluated** inner first, then outer, once each. There are no correlated variables.
- **Bounded:** at most 200 values, two levels deep. The inner query shares the outer's deadline and counts toward its
  40 steps.
- **Cached** under its own text and window (query/engine.py `Kept`), so a page whose panels share one inner query asks
  it once.
- **Errors** are underlined inside the brackets, at their place in the whole text.

`goal in (…)` always takes a query. A list of names is written `goal X, Y`. In a `where`, `name in (a, b)` stays a
list of values: the step decides, so no bracket is ambiguous.

### 9.5 No correlated sub-queries

A correlated sub-query reads a value of the outer row ("for each goal, the items of *its* stock older than its
setpoint"). It is not proposed:

- **Readability.** A correlated query must be read inside-out, against a row the reader cannot see.
- **Cost.** It runs once per outer row, which is the shape of the slowdowns the owner has seen on long records.
- **It is covered elsewhere.** `repeat: {by: QUERY}` with `$row` already runs a query per row (24 copies at most),
  and a converting step (`goal X | items`) is a correlated read the model defines.

### 9.6 Nesting, precedence, and what follows a group

- **A member is a whole query that answers a slice**: a start (or a group) and narrowing steps. A converting step or
  an `as` inside a member is an error ("a group's member is a slice: end it before items").
- **`|` binds within a member.** A `|` after the closing bracket applies to the union. `(A ⏎ B | n) | m` is
  `union(A, B | n) | m`.
- **Groups nest**: a member may be a group. `(A ⏎ (B ⏎ C))` is `(A ⏎ B ⏎ C)` (L5).
- **A group is a start, an argument** of `in (…)`, `drop (…)`, `goal in (…)` or `loops through (…)`, **or a step
  after a pipe** (9.7), where it is a union of what the input narrows to.
- **One time.** A time step inside a member is an error. The group is read over the outer window.
- **The lens** of the result opens a system that any member opened. The **focus** is the members' shared focus, else
  none. The **start** for `$system`-relative readings (`from`) is none, as for `all`.
- **Invariant 8.** A group is one system. Its drawing is one diagram, with stubs where a kept part's neighbour is in
  no member. Parts the group leaves unconnected are drawn apart by graph analysis, never as two diagrams side by side.

### 9.7 Groups after a pipe: OR filters (decided, D9)

A group may also follow a pipe. **A group is a union of slices everywhere**, and what comes before a group after a
pipe is distributed to each member:

```
x | (a ⏎ b)  =  (x | a ⏎ x | b)
```

```
all | goals | (stuck ⏎ correcting) | as control                  # proposed: = goals stuck, correcting
all | blocks | (ai ⏎ failing) | show name, rung | as table         # proposed: AI blocks, or failing ones: an OR the words cannot say
(
  tasks
  goals
) | (
  goal tasks-running-held
  stocks
) | as dynamics                                                  # proposed: both groups are unions of slices
```

The rules:

- **Every member returns a slice.** A member is steps only, with no start: the input before the bracket is its start.
  Its steps are narrowing (or the walking steps, `around`, `connecting`, `path`).
- **Mixed members are an error.** `x | (goals ⏎ as control)` mixes a slice and a rendering. `check` says: "a group is
  a union of slices; for several renderings write as (…)".
- **A group of conversions is an error.** `x | (items ⏎ runs)` would be rows of different kinds and columns, which
  no union can join. `check` says: "a group's members are slices; to see items and runs together, write
  as (items | table ⏎ runs | table) on the Query page, or a dashboard".
- **No time step inside a member.** `(as of yesterday ⏎ as of today)` is a comparison, not a union: `against` (9.9).
- **A widening member makes the group widening.** A group whose members only narrow is itself a narrowing step, since
  each `x | a` lies inside `x`. A member holding `with` makes the group a widening step. The guard (6.1) counts it,
  and the answer line says so.
- **The parser tells the two kinds of group apart by position.** At the start, members begin with a start (a system,
  `all`, a variable, or a group). After a pipe, members begin with a step. So `goals` after a pipe is the noun, even
  in a model with a system named `goals`.

A group after a pipe whose members are each an intersection with a fixed set is itself an intersection with the union
of those sets, so it commutes (L3) and distributes (L7) like any such step. That is the law L9 (8.1).

### 9.8 `as (…)`: several renderings of one slice (decided, D10)

Several renderings side by side is not a union. A union is commutative and idempotent: `(as control ⏎ as control)`
would collapse to one drawing. Side by side keeps both, in order, which is a tuple. Languages keep the two apart:
SQL's UNION and Cypher's UNION need one column set, and GROUPING SETS pads its groupings into one relation. Kusto
has a separate operator, `fork`, that returns several tables. So it is spelled differently, inside `as`:

```
all | goal tasks-running-held | as (control ⏎ dynamics)                                # proposed
all | goal tasks-running-held | as (control ⏎ items | table ⏎ events | first 20 | log)   # proposed
```

- **The fork is a list of renderings of one slice.** Each member is a rendering: a shape or a kind name, optionally
  after conversions and shaping steps (`items | table`). Members are written without `as`. Its order is kept.
- **The Query page and the panel editor only.** A panel draws one rendering (D6), and `check` refuses `as (…)` in a
  dashboard: "a panel draws one rendering; make a panel each, or a dashboard from $slice". A page of several renderings
  of one thing is a dashboard written from `$slice` (12.6), editable and saved, so the query text does not duplicate
  it.
- **It is answered as one query per member.** `x | as (a ⏎ b)` is asked as `x | as a` and `x | as b`, through the
  engine and its cache, and the page lays them out with the slice view's code (12.2). That needs no new answer shape
  and no envelope of shapes.
- **L10:** member *i* of `x | as (a₁ ⏎ … ⏎ aₙ)` answers what `x | as aᵢ` answers, under the fork's bounds (12.3).

### 9.9 `against`: comparison (decided, D11; a later phase)

"Yesterday against today" and "before and after a model change" are comparisons, not unions. One step does them,
`against`. (`compare` is taken: it is an item's states against its peers.)

```
all | goals | show state | against 1d ago | as table          # proposed, later: rows by id: now, then, changed
all | stocks | against 1d ago | as series                     # proposed, later: the earlier window overlaid, time-shifted
all | goal tasks-running-held | against 1w ago | as control   # proposed, later: one drawing, changes marked
```

- **Its shape follows the `as`.** A table is keyed by id, with each column now and then, and a `changed` column. A
  series lays the earlier window over the current one, shifted. A drawing is one diagram whose added and removed parts
  and changed readings are marked.
- **`against (Q)`** compares two slices at one time. It shares its sets with `overlap` (10.3) and is built after it.
- **Cost:** two reads of the same bounded query, at two times. `as of` (section 11) comes first.

**Built (2026-12-03, `modelquery/against.py`).** `Q | against D ago | as X` is asked as `Q | as X` twice through the
engine, over the page's window and over the window `D` earlier read as it was then (`past`: today's model over the data
as it was, as `as of` reads it). `as table` gives a row an id (or a name), each column now and `C then`, and `change`
(`added`, `removed`, `changed: C, …`, empty for the same); `as series` each series and beside it the earlier one,
time-shifted onto the current window (`NAME (D ago)`, `against: then`); `as dynamics`, `as control`, `as process`
today's drawing with each node marked (`against: {change: added}` or `{change: changed, then: its readings}`), the
parts drawn then and not now under `against.removed`, and a control drawing's loops (`against.loops`: each goal's word
and r, y, e, u now and then). Another `as`, no `as`, or a second `against` is refused. **Not built:** `against (Q)`, two
slices at one time, which waits for `overlap`'s count table (the analyser says so). Today's limit: items are listed as
they are now (the item index keeps no past), so a table of items compares their columns, not their states then; the
answer says so. The Diagram does not draw the marks yet: they are in the answer for the page to draw.

### 9.10 What it costs in the parser and the evaluator

parse.py's grammar today is `query = start { "|" step }`, and its tokenizer drops all whitespace. The whole grammar
proposed is in 20.1. The work:

- **The tokenizer** keeps a bracket depth and emits a `sep` token for a newline at a group's depth, under 9.2's
  exceptions, and for `;`. About 40 lines. Token positions are unchanged, so every error keeps its place.
- **The parser** gains groups at the start and after a pipe, a query as an argument, `as (…)`, `as of`, and the nouns
  with their qualities: about 160 lines. `Query.start` becomes a value or a list of queries. A step taking a query
  holds a parsed `Query`, and a group after a pipe holds a list of step lists.
- **The type check** of 20.2, run at parse time from the steps alone (as complete.py already works out the kind of
  rows): about 120 lines. It replaces the scattered "follows" errors in answer.py `_expand`.
- **answer.py `evaluate`** answers a group by evaluating each member to a `Selection` and joining them (the union of
  parts, restrictions and opened systems). A group after a pipe evaluates the input once, copies its `Selection` for
  each member, and joins the results. An argument query is evaluated first. About 120 lines.
- **`as (…)`** is expanded into one query per member before it is asked: about 50 lines, the layout being the slice
  view's.
- **complete.py** completes inside brackets, and the nouns' qualities per kind. **The editor's highlighter**
  (`components/query/modelQuery.ts`) learns the brackets and the time words. About 60 and 30 lines.
- **Limits.** `MOST_TEXT` (4,000) and `MOST_STEPS` (40) count the whole text, members included. Groups nest at most 2
  deep, and a fork has at most 8 members.

## 10. Coverage as an algebra over the record

### 10.1 The sets

The cover of a slice (section 4) is a set of data, so the operations on sets apply. For a slice `s`, write
`C(s) = (E, I, R, U)`: its events, items, readings (series) and runs, each a set of ids:

| name | what it is | asked as |
|---|---|---|
| **the cover** | `C(s)` | any converting step on `s`: `s \| events`, `s \| items`, `s \| as series` |
| **the complement** | the data no part of `s` *explains*: `C(s) ∖ explained(s)` | `s \| unexplained` |
| **the overlap** | the data two slices both cover: `C(a) ∩ C(b)` | `(a ⏎ b) \| shared`, `(a ⏎ b) \| overlap` |
| **a share** | `\|C(a) ∩ C(b)\| ÷ \|C(a) ∪ C(b)\|` per kind of data (Jaccard) | `(a ⏎ b) \| overlap` |

Materializations explain events (they fold them), and the sensors on stocks, flows and auxiliaries explain series. That is
why the complement is not `s | drop materializations`: dropping the materialization parts leaves the blocks, whose cover still
holds the events they recorded (4.2).

### 10.2 The complement: `unexplained`, the named special case

```
all | unexplained | events | as log                   # proposed: events no materialization takes (invariant 7)
all | unexplained | as series                         # proposed: series no part reads
tasks | unexplained | events | as table               # proposed: what tasks' blocks send that no materialization in tasks takes
```

- **`all | unexplained`** is the residual: the record's `unexplained()` postings, and the free series. Today
  `all | events | where unexplained | as log` gives the event half (9,357 of Story 1's events), but only among
  events whose source is a block. Modelling's goal `events-explained` holds the count of `all | unexplained | events`
  at 0. That count is its stock `unexplained-events`, kept incrementally.
- **`S | unexplained`** for a system is new: what S's own blocks emit that no materialization *in S* takes. When a
  materialization elsewhere takes it, S depends on another system to explain its own data. The coupling below measures
  exactly that.

### 10.3 The overlap: how coupled two systems are

The owner's question, "how interrelated two systems are", has five signs. Each is either a set the cover gives or a
fact of the graph:

| sign | how it is found | from |
|---|---|---|
| their materializations fold the same events | `E(a's materializations) ∩ E(b's materializations)` | the item index: an event folded by two materializations |
| they read the same metrics | `R(a) ∩ R(b)` by series name | the model's selectors: names, no store read |
| a flow between them | a `flow` edge from a part of one to a part of the other | the graph (spec/scope.py already finds what crosses) |
| one uses the other's stocks | an `information` or `signal` edge from b's stock into a (a parent's stock in a child's equation or goal) | the graph: scope.py's "brought in by an edge, ancillary" |
| one explains the other's data | `(a \| unexplained) ∩ C(b's materializations)` | 10.2 |

**`overlap`** converts a group to rows: one row for each pair of members and each sign, with counts and shares.

```
(
  tasks
  modelling
) | overlap | as table                             # proposed
```

| a | b | sign | a's | b's | shared | share | parts |
|---|---|---|---|---|---|---|---|
| tasks | modelling | events folded by both | ... | ... | ... | ... | the pairs of materializations |
| tasks | modelling | series read by both | | | | | the parts reading them |
| tasks | modelling | flows between | | | 2 | | `flow.…` |
| tasks | modelling | stocks used across | | | | | `stock.…` |
| tasks | modelling | explained by the other | | | | | the materializations |

*(The table shows the answer's form. The numbers depend on phase 6 and are left out rather than made up.)*

- **`as graph`** draws the coupling: a node a member, an edge a pair, its width the share of events, each edge's
  rows as its fields. A group of three or more members is a coupling map of those systems.
- **`shared`** narrows instead of converting: the group's data covered by more than one member, and the parts that
  cover it. So `(tasks ⏎ modelling) | shared | events | as log` is the shared events, and `| as dynamics` draws the
  parts through which the two touch.

### 10.4 Coverage and invariant 8

Invariant 8: one control system; disconnected parts are found by graph analysis, never separated by declaration.
The coverage algebra is that analysis, extended from edges to data:

- **No interface is declared.** A system's boundary is a grouping (spec/scope.py computes what crosses it), and
  `overlap` reads it the same way. A system with no shared events, no shared series and no edges to the rest is
  disconnected by the record. That is a finding to show, drawn apart as today, not a boundary the owner wrote.
- **Overlap is never used to split.** A high share is shown as coupling, a low one as independence. Neither changes
  the model. A proposal to move a part between systems is a proposal for the owner, like any other.
- **The complement is evidence** (invariant 7). `unexplained` is shown, never filtered away by default.

### 10.5 What it costs

- **Series and graph signs** are computed from names and edges: milliseconds, the model's size.
- **Events folded by two materializations** cannot be counted by joining two materializations' `item_events` at query time,
  because that grows with the record. The item index already notes an item "seen by several materializations". The
  proposal is a small count table, kept as events fold, `(materialization a, materialization b, minute) → shared events`. Its
  cost per event is the number of materializations that take it, squared, usually 1. `overlap` then reads counts in the
  window. The shared events themselves (`shared | events`) are read a page at a time, the newest first, through the
  index.
- **`S | unexplained`** for a system reads the unexplained postings by the system's block sources, through the same
  index as `all | unexplained`.

## 11. Time as a step

Today the window is the page's (the header's, or a brush). It reaches a query as the request's `since`, `until` and
`past`, never in its text. So a panel cannot say "since the start" on a page whose window is an hour.

Three narrowing steps on the slice's time are proposed:

| step | means |
|---|---|
| `during 1h`, `during $window` | the last hour, or the page's window |
| `since start`, `since 2026-12-01`, `between T1 and T2` | from the record's first event, or from a date |
| `as of 2026-12-02T09:00` | read as it was at that moment: the window ending then, the snapshot of then |

```
all | goal tasks-running-held | during 6h | show r, y | as series             # proposed
all | materialization task | since start | states                                  # proposed
all | as of 2026-12-02T09:00 | goals | show state                             # proposed
```

**The rules:**

- A query with no time step has the page's window, as today.
- The first time step a query writes replaces the page's window, because the query states its own time as it states
  its own start.
- Each later time step narrows that window. A window reaching outside the earlier one is clipped, never grown, so L1
  holds.
- A time step comes before any converting step, and never inside a group's member (9.6).

**`as of` beside `as`** (decision D7). `as` is followed by a shape, a kind, or `of`, and `of` is neither, so the
parser reads `as of TIME` as a time step and `as SHAPE` as the final step after one word of lookahead
(`parse.py`'s `as` branch: `of` is checked before the shapes; `of` is reserved as a shape or kind name). "`as`
comes last" applies to `as SHAPE` only, so `all | as of 2026-12-02 | goals | as table` is valid. In the guide,
`as of` is listed with the time steps (`during`, `since`, `between`), never with the shapes, and the editor colours
it as a time word and completes a time after it. An error after `as of` says "a time goes here", and one after `as`
lists the shapes and `of`.

**What `as of` can mean today.** The snapshot can be read at a past moment (`Asker` with `past`). The model, though,
is today's: its structure at that moment is not kept in a form the query can read. So `as of` answers *today's model
over the data as it was*, and every such answer says so.

## 12. No `as`: the whole slice, rendered and bounded

### 12.1 What it means

The owner (decision D8, section 19): "when someone queries a slice alone with no `as` at the end, it should show all
of the available things, which would be awful and expensive, so we need to limit each one somehow in the query page
... We expect people to filter it down to a particular data shape or rendering type, but it's a convenience instead
of a requirement. We don't have a default dashboard for it, it's just 'render this entire slice' ... the ideal query
language would let the user iteratively filter down the `all` slice into the part they care most about, with quick
snappy limited data queries and renders."

So a query that ends in a slice and says no `as` is **rendered whole**: every rendering the slice has data for, each
bounded. That happens in two places only, the Query page and the panel editor. There is no page per kind of slice and
no focus table. The same rendering serves `all`, `tasks | goals stuck`, `tasks | goal X` and a group.

### 12.2 One renderer, and `as` restricts what is computed

A slice has one renderer, the **slice view**. It is a fixed list of sections, each one of the Bible's existing
components drawing one rendering of the slice:

| section | the rendering | component | shown when the slice has |
|---|---|---|---|
| Dynamics | `as dynamics` | Diagram | a stock, flow or auxiliary |
| Control | `as control` | Diagram | a goal, or a role (sensor, controller, valve) |
| Process | `as process` | Diagram | a materialization it covers |
| Parts | `as table` of its parts, by kind | Table | any part |
| Items | `materialization P \| items \| as table`, one per materialization it covers | Table | a materialization it covers |
| Readings | `as series` | Time chart | a part with a series |
| Events | `events \| as log` | Log | a block, an item, or events it covers |
| Runs | `runs \| as table` | Table | a block |

**`as X` does not switch renderers.** It restricts which data is computed: only section X is asked, and the other
sections have no data and are not drawn. The slice view with one section is exactly the panel that `as X` draws today.
So:

- **`as` is the cheap path.** One rendering is asked and drawn. It is the form every panel uses (decision D6) and the
  form a quick test ends in.
- **A bare slice is the exploring path.** Every section is asked, each with its own bound, so the reader sees what
  the slice holds before choosing.

**The bare slice is a fixed fork (decided, D10).** A query with no `as` means `Q | as (dynamics ⏎ control ⏎ process
⏎ table ⏎ items | table ⏎ series ⏎ events | log ⏎ runs | table)` (9.8), the eight sections above, run under the
**exploring bounds** of 12.3. One honest difference from writing that fork by hand: the bounds come from the context.
A section in the bare view is shallower than the same `as X` on its own (50 rows, not 500), and the Items section is
repeated once per materialization the slice covers. `as X` picks one member and drops the rest, which is D8: `as` changes
no rendering, it computes less. `as (a ⏎ b)` picks several, under the same exploring bounds.

**How it is asked.** The bare slice is answered as the list of its sections' queries: `Q | as dynamics`,
`Q | as control`, ... one request each, through the same engine, cache and budget as any query (query/engine.py). It
adds no new endpoint and no new answer shape. A section whose query has no data (a slice with no materialization has no
Process) is left out, as a `quiet` panel is today. Sections are asked in parallel and drawn as each arrives, the
diagrams first (invariant 9). Since each section is an ordinary cached query, narrowing the text and going back asks
nothing twice.

### 12.3 Bounds, and how they are said

Each section has its own limit, said on the page in the counts' own words. Each count comes from a count table or the
graph, never from reading what is not shown (section 14):

| section | its limit in a bare slice | said as | to see more |
|---|---|---|---|
| Dynamics, Control | 120 parts drawn; past that, systems folded to boxes, largest first, until it fits | "120 of 840 parts drawn: 3 systems folded" | `\| system S`, `\| open S`, or `\| as dynamics` (whose own limit is today's) |
| Process | 6 materializations, the most items first | "6 of 25 materializations" | `\| materialization P \| as process` |
| Parts | 50 rows | "first 50 of 170 parts" | a noun: `\| goals`, `\| blocks ai` |
| Items | 6 materializations × 20 items, newest first | "first 20 of 1,240 task items" | `\| materialization task \| items \| where …` |
| Readings | 12 series over the page's window, at the page's points | "12 of 143 series" | `\| stocks`, `\| goal X \| show r, y \| as series` |
| Events | newest 50 | "newest 50 of 18,162 events" | `\| keep block.ecs-feed \| events`, `\| during 1h` |
| Runs | newest 20 | "newest 20 of 3,400 runs" | `\| block B \| runs` |

**Narrowing from there.** Each section's line is followed by the step that would narrow it, written as text the
reader can click to append (`| goals stuck`, `| materialization task | items`). A click edits the query box, so the page
never holds a state the text does not say. The box's completion offers the same steps. Each section's heading appends
its own `| as X`, which keeps that section and drops the rest. The iterative path the owner describes is always one
click or one step: narrow the slice, or pick its rendering.

**These limits are the bare slice's own.** A query that says `as X` keeps today's bounds for that shape (500 rows of
`items`, 500 events a page, a whole drawing). Exploring is cheap because it is shallow, and choosing a rendering is
how a reader asks for depth.

### 12.4 The latency budget

"Quick snappy" made measurable, for each section on its own:

| | budget | today, on Story 1 |
|---|---|---|
| structure (parse, narrow, the graph) | 50 ms | 0 to 1 ms (`as table`) |
| a table section (Parts, Items, Runs) | 200 ms | 0 to 60 ms |
| a diagram section | 500 ms | 12 to 245 ms |
| Readings | 500 ms | 111 ms (`all \| as series`, 143 series) |
| Events | 300 ms | 8 to 15 ms for one feed or `all`; 2.2 s for one goal's (2.3, to be explained) |
| the first section drawn | 300 ms after Run | |
| the whole bare `all` | 1 s | not measured as one |

The budget is held on Story 1 and on a record ten times longer (14.3). A section past its budget is drawn when it
arrives, and one past the request's limit says "busy" while the rest are shown, as each panel says it today. The
budget is a test in phase 7, measured on the parallel sections.

### 12.5 Where it applies, and where it does not

- **The Query page and the panel editor** render a bare slice. These are the only places.
- **A panel requires `as`** (decision D6). `check` refuses a dashboard's model query that ends in a slice with no
  `as`: "a panel draws one rendering: end with as dynamics, as control, as process, or a shape". The panel editor
  shows the bare slice while a panel is being written, and Save needs the `as`, so the preview of a section is what
  the saved panel will draw.
- **A page address is still a designed dashboard.** `/tasks/goals/tasks-running-held` is the goal's page as
  current.json designs it, its panels written from `$slice` (12.6). Addresses remain queries (12.6), but the page an
  address shows is the designed one, not the bare rendering.
- **No address falls back to the bare rendering.** Every address resolves to a page that exists: a default dashboard,
  a materialization's list or item page, a goal's or an agent's page (spec/routes.py), and an address that resolves to
  nothing is an error, as today. The bare rendering is reached from any page by **Open as a query**, which opens the
  Query page with `$slice`'s text. A designed page is what someone decided to show, and the bare rendering is for
  exploring, so the two do not substitute for each other.

### 12.6 Addresses as queries, and `$slice`

Every address is read in a system (spec/routes.py), and every one maps onto the query that is its page's `$slice`:

| address | its `$slice` |
|---|---|
| `/overview`, `/tasks/overview`, `/tasks` | `$system`, `tasks` |
| `/tasks/diagrams` | `tasks` |
| `/tasks/goals` | `tasks \| goals` |
| `/tasks/goals/tasks-running-held` | `tasks \| goal tasks-running-held` |
| `/tasks/agents`, `/tasks/agents/stopper` | `tasks \| blocks`, `tasks \| block stopper` |
| `/tasks/task`, `/tasks/task/ID` | `tasks \| materialization task`, `tasks \| item ID` |
| `/ergostat.inbox/change/KEY` | `all \| item ergostat.inbox/change/KEY` |

The routing rules already make this sound. A goal is addressed under `goals/` only in a scope that contains it, and a
system's view holds exactly the goals it contains (`start_parts`). So `/S/goals/X` always maps to a slice that holds
X. A designed page's panels are written as the steps after it:

```yaml
- name: block diagram
  query: {model: "$slice | as control"}                    # proposed
- name: crossings
  query: {model: "$slice | crossings | as table"}          # proposed: the focus goal's
```

`$slice` is a start bound to the page's query, which is **parsed on its own** and evaluated first. It is never spliced
into the panel's text (select.py `Binding`), so a goal's page serves `tasks | goal X` and `all | goal X | during 1d`
alike. The 19 saved queries that write `all | goal $goal | where kind = goal | …` become `$slice | …`.

### 12.7 Checked against the rules

- **Every page is a dashboard of panel kinds.** The designed pages are unchanged in kind. The slice view is the Query
  page's own drawing of one query: a fixed list of existing components, each asked an ordinary query. It is written
  as configuration (the Query page's sections, each `{query: "$q | as X", panel kind, quiet: true}`, the same for
  every slice), not as React per section. It is not a dashboard chosen by the slice, which the owner ruled out.
- **The Design Bible.** Each section is one shape drawn by one component, and its query makes its data. No shape or
  component is added.
- **Invariant 9.** The diagrams come first, in the order of the table in 12.2.

### 12.8 Dashboards as a fork of the page's slice (an interpretation; owner-approved)

The owner: "maybe a dashboard is one large model query ... the `all` query by itself shows every structure ... it
might be possible to make dashboards with a single model query ... then there could be more specific dashboard layout
rules."

This section adds no syntax. It reads what is already decided:

- an address is a query (12.6);
- a designed page's panels are written from `$slice` (12.6);
- a fork is several renderings of one slice (9.8, D10).

So **a designed dashboard is its address's slice plus a curated fork of named members**, and the bare slice (12.2) is
the automatic fork of everything, bounded. A goal's page (`/tasks/goals/tasks-running-held`, its `$slice` being
`tasks | goal tasks-running-held`), read that way:

```
tasks | goal tasks-running-held | as (
  control                                   # its loop
  show r, y | series                        # its response
  crossings | table                         # when it crossed its bound
  parts | table                             # its loop, part by part
  steps | table                             # where it stops
  runs | table                              # what acted for it
  items | where counted | first 25 | table  # what its stock holds
)
```

Its YAML stays as it is, separate named panels (D16), each `$slice | … | as X`:

```yaml
- name: its loop
  query: {model: "$slice | as control"}
- name: its response
  query: {model: "$slice | show r, y | as series"}
- name: crossings
  query: {model: "$slice | crossings | as table"}
```

The fork is how the page is *understood*, not how it is written. Forks stay off panels (D10). A page is the mixed fork,
plus the two things a query does not say.

**Kept outside the query:**

- **Layout**: where each member goes, its size, the reading order. The query says what and the layout says where,
  as HTML and CSS divide the work.
- **Interaction**: `$row`, the variables one member sets and another reads, the brush.
- **Panels from elsewhere**: a panel about another slice is a union with it, and that is a widening said in its own
  query (`(… ⏎ $slice) | …`), never assumed.

**What it gives:**

- **A check.** A panel whose query does not start from its page's `$slice` (or a group holding it) is either a
  deliberate union, said in the query, or a finding: a page wandering off its topic. `check` names which. Today's 19
  `all | goal $goal | where kind = goal …` queries are the first to read as derived once rewritten as `$slice | …`.
- **The page drafter's workflow**, in three steps: pick the slice (the address), choose the fork's members (from the
  bare view's sections and the slice's focus), then apply the layout rules. That replaces drafting panels one at a time
  from scratch.
- **Layout rules over the members' types**: diagrams first (invariant 9); a table beside the drawing it explains;
  small multiples for comparisons (`against`, a repeat); a limit on how many members a page holds. The rules get their
  own document later. This section only says that they would read the fork, not the YAML's order.

## 13. Panels: named, their kind inferred from the shape

### 13.1 The rule

A panel always has a **name**. Its model query always ends in `as` (decision D6). Its **kind** is left out, and
inferred from that `as`:

```yaml
- name: block diagram
  query:
    model: $slice | as control                    # shape control → the Diagram
- name: goals
  query:
    model: $slice | crossings | as table          # rows → a Table
- name: spend
  query:
    model: $system | costs | show spend | as series   # series → a Time chart
- name: runs
  query:
    model: $slice | runs | show took | as bars    # as bars: a table, drawn by Bars
```

The kind is chosen in this order:

1. **`as` names a kind** where a kind draws one shape plainly. That is already the language (parse.py `PANELS`):
   `as stat`, `as bars`, `as spans`, `as decisions`, `as time-chart`, `as candlestick`, `as xy`, `as frequency`,
   `as transcript`. This is the owner's "final filter that picks the chart type".
2. **Otherwise, the shape's first component** in the Bible's matrix (DESIGN-BIBLE 2.15, `lib/forms.ts`), as the Query
   page's "Drawn by" lists it first: table → Table, series → Time chart, log → Log, document → Document,
   dynamics, control and process → Diagram, graph → Graph, points → XY, distribution → Distribution,
   response → Frequency, pivot → Table, schema → Table.
3. **`kind:` in the YAML**, only where neither says it: a SQL, PromQL or preset query, whose shape is known only when
   it is asked; or a kind that draws a shape the language has no word for (a multi-row table drawn as a Document).

Revision 2 let a panel leave `as table` out for rows. Decision D6 settles it the other way: **a panel's model query
ends in `as`**, whether it ends in rows or a slice. `as` is the one place a query picks its rendering, either the
shape (`as series`) or the kind (`as bars`), the owner's "final filter that picks the chart type". With no `as`, a
query is the bare slice of section 12, which only the Query page and the panel editor draw. `check` says: "a panel
draws one rendering: end with as and a shape or a kind". All 284 model-query panels in the designs already end in
`as`, so this rule changes none of them.

### 13.2 Checked against the Bible and the schema

- **The Bible (section 1, 4.3)** calls a use case "a query + a component + options". That stays true. The component
  is now inferred from the shape, the shape being what decides which components can draw it (2.15). This amends 4.3's
  YAML example (`panel:` was always written), so it is the owner's decision, and the Bible says it beside D9.
- **The schema (spec/dashboards.py).** `PANEL_KEYS` has `panel` and `title`. `KINDS` maps each kind to the keys it
  takes (a diagram's `system`, `controls`, `compact`). The change:
  - `name` is required, and `title` is read as `name` for one release;
  - `panel` is renamed `kind` and is optional, `panel` read as `kind` for one release;
  - for a model query, `check` infers the kind *before* checking the kind's keys, from the query's last `as` or, with
    none, from the kind of rows its steps end in. complete.py already knows that kind of rows from the text alone
    (`GET /api/query/follows`), never from a store, so the inference is a parse, not an ask;
  - a `draw:` option the inferred kind does not take is the error it is today, naming the kind it inferred.
- **`says:`, `repeat:`, rows.** Unchanged. A row's title (`row: "Goal: {goal}"`) is a row's, not a panel's name.

### 13.3 What migrates

The page designs (`designs/*.json`) hold 369 panels. 297 have a title, and 284 ask a model query:

| panels | count | after |
|---|---|---|
| model query, drawn by its shape's first component | 251 | `panel:` dropped |
| a table drawn by Spans, Bars, Stat, Decisions | 11, 3, 2, 2 | `as spans`, `as bars`, `as stat`, `as decisions` |
| a log drawn as a Transcript | 5 | `as transcript` |
| a table drawn by a Document | 10 | `kind: document` (or `as document` where the rows are one) |
| SQL, PromQL, a preset, or a kind with no query | 85 | `kind:` kept |
| no title | 72 | each given a name (most are a page's head panel: its name is what it shows) |

**Saved dashboards** (the owner's YAML, a project's `pages:`, AI-drafted pages) are read by `check`. For one release
it accepts `panel:` and `title:` and suggests the new form. The in-page editor writes the new form when a dashboard is
saved. Nothing is rewritten unasked. The page drafter and the query drafter learn the form from QUERYING.md and their
briefs.

## 14. Evaluation and cost

### 14.1 Laziness

A slice is never materialised. A query is evaluated in two passes:

1. **Structure**, on the model's graph: every narrowing step, every group, every argument query. This is a few hundred
   ids and milliseconds (the measured `as table` answers took 0 to 1 ms). It never reads a store.
2. **Data**, by the first converting step only, from the slice's cover, through the indexes in 4.2, bounded. Nothing
   reads the cover of a part the converting step does not need.

### 14.2 Each panel reads only what it draws, bounded

Today's bounds hold for every slice:

- 500 rows of `items`;
- 50 ids for one-item steps;
- a log: 200 events unless `first` says more, at most 500 a page, 1,000 of a session;
- 200 items through `with`.

The proposals add: 200 values from an `in (…)`, two levels of nesting, and each group member under the same bounds. A
total is read from a count table, never by counting.

### 14.3 Cost must not grow with the record

The owner's ergostats slow down after ten hours on a long record, and that is a bug. Every cover in 4.2 is an indexed
read by a key the model gives (a source, an item, a materialization and state, a metric name) and by time. Four places need
watching:

- **`all | events` since the start**: the newest page first, the total from `event_counts`, never a count of the
  record.
- **A goal's events** now include its stock's items' events. The item set is bounded first (500), then each item's
  events are read through `item_events`.
- **`overlap` on events**: counts from the pair table kept as events fold (10.5), never a join at query time.
- **The 2.2 s measured for `goal tasks-running-held | events`** (32 events), against 8 ms for one feed, is a cost the
  slice would inherit. It should be explained before phase 2. A guess, not measured: the `startswith` in the events
  query that `rows.events` writes for a block.

A benchmark goes with phase 2: the same twenty queries on Story 1 and on a record ten times longer.

### 14.4 For the YAML: incremental readers and past moments

A model query in the YAML (section 15) is read by the engine every step, for as long as it runs. It is **compiled to
an incremental reader**, a number the engine already keeps as events fold:

| the query | compiles to |
|---|---|
| `all \| keep stock.X \| show level` | X's sensor's series |
| `all \| materialization P \| states \| where state = S \| show items now` | the count per state (`P_items{state=S}`) |
| `all \| materialization P \| items \| where state = S \| count` *(proposed `count`)* | the same count |
| `all \| materialization P \| items \| show took \| p90` *(proposed)* | the item index's `stays` buckets |
| `all \| unexplained \| events \| count` *(proposed)* | the unexplained tally modelling keeps |

`check` refuses a query it cannot compile, and says why. The judge, replay and simulation need the same queries
*as of* a past moment (section 11), and an incremental reader that keeps its history answers that directly.

## 15. Model queries in the YAML, later

1. **Auxiliaries, and goals over items.** An auxiliary's `query: {model: …}` answering one number. A goal on an
   auxiliary works today, so a goal over items follows:

   ```yaml
   auxiliaries:
     tasks-running-long:                                   # proposed
       query: {model: "all | materialization task | items | where state = running and took > 1h | count"}
   goals:
     few-long-running:
       auxiliary: tasks-running-long
       hold: "<= 5"
   ```
2. **Later, `takes: where:` and triggers**, written as the `where` of a model query over items.
3. **Never a sensor of the outside world.** A sensor measures the world (invariant 2). A value worked out from the
   model's own data is an auxiliary, and `check` refuses a sensor whose reading is a model query.

**Prerequisites:**

- the language stable (phases 1 to 4 done, no rename pending);
- the incremental compiler (14.4);
- `as of` (section 11);
- converting steps to one number (`count`, `sum C`, `max C`, `p90 C`), each answering a one-row table (the Bible's
  *stat* profile, so no new shape).

A goal made from a model query on the Query page (numbers/goalfrom.py) stores `stock: NAME`, not the query, so those
goals are unaffected.

## 16. Migration

| today | proposed | saved queries affected |
|---|---|---|
| `where kind = X …` on parts | nouns and words (7.5) | 142 `where` steps; about 130 rewritten, `where kind = …` kept as an alias |
| `drop where internal` | `drop internal` | 19; the old form an alias |
| `loops` before `as table`, `show`, rows | `feedback` | 2 |
| `loops` before a drawing or a select step | `loops through …` | 0 |
| `first`, `sort` on parts | stay a slice | 0 rely on the conversion |
| `keep A` when A was narrowed away | empty, with a note | 0 |
| `costs` | narrows to the slice | 0 (all start `$system \| costs`) |
| `events` on a slice | the slice's cover | 0: the 3 saved uses select blocks, whose cover is today's |
| `goal $goal \| where kind = goal \| …` | `goal $goal \| …` (the focus), or `$slice \| …` | 19 |
| `panel:`, `title:` | `kind:` (mostly inferred), `name:` | 369 design panels (13.3) |
| `union (Q)` (revision 1, never built) | a group | 0 |

**How.** `spec/dashboards.py` `_model_query` already parses every model query a dashboard holds, and
`tests/test_page_designs.py` checks every design set as a dashboard. Phase 1 extends the parse to the steps' types
(5.3), so `items | as control` is said at load. For one release, each old form is accepted, answered the same, and
named by `check` with its new form. The designs are rewritten in the same commit as each phase, by a script whose diff
is reviewed. Owners' dashboards are rewritten only when saved. No word is given a new meaning in the same release it
is renamed (the owner's rule for `pages: true`, NOTES.md). The old `loops` listing therefore stays a listing until
`feedback` has been out for a release.

## 17. A phased plan

| phase | builds | done when |
|---|---|---|
| 0. Laws first | the generators and the law tests (8.2), against today's language, the known failures marked; `WIDENING` and its guard | the failures are exactly 5.4's list; 50 models run in under 30 s |
| 1. Fit the steps | 5.4 items 1 to 7 and 10; `loops through`, `feedback`; the type check in `check` | L1 to L4 and L8 pass at 200 models; QUERYING.md's every query still runs; the two `loops` listings rewritten |
| 2. Nouns and words | plural nouns, words after them, the singulars `block`, `system`; `drop internal`; the focus | the 142 part `where`s rewritten with the same answers on Story 1 (each pair compared); the 16 `scope = $system` resolved (7.6) |
| 3. Coverage explicit | `Selection` grows a restriction and a time (3.1); one `cover(part, kind)` per row of 4.2; `unexplained` | data laws pass on counted events, items, series; the benchmark holds on a ten-times record; the 2.2 s explained |
| 4. Time | `during`, `since start`, `between`, `as of` | a panel with `since start` on a 1 h page reads since the start; L1 holds for time |
| 5. Groups | groups at the start and after a pipe, `in (…)`, `drop (…)`, `goal X, Y`, `goal in (…)` (9.1 to 9.7); the type check of 20.2 | L5 to L7 and L9 pass; the mixed, conversion and time-in-member errors said as 9.7 writes them; the owner's sub-query example runs on Story 1; every old query parses to the same tree |
| 6. The coverage algebra | `overlap`, `shared`, `S \| unexplained`; the materialization-pair count table | on a generated model with two materializations built to share a known number of events, `overlap` says that number; its time does not grow with the record |
| 7. Pages and panels | the bare slice view on the Query page and in the panel editor (12.2 to 12.4), as the fixed fork; `as (…)` (9.8); `$slice` for designed pages; Open as a query; named panels with kinds inferred from their `as`; `check` requiring `as` in a panel | the latency budget of 12.4 holds for bare `all` on Story 1 and on a ten-times record; every section's line says its count and narrowing step; L10 holds; `check` refuses `as (…)` in a panel; every address in `tests/fixtures/route_cases.json` has a `$slice`; the 369 design panels migrated and drawn the same (screenshots at 1280, light and dark) |
| 8. The YAML | `count` and its kin; the incremental compiler; auxiliaries from model queries, then goals over items | `check` refuses what it cannot compile, with why; an auxiliary's value equals the panel answer of the same query over a replay |
| 9. `against` | comparison of a slice with itself at another time, then with another slice (9.9) | a table, a series and a drawing each say what changed, on Story 1 at two moments built to differ by a known set |
| 10. Dashboards as forks | the check that each panel derives from its page's `$slice` (or says its union); the page drafter drafting a slice and a fork; the layout rules over the members' types, from their own document (12.8) | `check` names every design panel that is not derived from its page's slice, and each is rewritten or kept as a said union; a drafted page's panels all derive from its slice |

Phases 0 to 3 change no page's look and can land on main one at a time. Phase 7 changes how the owner gets around,
so its Query-page layout is drawn as a text mockup for the owner's approval first (CLAUDE.md, *Designing a page*).
Phase 10 comes after the bare slice and named panels (phase 7), since it reads pages written from `$slice`.

## 18. Open questions for the owner

None. The owner answered every question (2026-12-03), taking the recommendations; each is recorded in section 19
(D12 to D17 are the last six). New questions found while building go here.

## 19. Decided (owner, 2026-12-03)

The owner's answers to revision 1's questions (D1 to D8, numbered as that list was), and to the review of groups
after a pipe (D9 to D11), then the last six (D12 to D17), and the aggregates and the remaining gaps (D18 to D25, 2026-12-04, section 21), with where each now lives:

| | question | the owner | decided | where |
|---|---|---|---|---|
| D1 | the word for the value | "slice is good" | the slice is the one type | 3 |
| D2 | `feedback` for listing feedback loops, `loops` freed | "sure, yes to the loops question" | as recommended: the listing is `feedback`; the `loops` widening becomes the narrowing `loops through` (6.2), with the one-release alias | 5.4, 6.2, 16 |
| D3 | a goal's events include its stock's items' events | "include projection generated events yes" | yes; `where via = block` keeps the blocks' own | 4.3 |
| D4 | how a union is written | "I addressed the union question differently" | the group in brackets (round 2): members one a line, or `;` on one line; commas stay inside steps ("commas or something, or infer the separation with newlines") | 9 |
| D5 | a `system NAME` step | "sure to system NAME" | yes: `system S` is everything in S and inside it, today's `where in S` | 7.2 |
| D6 | a panel's model query requires `as` | "yes to the panel requiring `as`" | yes; the kind is inferred from the `as`; `check` refuses a panel's query without it | 12.5, 13 |
| D7 | `as of` (today's model over the data as it was) | "`as of` is nice, so yes. It kind of conflicts with `as` but I do like it a lot." | kept; `of` is reserved, so `as of TIME` and `as SHAPE` are told apart by one word; listed with the time steps | 11 |
| D8 | the slice page (a default dashboard for a slice) | "We don't have a default dashboard for it, it's just 'render this entire slice'" | **changed the design**: no `as` renders every rendering the slice has data for, bounded, on the Query page and in the panel editor only; `as X` restricts what is computed; designed pages stay designed | 12 |
| D9 | groups after a pipe (the owner's `( tasks ⏎ goals ) \| ( as control ⏎ as dynamics )`) | "liked your review" | a group is a union of slices everywhere; members distributed, `x \| (a ⏎ b) = (x \| a ⏎ x \| b)`, giving OR filters; every member a slice; mixed members and groups of conversions are errors pointing to `as (…)` or a dashboard; no time step in a member; a widening member makes the group widening, counted by the guard; law L9 | 9.7, 8.1 |
| D10 | several renderings of one slice | (the same) | `as (control ⏎ dynamics)`, the fork, on the Query page and in the panel editor only; panels stay single (D6); the bare slice is the fixed fork under exploring bounds; law L10 | 9.8, 12.2 |
| D11 | comparing a slice with itself at another time | (the same) | `against`, a later phase (9); `compare` stays the item step it is | 9.9 |
| D12 | words after the noun, or a step a word | "take the recommendations" | words after the noun: `goals stuck`, `blocks ai failing` | 7.3 |
| D13 | `where kind = …` as an alias | (the same) | an alias for good, answered the same; `check` suggests the noun | 7.4 |
| D14 | what `block B` gives | (the same) | the block and the roles it fills, not the loops of the goals it acts for | 7.2 |
| D15 | `overlap`'s signs | (the same) | the five signs of 10.3; the events sign waits for the materialization-pair count table, never a sample | 10.3, 10.5 |
| D16 | panels' keys | (the same) | `name:` required and `kind:` optional, inferred from the `as`; `title:` and `panel:` read for one release; the Bible's 4.3 amended | 13 |
| D17 | the bare slice's limits and budget | (the same) | as 12.3 and 12.4 (50 rows, 20 items in each of 6 materializations, 12 series, 50 events, 20 runs, 120 drawn parts; 1 s for bare `all`), tuned later from `ergostat.ask` | 12.3, 12.4 |
| D18 | aggregations (owner, 2026-12-04: "maybe you can spec it out and do it, I don't care") | (approved with the spec) | `count`, `rate`, `sum`, `mean`, `min`, `max`, `p50`, `p90`, joined by commas, `by` columns and `time [D]`: converting steps, Rows or Slice → Rows(aggregate); pushed down to the item index, the materializations' count table and the transitions index; otherwise over the rows read, a cut said | 21.2 |
| D19 | a literal row | (the same) | `say C = V, …`: one row from a slice (none when it is empty), each row re-said from rows; values a word, a text with `{$var}`, `{$var or words}`, `{column}`, `count (Q)`, `(Q)` | 21.3 |
| D20 | a test of absence | (the same) | `has` and `lacks`, parts or `(Q)`: the slice whole or nothing; `WALKING` | 21.4 |
| D21 | each move as a row | (the same) | `moved`: a slice's moves in the window, or items' whole history; `moves` keeps its meaning | 21.5 |
| D22 | rows over time | (the same) | `as series` of any rows with a time and numbers | 21.6 |
| D23 | a key inside a field | (the same) | a column path after `items` (`show review.round`); a key named by another field not built | 21.7, 21.9 |
| D24 | the `id pattern` reading | (the same) | the id as routes write it, declared or by key | 21.8 |
| D25 | the engine's three limits | (the same) | `via` only when named; a union of rows of one kind; `$slice` bound in sub-queries, members and `say` | 21.10 |

### 19.1 Proposed, for the owner: the corpus's five conflicts (2026-12-03)

The corpus (tests/model_algebra) asks two things of five queries that cannot both hold. Each is listed in
tests/model_algebra/known.py, and the engine is unchanged for them until the owner decides. Each is written here as a
proposed decision, numbered after D17, with a recommendation.

- **P18. The old `loops` before a drawing (known.py `ALGEBRA_LAWS`, L1 and L2).** It is kept for one release as the
  alias of migrate.py's rewrite, `start | loops through (Q)`: every loop through the parts, read from the start, which
  widens (6.2). The laws read it as a narrowing step, so L1 and L2 fail for it. *Recommended:* keep the alias for its
  one release (the owner's rule: no word takes a new meaning in the release it is renamed), list it in `WIDENING` as
  "the old loops before a drawing", so the guard counts it and the analyser warns "widened by loops (the old form of
  loops through)" where the query is written; take it out of the laws by that list, not by known.py. After the
  release, `loops` before a drawing is an error naming `loops through (…)`, and `loops` as a listing waits one more
  release for `feedback` (16). No saved query uses the widening form (16), so nothing a page draws changes.
- **P19. The focus for a table of its own row (known.py `ALGEBRA_NEW`).** `all | materialization P | show name, title | as
  table` is P's submodel (about 20 parts), while the case expects P's one row, as `where kind = materialization and name =
  P` gave. *Recommended:* a singular selects its submodel (7.2), and only a one-row rendering (`as document`), a
  reading (`as series`) or a step that reads only the focus hands it the focus (16); `as table` stays the submodel's
  parts, so the case is changed to expect the submodel, and one row is written `materialization P | as document` or
  `materializations | where name = P | as table`. migrate.py keeps leaving the 5 saved tables in their old words (D13
  keeps that form an alias for good), so no page changes. Making `as table` a focus rendering would make `goal X | as
  table` one row instead of the loop the Goals page lists, which 12.8's `parts | table` member relies on.
- **P20. `chirp | keep where kind = stock` (known.py `ALGEBRA_GOLDENS`).** A parse error in today's grammar and in
  20.1 (`keep` names parts), while the golden's verdict expects the bare slice. *Recommended:* the golden is wrong:
  a query that cannot be read is never the bare slice. Keep the error and make it say the fix ("keep names parts
  (stock.NAME); to keep a kind, write | stocks"), and change the golden's verdict to that error.
- **P21. `all | fold tasks | as dynamics` (known.py `ALGEBRA_GOLDENS`).** Since 5.4 item 9, `all` is opened in all
  three views, so folding `tasks` leaves `modelling` open; the verdict reads `fold` as a narrowing and expects the old
  drawing, with `modelling` folded. *Recommended:* `fold` is a lens (5.3, 20.2), not a narrowing: it changes how the
  slice is drawn, never what it holds, so the laws do not apply to it. Keep 5.4 item 9 (one meaning of `all` in every
  view) and change the verdict to the drawing with `tasks` folded and `modelling` open; a page that wants modelling
  folded says `fold modelling` (the Diagrams page's own default already writes its folds out).
- **P22. `all | where kind = block and name = triage | show agreement share | as series` (known.py
  `ALGEBRA_GOLDENS`).** Rewritten to the singular `block triage`, a name the model does not have is an error (5.4 item
  3: the model is the symbol table, analyse.py), while the old `where` answered empty. *Recommended:* keep the error
  for a singular, the one place a name is a reference, and keep `where name = …` a filter that may answer empty;
  change the verdict to the error, and have migrate.py, when it is given the model (`check --migrate-queries` on an
  owner's project), leave a `where kind = X and name = V` whose V the model does not have, said as "left: the model
  has no X V", so a saved panel that answers empty today is not turned into one that errors.

## 20. Ready to build

**Built in place, not from scratch (2026-12-03, phases 1, 2 and 5, with the type check, groups and the fork).** The
engine is today's `ergostat/modelquery`, grown: `parse.py` reads 20.1's grammar (and holds `WIDENING`, `FIXED`,
`WALKING` and `ALGEBRA = 4`), `analyse.py` is the one analyser (the model its symbol table, diagnostics with a
severity) that `check`, the editor's `problem` and `answer` all ask, `algebra.py` holds the new steps (nouns and their
words, the singulars, `loops through`, `in (…)`, `drop (…)`, groups at the start and after a pipe with `via`, time,
`unexplained`, `overlap` and `shared` through `coupling.py`), and `answer.py`'s `evaluate` runs them beside the old
ones over a `Selection` grown into the slice (`restriction`, `windowed`, `focus`, `members`). Why not from scratch:
the conversions (rows.py, node.py, associations.py, about 5,000 lines) are where the answers are, every caller (the
Query page, `GET /api/query`, the 369 design panels, the drafter, goalfrom) and the 400 goldens depend on them answering
as they do, and the algebra changes what a step *selects* far more than what a conversion *reads*. A new engine would
have had to call those conversions through the same `Selection` anyway, so it would have been this refactor with a
second copy of the grammar beside it. `answer(..., bare=True)` is the bare slice (12); every current caller leaves it
off until the Query page draws it, and the corpus asks through `ergostat.modelquery.answer:algebra`.

What an implementer needs, and whether this doc gives it:

| needed | where | state |
|---|---|---|
| the formal grammar | 20.1 | **here** |
| the type rules, step by step | 20.2 | **here** |
| the laws and their tests | 8 | here |
| what each part covers, cell by cell | 4.2 | here in words; **next**: the exact SQL, PromQL and event query per cell, written as `cover(part, kind)` returns them |
| the `Slice` structure | 3.1 | here in fields; **next**: as code, grown from `Selection` (select.py), with the union of two |
| the bare view's sections, bounds and budget | 12.2 to 12.4 | here; the layout as a text mockup, waiting for the owner: [story 11](../stories/11-the-whole-slice-on-the-query-page.md) (and 12.8's dashboard building: [story 12](../stories/12-building-a-dashboard-on-the-query-page.md)) |
| the error messages | 9.6 to 9.8, 12.5, 13.1 | the new ones here; **next**: one list, each with its place, in QUERYING.md's section 5 style |
| the migration rewrites | 7.5, 13.3, 16 | counted here; **next**: the rewrite script's rules, one per row, each with a before and after test |
| the materialization-pair count table | 10.5 | **next**: its schema in the item index (`spec/itemindex.py`) and its fold |
| the incremental compiler's forms | 14.4 | the forms here; **next**, with phase 8 |
| the open questions | 18 | none: all decided (19) |

### 20.1 The grammar

Lexical rules are as today (parse.py `tokens`): words, quoted text, `$` variables, the symbols `| , ( ) = ~ - < > !=
<= >=`, `#` comments. Two are added:

- **SEP**, a member separator: `;`, or a newline at a group's own bracket depth, except when the next line begins with
  `|` or `)`, the line ends with `|`, `,` or `(`, or the line is blank or a comment (9.2). Outside a group, a newline
  is a space.
- **Times** are words: a duration (`30s`, `5m`, `1h`, `1d`, `1w`) or an ISO date or moment (`2026-12-02`,
  `2026-12-02T09:00`). `_WORD` already holds `-` and `:`.

```
query      = source { "|" step } ;
source     = start | "(" query { SEP query } ")" ;               (* a union of slices; members begin with a start *)
start      = "all" | system | variable ;

step       = nouns | singular | select | narrow | time | data | expand | shape | lens | group | render ;
group      = "(" steps { SEP steps } ")" ;                       (* after a pipe: a union; members begin with a step *)
steps      = step { "|" step } ;

nouns      = NOUN { "," NOUN } { quality } ;
NOUN       = "goals" | "blocks" | "stocks" | "flows" | "sensors" | "valves" | "controllers" | "auxiliaries"
           | "parameters" | "materializations" | "systems" | "budgets" | "daemons" ;
quality    = [ "not" ] word { "," word } | "in" system ;          (* a value of one property, or a yes-or-no reading *)

singular   = ( "goal" | "materialization" | "block" | "item" | "loop" | "budget" | "system" ) ( names | "in" sub ) ;
select     = "keep" parts
           | "connecting" parts [ along ]
           | "path" part "to" part [ along ]
           | "around" part [ "within" int ] [ along ]
           | "about" name
           | "loops" "through" ( parts | sub ) ;
narrow     = "where" cond
           | "drop" ( "where" cond | sub | quality { quality } | nouns )   (* drop edges: a lens *)
           | "in" sub
           | "first" int
           | "sort" order ;
time       = "during" ( duration | variable )
           | "since" ( "start" | moment )
           | "between" moment "and" moment
           | "as" "of" moment ;                                   (* "of" is reserved: 20.1, below *)
data       = "unexplained" | "shared" ;
expand     = EXPAND                                               (* parse.py's list, "loops" replaced by "feedback" *)
           | "follow" name | "with" names | "field" path
           | "overlap"
           | "against" ( duration "ago" | sub )
           | count ;
count      = "count" | ( "sum" | "max" | "min" | "mean" | "p50" | "p90" ) column ;
shape      = "where" cond | "show" columns | "sort" order | "first" int ;
lens       = "fold" systems | "open" systems | "drop" "edges" kinds ;
render     = "as" ( SHAPE | KIND | "(" rendering { SEP rendering } ")" ) ;
rendering  = { step "|" } ( SHAPE | KIND ) ;                      (* a fork member: no "as" *)

sub        = "(" query ")" ;
SHAPE      = "series" | "table" | "pivot" | "distribution" | "graph" | "dynamics" | "control" | "process"
           | "schema" | "log" | "document" | "points" | "response" ;
KIND       = "stat" | "bars" | "spans" | "decisions" | "time-chart" | "candlestick" | "xy" | "frequency" | "transcript" ;
names      = name { "," name } ;   parts = part { "," part } ;   part = nodekind "." name | variable ;
along      = "along" kinds ;   kinds = edgekind { "," edgekind } ;   systems = "all" | names ;
cond, order, columns, column, path, name, system, word, int, duration, moment, variable: as today (parse.py).
```

**Telling forms apart, at one token's lookahead:**

- `as of` is a time step and `as SHAPE` a rendering, by the word after `as`. `of` is reserved and may not name a
  shape or a kind. "`as` comes last" applies to `render` only.
- `(` after `|` is a group, and `(` after `in`, `drop`, `through` or a singular's `in` is a sub-query. `(` inside a
  `cond` is a condition's bracket, as today.
- `in` after a noun's qualities is `in system`. `in` after a singular takes a sub-query. `in` as a step takes a
  sub-query. `in` in a `cond` keeps today's meanings.
- `drop` followed by `where`, `edges` or `(` is the form those words say. Otherwise it is followed by qualities or
  nouns: `drop internal`, `drop goals met`.
- `where`, `sort` and `first` parse the same on a slice and on rows. Their meaning is by type (20.2).

### 20.2 The type rules

Types: **Slice**; **Rows(k)**, rows of kind *k* (`items(P)` for one materialization's items, `items(*)` for several);
**Log**; **Answer(s)**, an answer of shape *s*; **Fork**, a list of Answers. A query's type is its last step's
output. A step whose input type is not one it takes is an error at the step, naming what it follows (as today:
"stays follows items").

| step | takes | gives | conditions |
|---|---|---|---|
| a start, a group at the start | | Slice | each member a Slice; no time step in a member |
| nouns, singular, `select`, `narrow` on a Slice | Slice | Slice | a singular sets the focus |
| a group after a pipe | Slice | Slice | each member, applied to the input, a Slice; widening if any member is |
| `time` | Slice | Slice | before any conversion; the first replaces the page's window, the rest narrow it |
| `unexplained` | Slice | Slice | narrows the data only |
| `shared` | Slice (a group's) | Slice | the input is a union of two or more members |
| `items`, `states`, `moves`, `fields`, `kinds`, `counted` | Slice | Rows(items(P)), Rows(states) ... | `moves`, `fields`, `kinds`: one materialization covered, else an error naming them |
| `readers`, `writers` | Slice, or Rows(items(P)) of at most 50 | Rows(readers), Rows(writers) | |
| `runs`, `sessions`, `made`, `compared` | Slice (its blocks); `sessions` also Rows(items) | Rows(runs) ... | |
| `steps`, `funnel`, `parts`, `decisions`, `crossings`, `alarms`, `proposals` | Slice (its goals; the focus when there is one) | Rows(…) | |
| `feedback`, `definition`, `attention`, `inbox`, `costs` | Slice | Rows(…) | |
| `overlap` | Slice (a group's) | Rows(overlap) | two or more members |
| `against` | Slice or Rows | the same type | its `as` decides the drawing (9.9) |
| `events` | Slice, or Rows(items, runs, sessions, made) | Log | |
| `follow F` | Rows(items(P)) | Rows(items(P′)) | F a relation of P, either way, reaching one materialization |
| `with R` | Rows(items) | Rows(items(*)) | widening; at most 200 added |
| `stays`, `spans`, `compare`, `placed`, `refused`, `numbers`, `buckets`, `field`, `next`, `lineage`, `causes`, `caused`, `neighbours`, `relations`, `associations` | Rows(items(P)) | Rows(…) | the one-item steps: at most 50 ids |
| `count`, `sum C` ... | Rows | Rows(one row) | the *stat* profile |
| `where`, `show`, `sort`, `first` on rows | Rows(k) | Rows(k) | `show` names columns of k |
| `lens` | Slice | Slice | the lens only |
| `as dynamics`, `as control`, `as process` | Slice | Answer | |
| `as SHAPE`, `as KIND` (others) | Rows, Log, or Slice (as its parts' rows) | Answer | the shape's own needs, as today (`document`: one row; `log`: a Log) |
| `as (…)` | Slice | Fork | each member's rendering typed on the Slice; the Query page and the panel editor only |
| no `as` | Slice | Fork (the bare view, 12.2) | the Query page and the panel editor only |
| no `as` | Rows, Log | Answer (table, log, document) | the Query page only; a panel needs `as` (D6) |

**The step lists the laws use** live in parse.py beside the grammar, so the tests read them and never restate them:

- **`WIDENING`** = (`with`), plus a group whose member widens, plus a group at the start (6.1, L8).
- **`FIXED`**, the steps that are an intersection with a fixed set, for L3, L7 and L9: the nouns and qualities, the
  singulars, `keep`, `where`, `drop` (every form but `edges`), `loops through`, `about`, `in (…)`, and a group after a
  pipe whose members are all `FIXED`.
- **`WALKING`**, which satisfy L1 and L2 only: `around`, `connecting`, `path`, `first`.

## 21. Aggregates and the remaining gaps

> **Approved by the owner, 2026-12-04** ("some of those sound like aggregate queries ... maybe you can spec it out and
> do it, I don't care"): specified here, then built. The decisions are D18 to D25 (section 19).

The design sets' conversion to model queries (2026-12-04) left about 54 panels in SQL or a preset, each with a `why:`,
and listed what the language could not yet say. This section takes each in turn. Most were one missing idea: rows
could be selected and converted, never summarised. The rest were a literal row, a test of absence, a move as a row, a
key inside a field, and three limits of the engine.

### 21.1 What was missing, and the step that says it

| # | the gap (as the designs' `why:` said it) | said now by | section |
|---|---|---|---|
| 1 | a literal row of words for a page's head | `say` | 21.3 |
| 2 | a test that a part is absent ("fixer there, drafter not") | `has`, `lacks` | 21.4 |
| 3 | counting rows per time step (runs by outcome, events by kind, arrivals per bucket) | the aggregations: `count … by time` | 21.2 |
| 4 | an item's numeric field over time | `numbers` (it already was: `item $item \| items \| numbers \| as series`), and `as series` of any rows with a time | 21.6 |
| 5 | each move into a state, with its time and from-state | `moved` | 21.5 |
| 6 | a key inside a field as a column; a key whose name another field holds | `show review.round` (a column path); the second: not built (21.9) | 21.7 |
| 7 | a materialization's id pattern as routes write it, for one keyed by its fields | the `id pattern` reading, fixed | 21.8 |
| 8 | counts of parts by kind in one row | `say … stocks = count (stocks)`, or `count by kind` for a row each | 21.3 |
| 9 | a spans lane named by a field | not built (21.9) | 21.9 |
| 10 | a union always adds `via`; a union's member cannot end in a conversion; `$slice` has no value in a sub-query | fixed in the engine | 21.10 |

### 21.2 The aggregations

```
aggregate = measure { "," measure } [ "by" group { "," group } ] ;
measure   = "count" | "rate" [ "per" ( "second" | "minute" | "hour" ) ]
          | ( "sum" | "mean" | "min" | "max" | "p50" | "p90" ) column ;
group     = "time" [ duration | variable ] | column ;
```

**Type.** Rows(k) → Rows(aggregate); Slice → Rows(aggregate), over its parts as rows (their readings: `count by kind`).
An aggregation is a **converting** step (5.2), never a narrowing one: it makes new rows, so the laws L1 to L3 do not
apply to it, and it is in none of `WIDENING`, `FIXED`, `WALKING`.

**Its rows.** A row for each group of the input's rows that share the `by` columns' values (one row when there is no
`by`), its columns the groups in order, then the measures: `count`, `rate`, and `sum C`, `mean C`, `min C`, `max C`,
`p50 C`, `p90 C` named so. A group's value that is none is said `none`. `time` groups by the rows' own time (an
aggregation's `time`, else the first time column the rows carry: a run's `started`, an item's `first`, an event's
`time`, a move's `time`), in buckets of the duration written, else of the window's step (the page's grid), each bucket
named by its start; rows outside the window are left out, and a bucket with no rows is there with a count of 0 (sums
and rates 0; means and percentiles none), so a time chart's bars do not skip. `rate` is `count` over the bucket's
length (the window's, with no `time`), per second unless `per minute` or `per hour` says otherwise, its unit so named.

```query
chirp | blocks | runs | count by time, outcome | as time-chart          # runs started a step, by how they ended
all | materialization task | events | rate per minute by time, kind | as series  # a materialization's events by kind
all | materialization ergostat.inbox | items | count by state | as bars
all | blocks | runs | count, sum cost, p90 took by block | as table
chirp | count by kind | as table                                          # the system's parts, counted by kind
```

**Cost.** Never a scan, always bounded:

- after `items`, the aggregation is asked of the item index itself (`group by` over `item_list`, the fields by their
  index), so it counts every item the `where` steps before it keep, never only the first 500;
- after `events` of a slice that covers materializations, `count` and `rate` by `time` and `kind` read the materializations'
  count table (`materialization_events`: the events each kind of event took, a row a minute), never an event;
- after `moved`, it is asked of the transitions index (`group by` over `transitions`) in the window;
- otherwise it reads the rows the conversion before it read, each conversion bounded as it is (500 runs, 50 events
  ...). When that conversion was cut (it says its total, and read fewer), the answer says so in its notes: "counted
  over the newest 500 of 1,204 runs", never silently.

**Laws** (8.1, new): **A1** `count` answers the input's total (its rows, or what its source counted). **A2** a
partition: the counts of `count by X` add up to `count`. **A3** `count by time` adds up to the input's rows within the
window. **A4** an aggregation never changes the slice: `s | agg | …` reads only what `s` covers.

### 21.3 `say`: a row of words

```
say  = "say" said { "," said } ;
said = column "=" value ;
value = word | number | text | variable | "count" sub | sub ;   (* text may hold {$var}, {$var or words}, {column} *)
```

**Type.** Slice → Rows(said): one row of the columns said, none when the slice holds no part (so `has` and `lacks`
before it decide whether it is said). Rows(k) → Rows(said): each row as the columns said, a `{column}` of it filled in
(Kusto's `project`). A converting step.

**Values.** A word is itself (a number when it reads as one: `level = 2`); a quoted text may name a variable,
`"{$system}: its loops"`, with words for when it has none, `"{$system or every system}: its loops"`, and after rows a
column of the row, `"{title}"` (a text that is one `{column}` alone keeps the column's type: a number stays a number);
a variable is its value. `count (Q)` is how many rows or parts Q answers (its total, as its source counted it), and
`(Q)` the last column of Q's first row (`show C` chooses it; none when Q answers nothing). Q is a query of its own when
it begins with a start, or the input slice's steps when it begins with a step, as a group's member is
(`count (stocks)` counts the input's stocks).

```query
all | say name = Overview, level = 1 | as document
all | say name = "{$system or every system}: its loops", level = 2 | as document
chirp | say name = Diagrams, stocks = count (stocks), flows = count (flows) | as document
all | say name = Inbox, decisions waiting = count (all | materialization ergostat.inbox | items | where state = waiting) | as document
all | item $item | items | say level = 4, what = "{title}", state = "{state}", round = "{review.round}" | as document
```

**Cost.** None of its own: each sub-query is bounded as any query is, and a `count (Q)` asks Q's source for its total
(an item index's count), never its rows.

### 21.4 `has` and `lacks`: is a part there

```
has  = "has" ( parts | sub ) ;     lacks = "lacks" ( parts | sub ) ;
```

**Type.** Slice → Slice, narrowing: the input whole, or nothing. `has P, Q` keeps the input when it holds every part
named, `lacks P, Q` when it holds none of them; `has (Q)` when the query Q (on its own, as `in (Q)` reads it) answers
any part or row, `lacks (Q)` when it answers none. They never grow what they are given (L1) and are idempotent (L2);
with parts they depend on what is left, so they are `WALKING` (20.2); with a sub-query they are an intersection with
everything or nothing, which the input does not change.

```query
all | has block.fixer | lacks block.drafter | say says = "Modelling's drafting is off." | as document
```

**Cost.** A lookup in the model's graph; a sub-query is bounded as any is.

### 21.5 `moved`: each move as a row

**Type.** Slice → Rows(moved): every move in the window of the materializations the slice covers (the focus's when there is
one), newest first, at most 500, its total counted. Rows(items(P)) of at most 50 → Rows(moved): every move each item
made, its whole history, oldest first. A converting step; `moves` stays what it is, a count of each move from one
state to another.

**Columns.** `time`, `item`, `from` (none: it arrived), `to`, `event` (the kind of event that moved it), `materialization`,
`arrived` and `finished` (1 or 0: it arrived, it moved into a finished state, so `sum arrived, sum finished by time`
draws arrivals beside finishes), `title` (the item's title, name, question or summary, as `made` says one).

```query
all | item $item | items | moved | as table
all | materialization ergostat.model-change | moved | where to = accepted | as table
all | materialization task | moved | sum arrived, sum finished by time | as series
```

**Cost.** The transitions index by materialization and time (a slice), or by the items' ids (items); a `where` on `to`,
`from` or `item` right after it, and an aggregation, are asked of the index, never of the 500 rows.

### 21.6 `as series` of rows with a time

`as series` drew parts' readings, a materialization's states, events counted by block, an item's `numbers` and `buckets`,
and costs. It now draws **any rows with a time and a number**: an aggregation by `time` (a line for each measure, and
for each value of its other groups), or rows whose first shown column is a time and whose other shown columns are
numbers (a line a column, each over the rows' own times: `block $agent | sessions | show started, cost | as series`,
each AI session's cost at its start). An item's numeric field over time was already `numbers` (its `why:` was wrong):
`item $item | items | numbers | where field = count | as series`.

### 21.7 A key inside a field, as a column

After `items`, a column may be a path into a JSON field: `show review.round`, `where review.verdict = pass`, `sort
-edit.lines`, and `{review.round}` in `say`. It is read with the item's other fields in one query (SQLite's
`json_extract`, the path bound, each key quoted), never by reading the field's whole value into the answer. `field
PATH` stays what it is, a list or map field's elements as rows of their own.

### 21.8 The `id pattern` reading

A materialization's `id pattern` is now its items' id as routes write it (`task/*`) whether it is declared or made from
its key fields, not only the declared one. `materializations | where name = $materialization | show key fields, id pattern, objects`
is the head a schema's caption reads. Beside it, `key fields` is the key's fields as a list, none when each event's own
item is its key (`key` says that in words, which a caption's key would draw as a field's name).

### 21.9 Not built, and why

- **A key whose name another field holds** (a model change's `drafted`, a map keyed by the materialization's name). Taking
  the text out is easy (`field drafted.*`, each entry as `key` and `value`), but the panels that need it draw a diff
  against the materialization's YAML as it stood, written as a whole `materializations:` document, which `definition` does not
  write (it answers the materialization's own body). Both sides need building together; until then the draft panels stay
  SQL.
- **A spans lane named by a field** (`spans by source`). `spans` reads at most 24 items, a lane each; the one panel
  that wants it draws every `ergostat.unexplained` item's stays in the window, lanes by source, which is an
  aggregation of stays, not spans. It stays SQL until stays can be grouped.
- **A state's lane by who acts in it** (the draft over time: drafter, judge, model-reviewer, you). A mapping the
  model does not hold; it belongs in the materialization's definition (a `lanes:` beside its states), not in the language.
- **Text composed of a count and a list** ("none takes the 41 events ec2-feed, ecs-feed recorded"), a correlated
  sub-query (each session's model changes made while it ran: 9.5 forbids them), and a value made of two fields
  (`coalesce`). Each stays SQL with its `why:`.

### 21.10 Three limits of the engine, fixed

- **`via` only when asked.** A union's rows carry `via` (which member holds each) as a column only when the query
  names it (`show …, via`, `where via = …`, `sort via`); a stat or a document of a union no longer draws a `via` it
  never asked for.
- **A union of rows.** A group at the start whose members each end in a conversion to the same kind of rows (`(all |
  inbox ⏎ $slice | inbox)`) answers those rows, each member's in turn, each row with its `via`. Members of different
  kinds stay an error, naming `as (…)` (9.7). A group after a pipe is still an OR filter of slices (D9).
- **`$slice` everywhere in a query.** The page's slice is bound inside sub-queries (`in ($slice | goals)`), a group's
  members, and `say`'s values, as it is at the start.

### 21.11 Names, checked against the language's

The words follow the steps the language already has: verbs for what makes rows from rows (`show`, `sort`, `first`, now
`say`, `count`, `sum`), plural nouns and past participles for conversions (`made`, `refused`, `compared`, now
`moved`), and short tests that read as English after a pipe (`has`, `lacks`, like `in` and `drop`). `by` is reserved
after a measure, as `of` is after `as` (D7). `count` was already in 20.1's grammar (`count`, `sum C` …, Rows → one
row); 21.2 adds `by`, `rate` and time buckets, and keeps that spelling.

### 21.12 The design sets, converted (2026-12-04)

Of the 54 design panels left in SQL or a preset, **41 are model queries now**, each with its `why:` gone (or cut to
the part that still holds, a union's): every page head (`say`, `count (Q)`, `(Q)`), the "drafting is off" notes and
modelling's loops' repeat (`has`, `lacks`), runs by outcome and events by kind over time (the aggregations), the
schema captions' head (`id pattern`), an item's moves (`moved`), the written marks ("written: {title or a model
change}", `moved` and `say`), an item's count over time (`numbers`), a session's cost and turns (`as series` of rows),
and the two sums a materialization's events come to (a union of two `say` rows). Of the presets, `materialization-events` and
`materialization-arrivals` are model queries, and `materialization-schema`'s head; its rows and `materialization-stays` stay SQL
(each field's spread over the newest 2,000 objects; each state's longest stay), as their `why:` says.

**Left, with why** (13; one, `item-state-timeline`, is a preset that is itself a model query):

| panel | why it stays |
|---|---|
| current, Overview: No materialization yet | a sentence made of a count and a list of the sources that recorded the events (text composed of two aggregates) |
| current, Agent: What it knows | the resident's item is named by the page's agent (`ergostat.resident/NAME`): `item` takes an id as written |
| current, Agent: Its AI sessions | a session's state and model: `sessions` has neither column |
| v1, Agent: Its sessions | each session's model changes made while it ran: a correlated sub-query (9.5) |
| v1, Agent: Its daemon | the daemon's object found by the agent's `daemon` field: a lookup by another item's value |
| v1, Session: its head | the id without its materialization's prefix, the cost in dollars, the block from `role` or `block` (text made of fields) |
| v1, Model change: The draft over time; v2, Goal: What acted on its changes | a state's lane by who acts in it: a mapping the model does not hold (21.9) |
| v1, v4, Model change: The draft; v5, Unexplained: Its draft | a key named by another field, and the materialization's YAML as a whole document (21.9) |
| v3, Goal: each item's journey | a lane by a field over every item's stays (21.9) |
