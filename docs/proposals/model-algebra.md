# Proposal: the model algebra, a query language about one type

> **Status: a proposal for the owner (2026-12-03). Nothing here is built.** It builds on the model query as it is
> ([docs/QUERYING.md](../QUERYING.md), the user guide; [model-query.md](../bible/proposals/model-query.md), the design
> and its history) and on this week's fixes ([control-queries.md](control-queries.md): a narrowing step never grows the
> answer, `loops` widens). Where this page says "today", it means the code in `ergostat/modelquery/` at `bdc68adb8`,
> and every number was measured on Story 1's fixture (`tests/fixtures/story1`, the AWS simulators' example with its
> drafted `task` projection) in a scratch `ERGOSTAT_HOME`. A query marked *proposed* does not run yet.

## Summary

The model query reads well, but it is not yet a language about one thing. A query passes along a set of parts, then
rows of one of thirty kinds, then a shape, and several steps quietly change which of these they hold. This proposal
makes it a language about one type, the way SQL is about tables:

- **The value a query passes along is a *slice*.** A slice is some of the model's structure, the events, items and
  readings that structure covers, and a time window. Choosing structure chooses the data it covers, the way slicing
  an OLAP cube on its dimensions chooses its cells. Here the dimensions are the model.
- **What a part covers is defined exactly, kind by kind** (section 4), as a union over the parts. That one rule makes
  "fewer parts, less data" true by construction, and each kind's cover is read from an index that already exists.
- **Every step has a type** (section 5): it narrows a slice, widens it, converts it to rows (or a series, a log, a
  graph), shapes rows, or views a slice as a drawing. Eleven steps today do not fit; section 5.4 says what to do
  with each.
- **Laws, tested as properties** (section 6): narrowing never grows the answer, narrowing steps commute, views never
  change the selection, and union, intersection and difference behave as sets.
- **No `as` means the slice's page** (section 9): its default dashboard. Every page address is then a query.

| # | decision | section |
|---|---|---|
| 1 | The one type is the slice: structure, the data it covers, a window. `all` is the whole model with all its data. | 3 |
| 2 | Coverage is a union of per-part covers, read from today's indexes, never by scanning the record. | 4 |
| 3 | Queries combine with `union`, `intersect` and `drop (…)`. A sub-query is only an uncorrelated, bounded semi-join, `goal in (…)`. | 7 |
| 4 | With no `as`, a query answers with its slice's page, so `/tasks/goals/tasks-running-held` and `tasks \| goal tasks-running-held` are one thing. | 9 |
| 5 | The residual is a step, `unexplained`, not `drop projections`. Time is a step too (`during`, `since start`, `as of`). | 8, 10 |

## 1. The owner's ideas

This proposal takes up six ideas of the owner's, quoted or in close paraphrase:

1. **A language about one type.** "Our dataset is the model ... we could think of `all` as returning the entire model
   itself including all metrics and events ... the query language is about filtering it down. Then some of the query
   features change the data type ... the chart type is almost unnecessary at that point, we could just add a final
   filter to change the chart type. We might also want to include union rules, which would be like combining
   subsystems. A grammar of modeling systems."
2. **The data is events and metrics with structure over them.** "`all` refers to all of the events and metrics data
   we have including all of the structure around them; `all | projections` refers to the subset of events and metrics
   that have structure, which includes the structures; `all | goals` a subset of events and metrics and structures
   that have goals related to them; `all | goal some-specific-goal` the set of events and metrics and structures
   related to that goal."
3. **No `as` is the whole composition.** "What would a raw query for `all` show ... there is no one format for it, so
   it might return a dynamics diagram, control diagram, process diagram, all of the projection items into their
   tables grouped by projections, every related metric, etc. `all | subsystem asdf | goal some-goal` would show that
   large composition but only in subsystem asdf and only related to some-goal, and `... | as control` would only show
   the control diagram."
4. **Narrowing never grows the answer.** The exceptions are steps that combine or widen on purpose, as JOIN and UNION
   do. "A longer query with more filters should have less content."
5. **Sub-queries.** "If someone wanted to get a control diagram for a set of goals, and that set of goals is dynamic,
   they might want a nested query."
6. **Model queries in the YAML, later.** "A pretty good way to find a value for a particular stock ... shorter and
   easier to understand than a long promql or sql query, and it hides the internals."

## 2. The language today, as the code answers it

### 2.1 What a query passes along today

`modelquery/answer.py` `evaluate` walks the steps left to right over a `State` that holds two things in turn:

| stage | what it holds | where | steps that work on it |
|---|---|---|---|
| a selection | `Selection` (select.py): a set of part ids, plus drawing flags (`folded`, `open_`, `dropped_edges`, `internal`), plus what the steps named (`goals`, `item`, `projections`) | `_select` | the select steps, `where`, `show` |
| rows | `Rows` (rows.py): a `kind` (one of about thirty: `items`, `runs`, `events`, `states` ...), typed columns, the rows | `_expand`, then `_where`, `_show`, `_sort`, `_first` | the expand steps, then the shape steps |
| an answer | one of the Bible's shapes, made by its handler | `as_drawing`, `HANDLERS` | `as` |

The data a selection covers is never part of the selection. It is found again by each expand step, each in its own
way: `items` through the `counts` edge to a projection, `events` through block names used as event sources, `runs`
through blocks, `steps` through goals. So "what `goal X` covers" exists today, but it is spread over thirty code
paths rather than said once.

### 2.2 What `all` is today

`all` selects every node of the model's graph (`start_parts`): 170 parts in Story 1. A system's name (or `$system`)
selects that system's view: its own parts and those an edge brings in, and a `system.C` node for each child. That
is 54 parts for `chirp`, which is seen through to its only child, `tasks`. "S and everything below it" is written
`all | where in S` (55 parts for `tasks`). Many design queries start from `all` and filter by
`scope = $system` (19 of the 262 distinct model queries in the designs, presets and templates), because a system's
start leaves out what is inside its children.

### 2.3 What was measured

Each row was run on Story 1 through `modelquery.answer.answer`, the function `GET /api/query` calls.

| query | answer | what it shows |
|---|---|---|
| `all \| as table` | 170 rows | `all` is every part |
| `all \| as control` | 69 nodes, 6 loop rows | every control loop, every system open (this week's fix) |
| `all \| goal tasks-running-held \| as control` | 11 nodes, 1 row, `layout: row` | the goal's loop alone |
| `all \| goal tasks-running-held \| as table` | 9 parts | the loop's parts |
| `all \| goal model-fits \| goal tasks-running-held \| as control` | nothing drawn | two narrowing steps intersect |
| `all \| goal tasks-running-held \| keep stock.tasks-pending` | **error**: "not among the parts the steps before left" | a narrowing step that empties the slice is an error |
| `all \| keep stock.tasks-pending \| goal tasks-running-held` | 0 rows | the same two steps in the other order: empty, no error |
| `all \| where kind = goal \| first 2 \| as control` | **error**: "as control draws parts: it comes before the rows are expanded" | `first` on parts turns them into rows |
| `all \| sort name \| goal tasks-running-held` | **error**: "goal selects parts ..." | so does `sort`; `show` does not |
| `all \| costs` and `all \| goal tasks-running-held \| costs` | 2 rows each, the same | `costs` ignores the selection |
| `all \| events \| as log` | 18,128 events | the record holds 18,162: the 45 of source `ergostat` and the 6 of the session hook (`claude`) are reached by no part |
| `all \| goal tasks-running-held \| events \| as log` | 32 events, **2.2 s** | the events of its two blocks (`stopper`, the implied `keep-tasks-running-held`); `all \| keep block.ecs-feed \| events` takes 8 ms. Not looked into |
| `all \| projection task \| items \| where state = running \| readers` | **error**: "readers follows one item" | `readers` takes one item only |
| `all \| goal tasks-running-held \| as process` | 10 nodes of `all`'s 16 | the process view picks the projection counting the loop's stock, not the parts |
| `$system \| loops \| as table` against `all \| goal X \| loops \| as control` | rows of feedback loops against a widened drawing | `loops` means two things, chosen by the step after it |

**What surprised me.** Four things, none of them visible from the guide:

- Three steps change the type behind the reader's back: `first` and `sort` turn parts into rows, and `loops`
  either widens or lists, depending on what follows it (`_widens`).
- Narrowing steps do not commute. The same two steps answer empty in one order and fail in the other.
- `all` does not cover all the data. `all | events` reaches only events whose source is a block of the model, and
  `all | sessions` is every session only because of an equality test against the whole graph (`sel.parts ==
  set(g.nodes)`).
- The selection of an item or a projection, and every drawing, go through `web/server.py` (`_subset`, `drawn`).
  The language is answered partly by the web server's code.

## 3. One type: the slice

### 3.1 What a slice is

A slice is a description, not data. It has four fields:

| field | what it is | today's nearest |
|---|---|---|
| **structure** | a set of the model's parts (nodes of graph.py's graph); the edges are those between them | `Selection.parts` |
| **restriction** | the items it is narrowed to: all of them, or a set of item ids (`item X`, a sub-query's items) | `Selection.item`, one only |
| **time** | a window `[since, until]`, and the moment it is read *as of* (now, or a past time) | the request's `since`, `until`, `past` |
| **lens** | how it will be drawn: systems folded or opened, edge kinds left out | `folded`, `open_`, `dropped_edges` |

The **data** of a slice is not stored in it. It is a function of the first three fields:

```
data(slice) = cover(structure) ∩ restriction ∩ time
```

`cover` is defined in section 4. The lens never changes the data, only the drawing.

### 3.2 `all`, a system, `$system`

- **`all`** is every part, every item, all time (the page's window narrows it: section 8), opened. Its data is all
  of the record and all the metrics. Today's 170 parts plus coverage that reaches every event and every series.
- **A system's name** is its view, as today: what it contains (spec/scope.py) and a box for each child. A box is a
  part, `system.C`. What it covers is said in section 4.4.
- **`$system`** is the page's system, or the top level's view at the top. Unchanged.

### 3.3 Why a slice, and not "the parts"

Because the owner's second idea is about data: `all | goals` is "a subset of events and metrics and structures that
have goals related to them." With a slice, `all | where kind = goal | events` answers that directly: the events the
goals cover. Today it is an error, since `events` reads only blocks as sources.

The owner's four phrases, as slices:

| the owner's phrase | the query | what it covers (section 4) |
|---|---|---|
| `all` | `all` | every part, every event, every series |
| `all \| projections` | `all \| where kind = projection` | the projections, every event they fold, their items and their series: the data that has structure |
| `all \| goals` | `all \| where kind = goal` | the goals and what each covers: their own events and r, y, e, u (the loops' other parts come with `loops`, or `goal X, Y`) |
| `all \| goal some-specific-goal` | `all \| goal tasks-running-held` | the goal's loop and everything its parts cover (4.3) |

Note the third row. `where kind = goal` keeps the goal parts alone, and a goal part's own cover is small. The data
"that has goals related to it" is the goals' loops' cover, `all | where kind = goal | loops` (a widening, and it says
so). Whether `all | goals` should mean the second is a question of the word, and the one-type rule does not decide it.

A slice also stays small. A slice is about as big as the model (hundreds of part ids), whatever the size of the
record. It is resolved to data only by a converting step, and then only as much as that step reads (section 11).

### 3.4 The OLAP comparison, and where it stops

Slicing an OLAP cube on its dimensions picks the cells at those coordinates. Here, choosing parts picks the events,
items and readings those parts cover. The comparison stops in two places:

- **The dimensions are a graph, not a set of hierarchies.** `connecting`, `path`, `around` and `loops` walk edges. A
  cube's dicing has nothing like them.
- **Cells are covered by more than one part.** An event can be a block's (its source) and an item's (folded into it)
  at once. Coverage is a union, so a cell is in the slice if any part left covers it. Section 6's laws hold because
  of this.

## 4. Provenance: what each part covers

### 4.1 The rule

The cover of a set of parts is the union of each part's own cover:

```
cover(S) = ⋃ { cover(p) : p ∈ S }
```

It follows that removing parts never adds data (monotone), and that `cover(A ∪ B) = cover(A) ∪ cover(B)`, so the
union of two slices covers exactly the data the two cover (section 7). A rule that looked at the whole set at once
(say, "the events of the blocks that fill a role in a loop that is entirely selected") would lose both properties.
So none is allowed.

### 4.2 Each kind of part

A part covers four kinds of data: **events** (in the record), **items** (folds of events, in the item index),
**readings** (metric series, in VictoriaMetrics) and **runs and sessions** (items of `ergostat.run` and `session`). Each
cell below says what is covered and the index that answers it. Nothing in the table needs a scan of the record.

| part | events | items | readings | runs, sessions |
|---|---|---|---|---|
| `stock` | those folded into its items | the items of the projection that `counts` it, while they are in the states it counts, within the window | its sensors' series | none |
| `flow` | the moves it counts (`transitions` of its projection between its states) | the items that made those moves | its sensor's series; else the rate as `how` says it | none |
| `auxiliary`, `parameter` | none | none | its sensor's series, if any | none |
| `sensor` | its `sensor.*` events (refused, failing) | none | its series (by its part's name; a sensor with `metrics:`, its own series by `ergostat_sensor`) | its runs if it is a `run` sensor |
| `controller` | its decisions (`valve.opened` of its valves) | none | none | none |
| `valve` | its openings (`valve.opened`, by `item`) | none | `ergostat_valve_position{valve=…}` | none |
| `block` | those it recorded (`source` is it or starts `it/`), and those about it (`key` is it); not the events of the items it made (`made \| events` reads those) | the items its runs made (`made`) | `ergostat_run_cost_usd{block=…}`, `ergostat_block_output{block=…}` | its runs; its AI sessions |
| `goal` | its own events (`goal.*` about it: crossings, alarms) | its item in `ergostat.goal` | its r, y, e, u (literal r; y its sensor's series; u its valve's) | none of its own |
| `projection` | the events it folds (its kinds and its remainder) | all its items | `PROJECTION_items`, `PROJECTION_transitions_total` | none |
| `budget` | none | none | the spend of the blocks it covers | none |
| `daemon` | its `daemon.*` events | its item in `ergostat.daemon` | its cpu and memory | none |
| `system.C` (a box) | the cover of everything inside C (4.4) | the same | the same | the same |

**How each is read, bounded.** Events by source are `ev(source, time)` in `eventquery.db`, and by item they are
`events(item, seq)` and the item index's `item_events(rid, seq)`. A projection's events are counted per minute in
`kind_events`. Items are `item_list` by `(projection, state)`, and spans are `item_spans`. A flow's moves are
`transitions`, and `run_links` gives runs by item. Readings are a PromQL selector per part, each named in the model
(rows.py already writes them as `compiled`). Totals come from the count tables (`kind_events`, `event_counts`,
`steps`, `stays`), never from counting rows of the record.

### 4.3 A goal, worked through

`goal tasks-running-held` in Story 1 is 9 parts (`all | goal tasks-running-held | as table`): its stock
`tasks-running`, the stock's flows, its sensor, its controller, its valves, the goal, and the blocks `stopper` and
`keep-tasks-running-held` that fill its roles. Its cover is the union of theirs:

- **its loop's parts:** the 9 above (the structure itself);
- **its stock's items and their events:** the `task` items while in the states `tasks-running` counts, and the
  events folded into them (`goal tasks-running-held | items` reads these today, through the `counts` edge);
- **its sensors' readings:** the series of `tasks-running`'s sensor, and the goal's r, y, e, u;
- **its blocks' runs:** the runs and sessions of `stopper` and `keep-tasks-running-held` (`| runs` reads these
  today: 4 runs).

`all | goal tasks-running-held | events` would then be the union of the stock's items' events, the blocks' events
and the goal's own. Today it is only the blocks' events (the 32 above). That is the main change a reader would see.
Since it reads more, it is bounded as section 11 says.

### 4.4 A box covers what is inside it

A system drawn as one box (`system.C` in a view, or a system `fold`ed) covers everything inside it. So
`$system | events` at the top level counts modelling's events too, as `costs` already counts "a system with
everything inside it". This keeps two promises at once: a parent's view does not draw its child's inside (the owner's
2026-12-01 decision), and a parent's totals still add up. A child's inside parts cannot be chosen through the box:
`open`, `all | where in C`, or starting from `C` reaches them.

### 4.5 What nothing covers

Three kinds of data are covered by no part:

- **events no projection takes**: the record's `unexplained()` postings (eventquery.py), the set modelling's
  `unexplained-events` stock counts;
- **events of a source no block is**: in Story 1, the engine's own (`source: ergostat`, 45) and the session hook's
  (`claude`, 6);
- **series no part reads**: a collector's free series (freemetrics.py), which modelling's structure finder already
  calls "free series".

These are not left out. `all` covers them: `all` is defined as everything, not as the union of its parts' covers.
That is the one place where `cover(all)` is bigger than `⋃ cover(p)`. The difference is the residual
(section 10). After any narrowing step the slice covers only what its parts cover, so the laws hold from the first
step on.

### 4.6 Defined and inferred; events and metrics

- **Invariant 11.** Each datum carries the provenance of the part that covers it: a row of `items` says whether its
  projection was declared or inferred, and a series says whether its flow was. Where two parts cover one datum, it
  is *declared* if either part is. `where inferred` already tests stocks, flows, auxiliaries and parameters. It would
  test the covering part's provenance after a conversion.
- **Invariant 10.** A slice points into both stores and merges neither. Its events and items resolve to the record
  and the item index (SQL, the events language), and its readings to PromQL selectors. A conversion produces one or
  the other, as each expand step does today. Nothing copies a metric into the record or an event into the metrics.

### 4.7 Narrowing the data, not only the structure

`item X` today narrows the structure to the parts the item passed through. Under a slice it also narrows the
**restriction** to `{X}`, so `all | item X | events` is X's events and not every event of the blocks it passed. The
`projection P` step narrows the structure to what P counts. Its items are already restricted by the counts. A `where`
on rows after `items` narrows the rows, not the slice. To carry an item set back into a slice, a sub-query does it
(`item in (…)`, section 7.3).

## 5. Types and step signatures

### 5.1 The types

| type | what it is | made by |
|---|---|---|
| **Slice** | section 3 | a start; every narrowing and widening step |
| **Rows(kind)** | typed rows of one kind (items, runs, events, states, readers ...) | a converting step |
| **Series**, **Log**, **Graph**, **Response**, **Document**, **Pivot**, **Points**, **Distribution**, **Schema** | the Bible's data shapes (DESIGN-BIBLE section 2) | `as` |
| **Drawing** | a dynamics, control or process sub-model (S6, S7, S8) | `as dynamics`, `as control`, `as process` |
| **Page** | the slice's default dashboard (section 9) | no `as`, at the Query page or an address |

The shapes and the Drawing are the Bible's. The Page is a dashboard, so it adds no shape and no component.

### 5.2 Five kinds of step

| kind | signature | promise |
|---|---|---|
| narrowing | Slice → Slice | the result's structure, restriction and time are each within the input's |
| widening | Slice → Slice | grows the slice on purpose, and says so in its name; the result still holds the input |
| converting | Slice → Rows(kind), or Rows(k) → Rows(k′) along a link the model holds | reads only the data the slice covers |
| shaping | Rows → Rows | keeps, orders or names columns of rows it was given; never reads new data |
| viewing | Slice → Drawing, or a lens option on a Slice | never changes the selection |

### 5.3 Every step today, mapped

| step | kind | signature | notes |
|---|---|---|---|
| `connecting`, `path`, `around` | narrowing | Slice → Slice | walk only the parts left |
| `goal NAME` | narrowing | Slice → Slice | ∩ the goal's loop |
| `loop NAME` | narrowing | Slice → Slice | ∩ a feedback loop |
| `item ID` | narrowing | Slice → Slice | ∩ what it passed through; restriction ∩ {ID} (4.7) |
| `projection NAME` | narrowing | Slice → Slice | ∩ what it counts, and itself |
| `budget NAME`, `keep A, B` | narrowing | Slice → Slice | ∩ the parts named |
| `about ENTRY` | narrowing | Slice → Slice | ∩ what the entry names and its goals' loops |
| `where TEST` (on parts) | narrowing | Slice → Slice | |
| `drop where TEST` | narrowing | Slice → Slice | with stubs |
| `loops` (before a drawing or a select step) | widening | Slice → Slice | every loop through the parts, within the start |
| `with REL` | widening | Rows(items) → Rows(items) | adds related items: a widening on rows |
| `follow FIELD` | converting | Rows(items) → Rows(items of another projection) | a join along a declared relation |
| `neighbours` | converting | Rows(items) → Rows(neighbours) | one item's related, upstream and downstream items |
| `items`, `states`, `moves`, `fields`, `kinds`, `counted`, `readers`, `writers`, `associations` | converting | Slice → Rows | from the projections the slice covers |
| `runs`, `sessions`, `made`, `compared` | converting | Slice → Rows | from the blocks |
| `steps`, `funnel`, `parts`, `decisions`, `crossings`, `alarms`, `proposals` | converting | Slice → Rows | from the goals |
| `events` | converting | Slice → Log; Rows(items, runs, sessions, made) → Log | |
| `loops` (otherwise), `definition`, `attention`, `inbox`, `costs` | converting | Slice → Rows | |
| `stays`, `spans`, `fields`, `steps`, `compare`, `placed`, `relations`, `refused`, `numbers`, `buckets`, `next`, `lineage`, `causes`, `caused`, `field PATH`, `assist`, `questions` | converting | Rows(items) → Rows | most take one item |
| `where TEST` (on rows), `show`, `sort`, `first` | shaping | Rows → Rows | `show` also names a slice's readings (next row) |
| `show` (on a slice) | shaping | Slice → Slice with readings named | changes no part; a table or series uses the names |
| `fold`, `open`, `drop edges` | viewing (lens options) | Slice → Slice, lens only | never which parts |
| `as SHAPE` | viewing or converting | Slice or Rows → a shape | the diagrams take a Slice; the rest take Rows (a Slice is first made its parts' rows) |

The widening steps are three: `loops`, `with` and, proposed, `union` (7.2). `follow` and `neighbours` were listed
as widening in control-queries.md. They are joins that convert rows to rows of another kind, so this table calls them
converting. They cannot be compared with what was before them, so the never-grows law does not apply to them.

### 5.4 Steps that do not fit, and what to do

1. **`loops` has two meanings.** It widens before a drawing or a select step, and lists the feedback loops before
   anything else. *Do:* `loops` always widens. Listing feedback loops becomes `feedback` (rows of R1, B1 ...). Two
   of the 262 saved queries list loops (`$system | loops | show loop, ...` on Diagrams, `all | goal $goal | loops |
   as table` on a goal's page). They are rewritten, and `check` warns on the old form for one release (13).
2. **`first` and `sort` on a slice turn it into rows.** *Do:* on a slice, `first N` is narrowing (the first N
   parts, by the order a `sort` gave, else by id) and `sort` orders a slice's parts without converting. Both leave a
   Slice, so `all | where kind = goal | sort -urgency | first 3 | as control` draws the three most urgent loops.
3. **`keep A` fails when A was narrowed away.** *Do:* answer empty, with a note ("stock.tasks-pending is not in
   the slice"). That makes narrowing steps commute. A name the *model* does not have stays an error.
4. **`costs` ignores the slice** (it reads the start system). *Do:* the blocks and daemons the slice covers,
   boxes included (4.4). `$system | costs` is unchanged, since every saved use starts from `$system`.
5. **`events` on a slice reads only blocks as sources.** *Do:* the slice's cover (4.2). `all | events` is every
   event, the engine's and the hooks' included.
6. **`all | sessions` is "every session" by an equality test.** *Do:* the cover rule gives it: `all` covers every
   session, and a narrowed slice covers its blocks' and items' sessions.
7. **`readers` takes one item.** *Do:* allow up to `MOST_IDS` (50) items, as `sessions` does. That is needed for
   the sub-query example in 7.3.
8. **`as process` picks projections, not parts.** It draws the projections the slice covers (those it holds, and
   those counting a stock or flow it holds). That is already today's rule when a step narrowed. *Do:* make it the
   rule always. For `all`, that is every projection, ergostat's own included unless `drop where internal`, as
   `all | as control` opens every system.
9. **`all | as dynamics` folds modelling while `all | as control` opens it** (control-queries.md's open question).
   *Do:* the lens of `all` is *opened* in all three views. `fold modelling` folds it.
10. **`goal X` from a start that does not hold X answers empty silently** (`shop | goal pods-enough`). *Do:* keep it
    empty (the law), with a note naming the system that holds X.
11. **`item`, `projection` and the drawings call into `web/server.py`.** *Do:* move `_subset` and the drawing
    entry (`drawn`) under `modelquery/` or a module both import. This is layering, not language, but the property
    tests (6) need it to call the language without the web server.

## 6. The laws

### 6.1 Stated

For any slices `s`, any narrowing steps `n`, `m`, any viewing step `v` and any query `Q`:

| law | statement | compared on |
|---|---|---|
| L1 never grows | `n(s) ⊆ s` | parts; rows' ids after the same converting step; loops drawn; nodes drawn; events, items, series counted |
| L2 idempotent | `n(n(s)) = n(s)` | the same |
| L3 commute | `n(m(s)) = m(n(s))` | the same |
| L4 views select nothing | `parts(v(s)) = parts(s)` and every converting step after `v` answers as without it | parts, rows |
| L5 union | `s ⊆ union(s, Q)`, `Q ⊆ union(s, Q)`, and `union(s, Q) = union(Q, s)` | parts, data |
| L6 intersection and difference | `intersect(s, Q) = s ∩ Q`; `drop(s, Q) = s ∖ Q`; `drop(s, Q) ∪ intersect(s, Q) = s` | parts, data |
| L7 widening holds its input | `w(s) ⊇ s` for `loops`, `union` | parts |

L3 holds for steps that are intersections with a fixed set (`goal`, `keep`, `where`, `drop where`, `loop`, `item`,
`projection`, `budget`, `about`). It does not hold for the walking steps (`around`, `connecting`, `path`), whose result
depends on what is left: `around A within 1` after `goal X` walks only the loop. They satisfy L1 and L2, and L3 is not
claimed for them.

**Drawings.** L1 on drawn nodes has one exception today, and it stays: a box. `$system` draws `modelling` as one
box, and a narrowing step can open what the box held (the box is gone, its insides drawn). The test compares the
drawn nodes after mapping each to its box in the input (each node to the outermost folded system holding it). The
same mapping is used by `test_a_narrowing_step_never_grows_the_answer`, which skips that check when a box is present.

### 6.2 As property tests

A new test file, `tests/test_model_algebra_laws.py`, generalises today's table-driven
`tests/test_model_query_control.py` (two models, eleven steps) to generated ones.

**The model generator** (seeded `random`, stdlib only; no new test dependency):

- 2 to 4 systems, nested at random to depth 3, one of them marked internal (as modelling is);
- 3 to 12 stocks spread over them, chained by flows, some flows across systems;
- 0 to 4 goals, each on a stock, with a sensor, the implied controller and a valve block (a rule), and sometimes a
  second goal on the same stock or a block shared by two goals (the cases that broke this week);
- 0 to 3 projections, each counting one or two stocks by state;
- written as YAML and loaded through the ordinary loader, so `check` must pass it (a model that fails `check` is
  redrawn, never tested).

**The record generator:** 200 to 2,000 events from two feed blocks, folding items through the projections' states,
spread over two hours, a tenth of them of a type no projection takes (the residual), and a few runs of the blocks.
It is built with the helpers `tests/fixtures/story1/build.py` uses. The metrics are the same fake store the unit
suite uses.

**The query generator:** a start (`all`, a random system, `$system` at the top), then 0 to 3 narrowing steps drawn
from those valid on the generated model (a goal it has, a part it has, a `where` over a property it holds), then a
probe: one of `as table`, `as control`, `as dynamics`, `items | as table`, `runs | as table`, `events | as log`,
`as series`. Each law is checked on one query and its variants: with a step added (L1), doubled (L2), two steps
swapped (L3), a lens step inserted (L4), and a second query combined (L5, L6).

**The oracle** compares the answers only on what the law names: part ids, row ids, the `rows` of a control answer,
drawn node ids (mapped to boxes), and the totals an answer says (`total` of a log, the number of series). It never
compares the readings' values, since those depend on the clock.

**Size and time.** 200 generated models × 20 queries each is 4,000 answers. At the measured 1 to 250 ms an answer on
Story 1 (drawings the slowest), that is 1 to 3 minutes. That is too slow for every run, so it is marked
`@pytest.mark.slow` with a fixed seed and 50 models in the unit suite, and run in full (any seed) by hand or nightly.
A failure prints its seed, the model's YAML and the two queries, so it can be replayed as a plain test.

### 6.3 What the laws would find today

Run against today's language, L3 fails on `keep` (5.4, item 3) and L1 fails on `costs` (item 4, as a non-narrowing
that should narrow). The type errors on `first` and `sort` (item 2) are found as L1 failures in the generator, since a
drawing after them errors. That is phase 0's check (section 14): the failures should be exactly the list in 5.4.

## 7. Combining slices

### 7.1 Several values in one step stay narrowing

A step that takes several values is still an intersection with one set, so it is narrowing:

```
all | goal tasks-running-held, tasks-provisioning-held | as control          # proposed
```

That means `s ∩ (loop(A) ∪ loop(B))`: the two loops, no more. Today the same is written
`all | where kind = goal and name in (tasks-running-held, tasks-provisioning-held) | loops | as control`, which
runs and is a widening.

### 7.2 Union, intersection and difference of queries

Three steps take a whole query in brackets:

| step | means | kind |
|---|---|---|
| `union (Q)` | the slice and Q's slice, as one | widening |
| `intersect (Q)` | what both hold | narrowing |
| `drop (Q)` | the slice without what Q holds | narrowing |

```
tasks | union (modelling | goal events-explained) | as control        # proposed: a system and one loop beside it
all | drop where internal | union (all | goal model-fits) | as control  # proposed: your loops, and one of modelling's
all | where kind = goal | drop (all | where in modelling) | as table     # proposed: the same as drop where in modelling
```

The rules:

- **Q is a whole query that answers a slice.** It has no `as`, and it ends before any converting step, or it is an
  error ("union takes a slice: end the query before items").
- **One time.** Q is read over the outer query's window. A time step inside Q is an error.
- **Restriction and lens.** The restriction combines as the set operation does (an item set ∪ all items is all).
  The lens of the result is the outer query's. A system that is a box on one side and opened on the other is drawn
  opened.
- **Invariant 8.** A union is still one system. Its drawing is one diagram, with stubs where a kept part's neighbour
  is outside both sides, never two diagrams side by side. Two parts that the union leaves unconnected are drawn
  apart by graph analysis, as any unconnected parts are.
- **The owner's "combining subsystems"** is `a | union (b)`: two systems' views as one, each child a box as in its
  own view.

### 7.3 Sub-queries are semi-joins only

A narrowing step may take its values from a query: `in (Q)` where a name goes.

```
all | goal in (all | where kind = goal and state = stuck) | as control                     # proposed
all | goal in (all | projection task | readers | where kind = goal) | as control           # proposed
all | goal in (all | projection task | items | where state = running | readers) | as control   # proposed, needs 5.4 item 7
```

The owner's example, `all | goal in (all | projection ticket | items | where age > 1d | readers) | as control`, is the
third, with Story 1's names (`task` for `ticket`; `took > 1d` for `age > 1d`, since items carry `took`). Its inner
query fails today ("readers follows one item"). The second runs today without the brackets
(`all | projection task | readers | as table`: 33 rows).

**What the inner query may return:** a slice (its parts are used), or rows whose `id` column names parts (`goal.X`,
`block.Y`: `readers`, `counted`, `attention` and the parts table do), or rows of items (`item in (…)`, whose ids
narrow the restriction). The step keeps the values of its own kind (`goal in` takes the goals) and ignores the rest.
It says how many it ignored.

**How it is evaluated:**

- The inner query first, then the outer one, once each. There are no correlated variables, so the inner answer is
  the same for every row of the outer.
- **Bounded.** At most 200 values, past which it is cut and said, as `with` is today. At most two levels deep. The
  inner query shares the outer's deadline and counts toward its 40 steps.
- **Cached** under its own text and window, as any query is (query/engine.py `Kept`), so a page whose panels share
  one inner query asks it once.
- **Errors** are underlined inside the brackets, at their place in the whole text.

### 7.4 No correlated sub-queries

A correlated sub-query reads a value of the outer row ("for each goal, the items of *its* stock older than its
setpoint"). It is not proposed, for three reasons:

- **Readability.** The owner reads queries left to right. A correlated inner query must be read inside-out, against a
  row the reader cannot see.
- **Cost.** It runs once per outer row. The bound would be rows × inner cost, which is the shape of the slowdowns the
  owner has seen on long records.
- **It is covered elsewhere.** Dashboard variables and `repeat: {by: QUERY}` with `$row` already run a query per row
  of another, one panel per row, bounded at 24 copies. A converting step that follows a link (`goal X | items`) is a
  correlated read the model defines.

### 7.5 Many dynamic sets need no sub-query

A set chosen by a property of its members is one `where`:

```
all | where kind = goal and state = stuck | loops | as control                  # runs today: the stuck goals' loops
all | where kind = block and rung = ai and failing | as table                   # runs today
```

A sub-query is needed only when the set is chosen by *data the members cover* (goals whose items are old, blocks whose
runs failed on one item). Start with `where`, and reach for `in (…)` second.

## 8. Time as a step

Today the window is the page's (the header's, or a brush). It reaches a query as the request's `since`, `until` and
`past`, never in its text. So a panel cannot say "since the start" on a page whose window is an hour, and a link to a
query does not carry its time unless the page's address does.

Proposed, three narrowing steps on the slice's time:

| step | means |
|---|---|
| `during 1h`, `during $window` | the last hour, or the page's window |
| `since start`, `since 2026-12-01`, `between T1 and T2` | from the record's first event, or a date |
| `as of 2026-12-02T09:00` | read as it was at that moment: the window ending then, the snapshot of then |

```
all | goal tasks-running-held | during 6h | show r, y | as series             # proposed
all | projection task | since start | states | as table                       # proposed
all | as of 2026-12-02T09:00 | where kind = goal | show state | as table       # proposed
```

**The rules.** A query that says no time step has the page's window (as today). The first time step a query says
replaces the page's window, since the query states its own time as it states its own start. Each later time step
narrows it. A window that reaches outside the earlier one is clipped, never grown, so L1 holds. A time step comes
before any converting step.

**What `as of` can mean today.** The snapshot can be read at a past moment (`Asker` with `past`: state.py's
snapshot at `until`). The model, though, is today's: the structure as it was at that moment is not kept in a form the
query can read. So `as of` answers *today's model over the data as it was*. For the judge and for replay that is often
what is wanted, but for "the page as it looked on Tuesday" it is not. Saying so is part of every `as of` answer
(an open question: 15).

## 9. No `as`: the slice's page

### 9.1 What it means

With no `as`, a query answers with its **slice's page**: the default dashboard for that kind of slice, its panels'
queries bound to the slice. That is the owner's third idea. The composition already exists for every kind of thing
the owner looks at: it is a page. So the language does not grow a shape "everything". It names a dashboard.

This applies where a whole page can be shown: the Query page and an address. **A panel still draws one shape.** A
panel's query with no `as` keeps today's defaults (parts are `dynamics`, events a `log`, a definition a `document`,
other rows a `table`). None of the 262 saved model queries relies on those defaults (all say `as`). So `check`
could require `as` in a panel. That is an open question (15).

### 9.2 Which page

The page is chosen by the slice's **focus**, the last step that named one thing:

| the slice | its page (a default dashboard, current.json) |
|---|---|
| a start with nothing after it (`tasks`, `$system`, `all`) | that system's Overview |
| `… \| goal X` (one goal) | the goal's page |
| `… \| keep block.B` (one block) | the agent's page |
| `… \| projection P` | the projection's list |
| `… \| item I` | the item's page (the Inbox entry's, an AI session's) |
| `… \| where kind = goal` (and nothing else) | the Goals page |
| `… \| where kind = block` (and nothing else) | the Agents page |
| anything else | the **slice page** (9.4) |

### 9.3 Addresses as queries

Every address is read in a system (spec/routes.py), and every one maps onto a query:

| address | the query |
|---|---|
| `/overview`, `/tasks/overview`, `/tasks` | `$system`, `tasks` |
| `/tasks/diagrams` | `tasks`, viewed three ways (`as dynamics`, `as control`, `as process`) |
| `/tasks/goals` | `tasks \| where kind = goal` |
| `/tasks/goals/tasks-running-held` | `tasks \| goal tasks-running-held` |
| `/tasks/agents`, `/tasks/agents/stopper` | `tasks \| where kind = block`, `tasks \| keep block.stopper` |
| `/tasks/task`, `/tasks/task/ID` | `tasks \| projection task`, `tasks \| item task/ID` (its id as its projection writes it) |
| `/ergostat.inbox/change/KEY` | `all \| item ergostat.inbox/change/KEY` |
| `/query?q=…` | the query itself |

The owner's `all | subsystem asdf | goal some-goal` is `asdf | goal some-goal` (a system's view as the start) or
`all | where in asdf | goal some-goal` (everything below it). A step named `system NAME`, the same as `where in NAME`,
would read as the owner wrote it. Whether to add the word is an open question (15).

The routing rules already make this sound. A goal is addressed under `goals/` only in a scope that contains it, and a
system's view holds exactly the goals it contains (`start_parts`), so `/S/goals/X` always maps to a query whose slice
holds X. The redirect to the top-most scope is the address's concern, and the query is the same either way.

### 9.4 `$slice`: a page's panels as steps after its slice

Today a goal's page writes `all | goal $goal | where kind = goal | crossings | as table`, and 19 saved queries
repeat `all | goal $goal | where kind = goal`. With the slice as a page word, a page's panels are written as the steps
after it:

```yaml
- panel: diagram
  query: {model: "$slice | as control"}                                  # proposed
- panel: table
  query: {model: "$slice | where kind = goal | crossings | as table"}    # proposed
```

`$slice` is a start, bound to the page's query, which is **parsed on its own** and evaluated first. It is never
spliced into the panel's text, so no value can change what the panel's query means. That is the rule variables follow
today (select.py `Binding`). The same page then serves `tasks | goal X`, `all | goal X | during 1d`, and
`tasks | goal X | union (all | goal Y)`.

**The slice page** is one more default dashboard in `current.json`, configuration only and no new component. It holds
the three views of `$slice`, its parts as a table by kind (`$slice | as table`), its items grouped by projection (a
row repeated by `$slice | where kind = projection`, each `$slice | projection $row | items`), and its readings over the
window (`$slice | as series`). This is the "large composition" of the owner's third idea.

### 9.5 Checked against the rules

- **Every page is a dashboard of panel kinds.** Yes. A query with no `as` is shown as an existing default dashboard
  (or the slice page, a new default dashboard of existing kinds), editable in place, and the owner's own dashboard
  for that page still wins.
- **The Design Bible.** The query makes the data and the component draws it. Here the page's panels each still make
  one shape. The slice is a page word, as `$goal` is. No shape or component is added, and section 4.4 of the Bible is
  not touched.
- **"Each page is about one noun."** The focus table keeps that for every page today. The slice page is the
  exception, being about a slice. It is the Query page's answer to a query that names no one thing.
- **Pages are designed one at a time, from a story and a mockup.** The slice page is a page like any other: it
  needs a story and an approved mockup before it is built (phase 5).

## 10. The residual as a query

Invariant 7: what the model fails to explain is evidence. The coordinator suggested `all | drop projections` for it.
That is not quite right: dropping the projection parts leaves the blocks, whose cover still holds the events they
recorded (4.2), so the residual would come back through them.

The residual is `cover(all)` less what *explaining* parts cover. Only projections explain events (they fold them), and
only parts explain series (a sensor on a stock, flow or auxiliary). Proposed, one narrowing step on data:

```
all | unexplained | events | as log                # proposed: events no projection takes
all | unexplained | as series                      # proposed: series no part reads
all | keep block.ecs-feed | unexplained | events | as log   # proposed: what one feed sent that nothing takes
```

`unexplained` keeps the slice's structure and narrows its data to what no projection (for events) or no part's sensor
(for series) covers. The events are the record's `unexplained()` postings, which the index already keeps. The series
are the names in the metrics store less those the model reads, which modelling's structure finder already computes
("free series"). Today, `all | events | where unexplained | as log` gives the event half (9,357 of Story 1's events),
but only among events whose source is a block.

**Modelling's coverage goal is a goal on its size.** `events-explained` holds `unexplained-events` at 0, and that
stock is the count of `all | unexplained | events`, kept incrementally by modelling (template.yaml). Once model queries
can be written in the YAML (12), the stock's definition can *say* that, instead of only being it.

## 11. Evaluation and cost

### 11.1 Laziness

A slice is never materialised. A query is evaluated in two passes:

1. **Structure**, on the model's graph: every narrowing, widening and lens step, and each `in (…)`'s inner query.
   This is a few hundred ids, and costs milliseconds (the measured `as table` answers were 0 to 1 ms). It never reads
   a store.
2. **Data**, by the first converting step only, from the slice's cover, through the indexes in 4.2, bounded. Nothing
   reads the cover of a part the converting step does not need. `runs` reads blocks' runs and not their events.

### 11.2 Each panel reads only what it draws, bounded

The bounds that hold today hold for every slice. Those in rows.py and answer.py: 500 rows of `items`
(`MOST_ROWS`), 50 ids for one-item steps (`MOST_IDS`), 200 events of a log unless `first` says more, at most 500 a page,
1,000 of a session, 200 items through `with`. The proposals add a bound to each new reach: 200 values from an `in (…)`, two levels
of nesting, and a union's sides each under the same bounds. A total is read from a count table, never by counting.

### 11.3 Cost must not grow with the record

The owner's ergostats slow down after ten hours on a long record, and that is a bug. Every cover in 4.2 is an
indexed read by a key the model gives (a source, an item, a projection and state, a metric name) and by time. Its cost
is the rows returned, bounded, plus a log factor of the index's size. Three places need watching:

- **`all | events` with no window** (`since start`, 8): the newest page first, and the total from `event_counts`.
  Never a count of the record.
- **A goal's events** now include its stock's items' events. The item set is bounded first (500), then each item's
  events through `item_events`.
- **The 2.2 s measured for `goal tasks-running-held | events`** (32 events) against 8 ms for one feed is a cost the
  slice would inherit. It should be explained before phase 2. The likely place is the events query that
  `rows.events` writes for a block (`source == B or source.startswith('B/') or key == B`), whose `startswith` may not
  be answered by the index for a short-lived source. That is a guess, not measured.

A benchmark goes with phase 2: the same twenty queries on Story 1 and on a record ten times longer. A query whose time
grows more than the log factor fails it.

### 11.4 For the YAML: incremental readers and past moments

A model query in a panel is asked when the page asks. A model query in the YAML (12) is read by the engine every
step, for as long as it runs. It cannot re-read its cover each time. So a YAML model query is **compiled to an
incremental reader**, a number the engine already keeps up to date as events fold:

| the query | compiles to |
|---|---|
| `all \| keep stock.X \| show level` | X's sensor's series (a metric) |
| `all \| projection P \| states \| where state = S \| show items now` | the item index's count per state (`P_items{state=S}`) |
| `all \| projection P \| items \| where state = S \| count` *(proposed `count`)* | the same count |
| `all \| projection P \| items \| show took \| p90` *(proposed)* | the item index's `stays` buckets |
| `all \| unexplained \| events \| count` *(proposed)* | the unexplained tally modelling keeps |

A query the compiler cannot map to one of these is refused by `check`, with why. Then a YAML query can never be a
slow query run every step. The judge, replay and simulation need the same queries **as of** a past moment (8). An
incremental reader that keeps its history (a metric does, and the item index's counts are kept by minute) answers that
directly.

## 12. Model queries in the YAML, later

The owner's sixth idea: "a pretty good way to find a value for a particular stock ... shorter and easier to
understand than a long promql or sql query, and it hides the internals." Staged:

1. **Goals over items, and auxiliaries.** An auxiliary's `query: {model: …}` answering one number. A goal on an
   auxiliary works today, so a goal over items follows from it:

   ```yaml
   auxiliaries:
     tasks-running-long:                                   # proposed
       query: {model: "all | projection task | items | where state = running and took > 1h | count"}
   goals:
     few-long-running:
       auxiliary: tasks-running-long
       hold: "<= 5"
   ```
2. **Later: `takes: where:` and triggers.** A block's `takes:` (which items it works) and a trigger's condition,
   written as the `where` of a model query over items.
3. **Never a sensor of the outside world.** A sensor measures the world (invariant 2). A value worked out from the
   model's own data is an auxiliary (an equation), and `check` refuses a sensor whose reading is a model query.

**Prerequisites:** the language stable (phases 1 to 3 done, with no rename pending), the incremental compiler (11.4),
and `as of` (8) for the judge and replay. One small language addition is needed too: a converting step to one number
(`count`, `sum C`, `max C`, `p90 C`), answering a one-row table (the Bible's *stat* profile, so no new shape).

**What does not change.** A goal made from a model query on the Query page (numbers/goalfrom.py) stores `stock: NAME`,
the part the query read, and not the query. Those goals are unaffected by anything here.

## 13. Migration

**Today's steps, mapped:**

| today | proposed | saved queries affected |
|---|---|---|
| `loops` before `as table`, `show`, `where` on rows | `feedback` | 2 (Diagrams; a goal's page) |
| `loops` before a drawing or a select step | `loops` (unchanged) | 0 |
| `first`, `sort` on parts | stay a slice | 0 relies on the conversion |
| `keep A` when A was narrowed away | empty, with a note (was an error) | 0 |
| `costs` | narrows to the slice | 0 (all start `$system \| costs`) |
| `events` on a slice | the slice's cover | 0: the 3 saved uses select blocks only, whose cover is today's (their own events); a goal's or a stock's `events` would read more |
| `all \| goal $goal \| where kind = goal \| …` | unchanged; `$slice \| where kind = goal \| …` on the goal page once 9.4 is built | 19, rewritten only with phase 5 |
| `all \| where … and scope = $system` | unchanged | 19 |

**Saved and AI-drafted pages.** Owners' dashboards, a project's `pages:` and drafted pages are all YAML that `check`
already reads. `spec/dashboards.py` `_model_query` parses every model query a dashboard holds, and
`tests/test_page_designs.py` checks every design set as a dashboard. So a renamed step is found at load, with where it
is. The page drafter (query/pagedrafter.py) and the query drafter learn the language from QUERYING.md and from their
briefs, so they change when the guide does. A page they drafted before is a saved dashboard like any other.

**Aliases.** For one release, `loops` before rows keeps its old meaning. `check` says "loops before as table lists
the feedback loops: write feedback (loops will only widen)", and the in-page editor offers the rewrite. After it,
`loops` only widens, and the old form is an error naming `feedback`. A word that is renamed is never silently given a
new meaning in the same release (the owner's rule for `pages: true`, NOTES.md).

**A parse check of every dashboard model query** exists already (above). Phase 1 extends it from *parses* to *types*:
each step's input type checked (5.3), so `items | as control` is said at `check`, not when a page is opened.

## 14. A phased plan

| phase | builds | done when |
|---|---|---|
| 0. Laws first | the generators and the law tests (6.2), against today's language, the known failures marked | the failures are exactly 5.4's list; the tests run in under 30 s at 50 models |
| 1. Fit the steps | 5.4 items 1 to 7 and 10: `feedback`, `first` and `sort` on a slice, `keep` empty, `costs` narrowed, `events` and `sessions` by cover, `readers` of many; the type check in `check` | L1 to L4 pass at 200 models; QUERYING.md's every query still runs (`tests/test_querying_doc.py`); the two saved `loops` uses rewritten |
| 2. Coverage explicit | `Selection` grows a restriction and a time (3.1); one `cover(part, kind)` function per row of 4.2, used by every converting step; `unexplained` | data laws (L1 on counted events, items, series) pass; the benchmark of 11.3 holds on a ten-times record; the 2.2 s explained |
| 3. Time | `during`, `since start`, `between`, `as of` | a panel with `since start` on a 1 h page reads since the start; L1 holds for time; `as of` answers say "today's model" |
| 4. Combining | `goal X, Y`; `union`, `intersect`, `drop (…)`; `in (…)` | L5 to L7 pass; the owner's sub-query example runs on Story 1; inner queries cached once a page |
| 5. Pages are queries | no `as` on the Query page shows the slice's page; addresses read as queries (9.3); `$slice`; the slice page, from a story and a mockup the owner approves | every address in `tests/fixtures/route_cases.json` maps to a query whose page is the address's page; the goal page's 19 queries written as `$slice` steps, and drawn the same (screenshots) |
| 6. The YAML | `count` and its kin; the incremental compiler; auxiliaries from model queries; then goals over items; later `takes: where:` | `check` refuses a query it cannot compile, with why; an auxiliary's value equals the panel answer of the same query, step by step, over a replay |

Phases 0 to 2 change no page's look, and they can land one at a time on main. Phase 5 changes how the owner gets
around, so it waits for the owner's yes on 9 and on the slice page's mockup.

## 15. Open questions for the owner

1. **The word for the value.** "Slice" (the OLAP word), or "submodel" (the owner's word in control-queries.md:
   "a submodel that is centered around that goal")? *Recommend: slice in the code and this page, and "the part of
   the model it selects" in the guide, so no new word reaches the owner's pages.*
2. **`feedback` for the listing of feedback loops**, freeing `loops` to only widen? *Recommend: yes, with the
   one-release alias.*
3. **Should a goal's events include its stock's items' events** (4.3), or stay the blocks' own? Including them is
   what "related to that goal" means, but a busy stock's log becomes mostly item events. *Recommend: include them,
   and add `where via = block` (as the work log's `via`) to keep the blocks' own.*
4. **`union (Q)` and `in (Q)` with brackets**, or a word form (`also tasks`)? *Recommend: brackets. They are what
   SQL and PromQL readers expect, and they mark the one place a query sits inside another.*
5. **A `system NAME` step**, the same as `where in NAME`, for the owner's `all | subsystem asdf`? *Recommend: yes,
   spelled `system`. "Subsystem" is relative and every system is someone's subsystem.*
6. **Should a panel's model query require `as`?** None of the saved ones leave it out. *Recommend: yes in a panel,
   checked at load. No `as` then means "the page" everywhere it is allowed.*
7. **`as of` with today's model.** Is "today's structure over the data as it was" acceptable for the judge and
   replay, until the model's versions are queryable? *Recommend: yes, said in every such answer; reading the model as
   of a version is its own proposal.*
8. **The slice page**, a default dashboard for a slice that names no one thing: wanted, or should such a query show
   the Query page's table and drawing only? *Recommend: wanted, but designed from a story and a mockup like any page,
   after phases 0 to 4.*
