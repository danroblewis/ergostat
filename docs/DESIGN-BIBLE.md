# The Design Bible

> **Status: ADOPTED as the starting set (owner, 2026-11-29).** The shapes (section 2), the renderings each allows
> (2.15) and the components (section 3) are the fixed lists. Changing them is a slow, reviewed process the owner
> approves (4.4). The owner's decisions on the open questions are recorded at the end. What is still a proposal is
> marked **[proposed]**: the new views and parameters of the query layer, and the per-kind presets of appendix B,
> each settled when its phase is built. The migration is in [roadmap/panels-consolidation.md](roadmap/panels-consolidation.md).
>
> **Brought up to date with what is built (2026-11-29, evening).** Section 3 says, under each component, which of
> its options are built (as spec/dashboards.py `DRAW` declares them) and which are not; section 5 the four sources,
> the model query as built (5.1a), the variables and behaviours (5.5), and the page designs and the theme (5.6).
> Nothing below is a plan unless it is marked so.
>
> **History.** This is the third time ergostat has had these chart families. On 2026-11-22 (f7b19f603, 52a3ce003,
> ef87ea759, 018a0c6f1, 97f77e975) the vanilla page had registered families with declared options and a
> shape-to-family check (static/plots-*.js, panels.js `registerPlotForm`, frames.js `meets` and `mismatch`,
> tests/test_plot_forms.py). The React port (8ce5e040d, 2026-11-25) kept only line, bar, stat and table. The server
> half survived in ergostat/query/ (frames.py's six shapes, frequency.py, points.py, candles.py, graphs.py,
> shaped.py, spread.py). Phase 1 ports the families back from that commit's parent onto those shapes, under the same
> names and options (ergostat/web/ui/src/components/charts/forms/). Read the old code before designing anything here.

The owner, 2026-11-29: *"We want to decide on a set of components that we want to be re-used. I will call that a
Design Bible. ... We expect to use the components in the Design Bible to solve most UI problems, we don't expect to
add UI components to the UI unless they are already in the Design Bible, and we are very careful when adding things
to the Design Bible ... The Design Bible is meant to constrain the AI agents ... so that they don't make a lot of new
code. They need to get comfortable re-using components and configuring components. We are trying to concentrate our
code complexity in a small place, the vast majority of things are going to be use-cases of them, and those will be
configured."* And earlier: *"Each of these panels should have a query in either prometheus or sql, and the data set
should be prepared separately from the rendering functionality, and the rendering should be configured."*

So the Bible has four parts: what a component is (1), the data shapes components take (2), the components (3), and
the rules of use (4). Appendix A says where configurations live; appendix B maps every one of today's 62 panel kinds
onto the Bible; appendix C works two of them in full.

---

## 1. What a component is

A **component** draws data of one **data shape** (section 2), configured by **options**. That is all it does.

- **It never fetches its own data.** The panel around it asks the query and hands the component the answer. (Today
  every kind calls its own endpoint with `usePanelApi`; that is what goes away.)
- **It knows nothing of ergostat's domain beyond its shape.** A table does not know what a goal or an item is; it
  knows columns, their types and their formats. A word like "goal" reaches it only as data (a column's values, a
  link's target kind) or as an option the configuration sets. The three diagrams are the exception the shapes
  themselves make: their shapes *are* ergostat's sub-models (S6, S7, S8), so their components know those words.
- **It is configured, not specialised.** What differs between two uses (which columns, which format, stacked or not,
  levels or rates) is an option. A use that needs different code is a new option on a component, or (rarely, by
  the process in 4.4) a new component.
- **Its options are declared** (name, type, what it does), so the panel editor draws a form for any configuration
  of it, as `GET /api/panel-kinds` does for today's kinds (tests/test_panel_kinds_schema.py).

A **use case** (a "panel" on a page) is then a configuration: **a query + a component + options**, stored in YAML
(4.3). A **preset** is a named, shipped configuration: the query (or the generator that writes it) and the
component with its options, that a dashboard names and may override.

```yaml
- panel: bars                          # the component
  title: Time in each state
  query: {preset: materialization-stays}    # or {sql: ...}, {promql: ...}, or a generator
  draw: {category: state, range: [p50, p90], format: duration, count: stays}
```

## 2. The data shapes

A data shape is just the shape a piece of data takes: not a class or a type in the code, but one of a short, fixed
list of forms an answer can have. A flat table is one; a set of time-series columns is another; a nodes-and-edges
graph (dynamics, control or process) is another. Every answer of `GET /api/query` says which it is, under `shape`
(query/frames.py `SHAPES`: `series`, `table`, `points`, `distribution`, `response`, `graph`; datasources/_frames.py
for a data source's typed frames). The shape decides which renderings can draw it (2.15), so the editor shows the
renderings an answer allows, and says what shape a rendering needs when someone picks it.

Where a component needs columns that play roles (a label and a value, a start and an end), that is a **column
profile** of the table shape (S2), named so a component can say what it needs.

### S1. Series

Values over an x axis, several series on one axis.

```jsonc
{ "shape": "series",                                     // as query/engine.py answers today
  "times": [1764400000, ...], "step": 60, "unit": "items",
  "roles": ["input", "output"],                          // when it matters: two signals, or the candle roles
  "series": [ { "name": "review", "values": [3, 4, null, ...],
                "open": [...], "high": [...], "low": [...], "close": [...] } ] }   // candles (agg ohlc)
```

A `kind` on each series (`level`, `rate`, `count`), so levels and rates are kept apart without the caller knowing
which ref is a stock: built where the model query answers `as series` (its series carry their kind and role), and a
panel's query entry may say it (`kind:`, C3); PromQL and SQL answers do not carry it.

- **Produced by:** PromQL (every range query: `sum by (state) (gap_items)`); SQL whose first column is `time` (wide:
  a column a series) or long form `time, <label>, value` (a series per label: built with phase 2, d1f58f50f); the generators `series`, `counts`, `moves` (query/sources.py); `frequency`
  (x is a number: Hz); `x: {type: category | bins}` (query/parse.py).
- **Evidence:** chart, states, materialization-now, materialization-states-over-time, materialization-arrivals, materialization-events,
  item-events-histogram, item-field-chart, costs, runs (outcomes), goal-error, scope, cycle-time.
- **Roles keep levels and rates apart** (the chart kind's rule: "Levels and rates are never one chart"): a stock is
  `level`, a flow `rate`, events per bucket `count`; `lo`/`hi` a forecast fan or a band; OHLC the candle roles.
- **Merged in:** frequency responses (numeric x), forecast fans (lo/hi roles), candles (OHLC roles).

### S2. Table

Rows of typed columns. The workhorse.

```jsonc
{ "shape": "table",
  "columns": [ { "name": "state", "type": "text", "role": "dim" },
               { "name": "p50", "type": "number", "unit": "s", "role": "measure" },
               { "name": "spread", "type": "distribution" } ],     // a nested shape in a cell (S4)
  "rows": [ ["review", 5400, {"kind": "buckets", ...}], ... ],
  "total": 1234 }                                       // rows before paging, when paged
```

- **Column types:** `text`, `number`, `time` (Unix s), `duration` (s), `bool`, `json` (any value), and the nested
  shapes a cell may hold: `distribution` (S4), `series` (a short S1, for a sparkline), `list` (texts).
- **Produced by:** SQL (any SELECT through the views: today's `dims`/`measures`/`rows`); PromQL instant vectors
  (labels the dims, the value the measure); the `items` generator (item sets: spec/item_sets.py).
- **Column profiles** (the roles a component reads; each a table, not a shape):
  - *stat*: `label`, `value`, optional `unit`, `of` (a line under it), `href`, `level` (bad, warn), `spark` (series
    cell), `cap` (a value it is measured against). Evidence: glance tiles, ladder, costs' day against its cap.
  - *spans*: `lane`, `start`, `end` (null: still open), `label`, optional `level`. Evidence: item-state-timeline,
    timeline, goal off-stretches, runs as spans.
  - *datasheet* (adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review;
    [record-shape.md](bible/proposals/record-shape.md)): a row a thing, its columns its attributes, each column carrying
    its facts as `lib/fieldShape.ts` reads them: `type`, `unit`, `description`, its typical size across the kind
    (`length`, `words`, `items`), its values, `section`, `about`, `key`, and declared or inferred (invariant 11). A
    reading's column also says the `field` it measures and its `stat` (mean, p90, max), or `by` when grouped (its value
    a map). The answer carries `profile: datasheet`, `heads` (each thing's kind word, name, link and facts, and `off`
    only when a goal is off: where its loop is stuck), `of` (`fields`, `readings`, `goal`, or a kind) and `total`. Not a
    new shape: the reviewed proposal's S14 was folded into S2 (record-shape-review.md). Evidence: an item, a goal, a
    materialization's schema, a query's readings, a page's head, a graph's boxes (an ERD).
  - *points*: `x`, `y`, optional `label`, `href`. Evidence: cycle-time (a dot an item).
  - *ranges*: `category`, `lo`, `hi`, optional `mark`, `count`. Evidence: materialization-stays, item-compare.
  - *steps*: `n`, `step`, `status`, `says`, `href`: an ordered list, the first that stops marked. Evidence:
    goal-stuck, the correction funnel (as built: the model query's `goal G | steps` and `goal G | funnel`).
  - *actions*: a `verbs` column (a list), each a button that answers the row. Evidence: the Inbox cards.
- **Rejected as shapes, folded into the table:** stat, intervals/spans, points/scatter, ranges, funnels, decision
  lists, loop lists. Each is a table whose columns play the profile's roles.

### S3. Pivot (OLAP)

A table whose leading dimensions form a hierarchy, with measures aggregated at each level.

```jsonc
{ "shape": "pivot",
  "dims": [ {"name": "system"}, {"name": "materialization"}, {"name": "state"} ],   // outermost first
  "measures": [ {"name": "items", "agg": "sum"}, {"name": "unfinished", "agg": "sum"} ],
  "rows": [ ["factory", "gap", "review", 4, 4], ... ],   // leaf rows, as a table's
  "totals": true }                                       // the component adds each level's subtotal
```

- **Produced by:** SQL `group by` over the dimensions (the wire form is a table; the panel declares which dims are
  the hierarchy, so the shape costs the server nothing new).
- **Evidence:** materializations (by system), items-by-materialization (system, materialization, its newest items), glance
  (group, tile), runs (block by outcome), costs (line, resource, consumer), agents and ladder (rung, agent).

### S4. Distribution

How a set of values is spread. It nests: it is a table cell (the mini histogram) as often as a whole panel.

```jsonc
{ "shape": "distribution",
  "kind": "categories" | "buckets" | "booleans",
  "rows": [ ["merged", 120], ["closed", 30] ]            // categories: value, count
       // | [ [0, 60, 12], [60, 120, 40] ]               // buckets: lo, hi, count
  "n": 150, "nulls": 7, "distinct": 2,
  "stats": { "min": 0, "median": 75, "max": 600 } }      // numbers and times only
```

- **Produced by:** SQL (`group by value`, or `cast((v - lo) / w as int)` buckets: appendix C.2); the query engine's
  `x: {type: bins}`.
- **Evidence:** materialization-fields (a number's histogram with its median, a time's earliest and latest, a text's
  commonest values, true and false), runs (each block's durations), item-compare (a field among its peers).

### S5. Graph

Nodes and edges, each with measures; optional groups.

```jsonc
{ "shape": "graph", "kind": "process" | "dependency" | "wait_for" | "impact" | "service" | "lineage" | "...",
  "nodes": { "id": [...], "label": [...], "holds": [...], "health": [...], "fields": [{"name", "unit", "values"}] },
  "edges": { "id": [...], "source": [...], "target": [...], "relation": [...], "evidence": [...], "n": [...],
             "fields": [...] },
  "semantics": { "paths_real": false } }                 // columnar, as datasources/_frames.py checks it
```

- **Produced by:** SQL, two queries, nodes and edges (a panel may hold several queries, as today's query panel
  does); the `graph` generator (query/graphs.py: dependency, process, service).
- **Evidence:** materialization-states (a state graph: a chip a state, an arrow a move), items-graph (items and their
  relations), the `graph` query source.
- **Merged in:** the state machine of one materialization is a graph of `state` nodes and `move` edges (it is also the
  process model of one materialization: S8 scoped). One shape, two components can take it (C6, C11).

### S12. Points

One row an observation, X and Y both numbers (a dot an item: its cycle time against its size; one stock against
another, paired in time). `order: "time"` when the order is the content (a phase portrait).

```jsonc
{ "shape": "points", "order": "time",
  "x": { "type": "field" | "query", "label": "size", "unit": "" },
  "series": [ { "name": "took", "xs": [...], "values": [...], "times": [...], "ids": [...],
                "sizes": [...], "colors": [...] } ] }
```

- **Produced by:** the query engine's `x: {type: field}` (two fields of each item: query/points.py) and
  `x: {type: query}` (another query as X: two signals); a data source's `points` frame.
- **Evidence:** cycle-time (a dot an item); the old scatter and phase portrait (2026-11-22).

### S13. Response

How a system responds to its input, over frequency, and from a model its poles and zeros.

```jsonc
{ "shape": "response", "has": ["frequency", "system"],
  "frequency": { "hz": [...], "magnitude_db": [...], "phase_deg": [...], "re": [...], "im": [...], "coherence": [...] },
  "coherence_floor": 0.6, "method": "empirical" | "model", "poles": [[re, im]], "zeros": [...], "domain": "s" | "z" }
```

- **Produced by:** the `frequency` generator (query/frequency.py: an input and an output, or a goal's model).
- **Evidence:** the goal page's charts the README lists as not ported (step response, Bode, fit); goal-control's
  identified model.

### S6. Dynamics sub-model

The system dynamics view: stocks, flows, auxiliaries, information links, clouds, feedback loops with polarity, each
part with its reading. Today `GET /api/graph?view=dynamics` (dynamics.py `dynamics`, `finish`): nodes of kinds
stock, flow, auxiliary, system (boxed, with `quiet`), edges of kinds flow and information, `loops`. A stock's
significant residual is a flow of its own (`residual:STOCK`, `inferred: true`, its `rate` the residual per hour) to a
cloud, or from one, its pipes `inferred` too: drawn dashed with a hollow bow tie, "inferred: not explained by its
flows" (owner, 2026-11-30; DESIGN.md §5).

- **Produced by:** ergostat's model analysis (graph.py, dynamics.py, fold.py) from the model, its readings the
  latest values from PromQL. Not a SQL or PromQL query: the model is the source, asked as a model query `... | as
  dynamics` (5.1a).
- **Evidence:** diagram (view dynamics), feedback-loops, the Overview's reduced diagram.

### S7. Control sub-model

The Blocks view: sensors, controllers, valves, blocks, setpoints, signals, control loops (each with its goal and
what acts for it, by rung). Today `GET /api/graph?view=blocks` (blockdiagram.py `diagram`) and, for one goal,
`GET /api/loop-control`.

- **Produced by:** the model analysis, as S6, asked as `... | as control` (5.1a; `layout: row` reads each goal's
  loop from it: modelquery/control.py: the controller, then every block between it and its actuator in order, an
  actuator side by side with another said beside it (`beside`, drawn "AI ‖ classifier (narrow AI)"), the valve, `d`
  only the flows no valve moves (invariant 7), and another loop's valves into the stock apart, `others`).
  **Evidence:** diagram (blocks), control-loops, goal-control,
  goal-parts.

### S8. Process model

Materializations and their states, items' moves between them (counts, times), the materializations' since-when and the
states items are in now. Today `GET /api/graph?view=process` (process.py).

- **Produced by:** SQL over `transitions`, `item_list` and `materialization_steps` (C.0), written by the model query
  `materialization P | as process` with the materialization bound (5.1a); the layout is the component's. **Evidence:** diagram (process), diagram-materializations, materialization-states (one materialization).

### S9. Materialization schema

What a materialization is, as its definition declares it: not in the index's tables, so not in SQL today.

```jsonc
{ "shape": "materialization-schema",
  "materialization": "gap", "pattern": "gap/*", "key": ["repo", "number"], "system": "factory",
  "states": [ {"name": "open", "ord": 0, "finished": false, "group": "waiting"}, ... ],
  "fields": [ {"name": "priority", "type": "values", "values": ["low", "high"], "fold": "replace",
               "unit": null, "description": "...", "key": false, "computed": false, "from": null} ] }
```

- **Produced by:** the model views `model_materializations`, `model_states` and `model_fields` (C.0, built),
  joined in SQL with what the objects hold (`item_fields`). Appendix C.2 recommends the views over a generator.
- **Built** as the model query `materialization P | as schema` (modelquery/answer.py `as_schema`): the definition beside
  what the objects hold, from the item index (never the record), and the fields as a table's rows, so C1 draws it:
  `field`, `type`, `key`, `computed`, `declared`, `values` (declared), `filled` (objects that hold it), `distinct`,
  `empty` (objects with none: the nulls), `spread` (an S4 cell) and `commonest` (its two commonest values with their
  share, `staging 37%, batch 36%`; `each value once` when none repeats among many). Its id pattern is `pattern` (an
  answer's `id` is its query's). Every design's materialization page draws it as "Its schema".
- **Since 2026-12-16** (adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review): the same rows, plus `type word`, `held`, `fill`
  and `inferred`, drawn by C19 by default as a datasheet of the materialization's fields (each field its name and
  type's word on one line, "inferred" after it when not declared; then its description; then its values: the
  commonest, a range, or "each once"; then its fill, "192 of 794", only when not full; the key in the head, "12 items ·
  key question"). C1 still draws it when a panel names `kind: table` (the owner: "this is not a table").
- **Evidence:** materialization-fields, materialization-definition, item-list (its `show:` columns), item-fields (units,
  declared or not), the workbench.

### S10. Log

Time-ordered records of the record: events, each with its type, item, source, data, cause, and (for an item's
history) the move and the field changes it made.

```jsonc
{ "shape": "log",
  "events": [ {"seq": 9, "id": "e9", "time": 1764400000, "type": "gap.reviewed", "item": "gap/12",
               "source": "feed", "causedby": "e8", "data": {...},
               "move": {"from": "open", "to": "review"}, "changes": {"priority": ["low", "high"]}} ],
  "total": 412, "how": "from the index" }
```

- **Produced by:** the record (`events.db`, `eventquery.db`), through the event query: the third source (D3).
- **Evidence:** events, item-history, goal-decisions, goal-crossings, agent-runs (its recent runs), item-refused.
- **Why not a table:** each record's `data` is a document, runs of identical events fold, a record opens its own
  detail, and an item's history carries per-event diffs.

### S11. Document

Text in a format, or one JSON value.

```jsonc
{ "shape": "document", "format": "markdown" | "yaml" | "json" | "code" | "log-tail", "text": "..." }
```

- **Produced by:** a literal in the panel (a note); a text column of a one-row SQL answer (a goal's runbook, an
  agent's block as written, a materialization's definition); a block's own files, as the model query's readings `prompt`
  and `log` (round 5: D4's smallest form; the general `file:` source is not built).
- **Evidence:** note, agent-definition, agent-what, agent-log, materialization-definition, goal-runbook, item-fields,
  item-summary, agent-summary, materialization-summary.
- **Merged in:** the key-value document (an item's fields) was `format: fields`. **Moved out** (adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review):
  a thing drawn by its fields is a table row with its columns' facts, S2's *datasheet* profile, drawn by C19; S11 is
  text in a format only.

### 2.15 Which renderings each shape allows

The editor reads this matrix from code (`ergostat/web/ui/src/lib/forms.ts`: the families' registry, each family's
`shapes`, ported from the old panels.js and frames.js). It offers only the renderings the answer's shape allows;
when someone picks a rendering first, it says what shape that needs and how to ask for it (each family's `reshape`).

Since D9 (2026-11-30, awaiting the owner's review) the renderings are the component kinds themselves, and the matrix
is read per component (`lib/pivot.ts` `cannot`), with **the pivot rule** over it: every general component (`table`,
`stat`, `bars`, `time-chart`, `xy`, `distribution`, `heatmap`, `document`, `datasheet`) draws any table answer (S2) by defaults,
the first text or time column its category or X and the numbers its measures, and says in a quiet line what it
assumed; the special ones (`frequency`, `candlestick`, `spans`, `graph`, `log`, `transcript`, `decisions`, `diagram`)
say what they need instead: a table is drawn by `spans` only when it plays the *spans* profile (an item, a lane, label
or id, and a start and an end) and by `decisions` only when it plays the *actions* profile (an id and its verbs, or the
Inbox's fields that hold them).

| shape | renderings it allows |
|---|---|
| series | line (and area, stacked, step), bar, stat, table, histogram (of its values) |
| series with roles input and output | scatter, phase portrait |
| series with the candle roles | candlestick |
| table of one dimension | bar, table, stat (one row), line (a numeric dimension), datasheet (a row a thing) |
| table of two dimensions or more | table, datasheet (a row a thing); pivot it first for bar or line |
| table, profile *datasheet* | datasheet (first), table |
| materialization schema | datasheet (first: its fields), table (`kind: table`) |
| points | line, scatter, heatmap; phase portrait when time-ordered |
| distribution (bins) | histogram, bar; heatmap when over time |
| distribution (samples, quartiles) | box plot; histogram (samples) |
| response | Bode, Nyquist; pole-zero map from a model |
| graph | graph, heatmap (its matrix), table (its edges) |
| dynamics, control, process sub-model | the Dynamics, Blocks and Process diagrams |
| log | the event list |
| document | the document (text in a format) |

### Shapes considered and not kept

Candidates looked at, and where each went:

| candidate | verdict | why |
|---|---|---|
| state machine | merged into S5/S8 | a materialization's states and moves are a graph; at scale, the process model of one materialization |
| event list / log | **kept** (S10) | nested data, folding, per-event diffs |
| distribution / histogram | **kept** (S4) | nests in a table cell |
| single value with context (stat) | table profile *stat* | every stat kind reads as rows: label, value, unit, href, level |
| intervals / spans | table profile *spans* | lane, start, end, label |
| key-value document | merged into S11; since 2026-12-16 S2's profile *datasheet* | `format: fields` then; now C19 (`kind: datasheet`) |
| decision list | table profile *actions* | rows of `ergostat.inbox` items with a `verbs` column (D2) |
| points / scatter | **kept** (S12) | the server's own shape; scatter and phase portrait draw it |
| funnel / steps | table profile *steps* | an ordered table |
| frequency response | **kept** (S13) | the server's `response` shape |
| forecast fan, candles | merged into S1 | lo/hi roles; OHLC roles |

## 3. The components

Nineteen components: eight general ones (C1 to C8), the three diagrams (C9 to C11), the Inbox's decisions (C12),
the five chart families restored from 2026-11-22 (C13 to C17), the Transcript (C18, added 2026-11-29), and the
Datasheet (C19, split out of C8 on 2026-12-16, adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review), each with the options it had then. Each is named with
the shapes it takes, its options, and what it is built from today (its look is the existing component's, so the
"screenshot" of each is that component on today's page: the address given).

**As built (2026-11-29, evening).** A component is a panel kind whose panel is `{panel: KIND, query:, draw:}`
(spec/dashboards.py `DRAW`: each option's type and what it does; `DRAW_WORDS`: the words an option may be, checked at
load; `DRAW_OFFERS`, `DRAW_COLUMNS`, `DRAW_VIEWS`: what the editor offers), drawn by
web/ui/src/components/panels/kinds/general.tsx and components/general.tsx. The kinds are `table` (C1), `stat` (C2),
`time-chart` (C3), `bars` (C4), `spans` (C5), `log` (C7), `document` (C8), `datasheet` (C19), `diagram` (C9 to C11, by the view its model
query answers), `decisions` (C12) and `transcript` (C18); and C13 to C17, the chart families restored from
2026-11-22, each a kind of its own since D9 (2026-11-30, awaiting the owner's review): `xy` (C13), `frequency` (C14),
`distribution` (C15), `heatmap` (C16) and `candlestick` (C17), drawn by kinds/general.tsx `FamilyFrame` with the
families' code (charts/forms/), a kind of several families choosing one by `draw.form`. The `query` panel is gone
(spec/dashboards.py `DELETED`). Under each component below, **Built** lists its `draw:` options as `GET /api/panel-kinds` declares
them; an option named in the component's first list and not under Built is **[proposed]**, not built. What a panel
does when used (a click, a hover, a drag, a repeat, a live tail) is not a component's option but the panel's: the
behaviours B1 to B11 (5.5).

### C1. Table — takes S2, S3

The workhorse: most kinds become a table.

- `columns`: which, in order, each `{name, title, format, width, align, unit, none, lines}` (`none`: what an empty
  cell says, `–` unless given, `""` nothing; `lines`: a list cell a value a line, not dot-separated: a materialization's
  fold rules' `writes`). **Formats:** `text`, `number`
  (decimals, unit), `duration`, `time` / `ago`, `bar` (bar-in-cell, scaled to the column's most, or to `cap`),
  `segments` (a stacked bar of a distribution cell: items by state), `sparkline` (a series cell, or a second query's
  series matched to the row by `join`), `histogram` (a distribution cell: categorical when few values, buckets when
  numeric), `link` (to an item, materialization, agent, goal or dashboard: built by lib/hrefs.ts, never written by hand),
  `chip`: **removed** (DESIGN.md §8.1: no chips, a state is a word in a column; a dashboard naming it is a model error
  saying to write `text`), `rung` (an agent's rung: invariant 4), `json`, `actions` (the
  row's verbs as buttons: see *Actions are not queries* below).
- `group`: the pivot's hierarchy (S3), with `totals`; each group headed, collapsible.
- `sort` (a column, `-col` descending; `sortable: true` lets the viewer sort, asked again of the server when paged),
  `page` (`n`, server paging: `:n`, `:offset`), `search` (a box bound to `:q`), `caption` (a template filled from a
  one-row `head` query: C.2), `empty` (the words when no rows), `emphasis` (rows where a column is true: bold, or a
  level), `open` (a row's click: its link, or the side panel), `flex` (the column cut short with an ellipsis, its full
  text on hover; default the one of the longest words, `none` for none). A table is as wide as its content and no
  column wraps: each cell on one line, numbers right-aligned; one wider than its panel scrolls in its own box (owner,
  2026-11-29). A `histogram` cell is a strip of bars at the row's text height, no words under it; a hovered bar says
  its value and count (B10).
- **Built** (panel `table`): `columns`, each `{name, title, format, unit, to}` (`to`: the kind a `link` goes to:
  item, materialization, agent or goal), in the formats `text`, `number`, `duration`, `time`, `ago`, `share`, `bar`
  (scaled to the column's most, in grey), `histogram`, `list` (texts, each a plain word; round 6: a map or a list of
  maps in its words, a link pair `{text, to}` or a list of them as links; any cell holding a map says its key: value
  pairs briefly, in full on hover, never "[object Object]"), `link`, `rung`, `code`, `json`; a column's `text` (its words filled from its row, a template of 4.3's `says:`); `rows` (which query's
  answer is its rows, the others its caption's head), `caption` (filled from the head's one row: `{column}`), `key`
  (the head's column of the key fields, said first and large), `emphasis`, `empty`, `sortable`, `search` and `page`
  (B8: asked again with `:sort`, `:q`, `:n` and `:offset`), `flex` (54d0886ac), a link `to: system` (a system the page knows, its Overview; round 6). A row's click is the panel's `on:` (B1 link, B2 set, B3
  beside), which replaces `open`. Since c65dd0fd0: the formats `sparkline` (a series cell: the model query's
  `show R over window`, or a second answer by `join`; `range`, `style: bars`, `y.max` with a break; since 2026-12-05
  the column's rows share one scale from zero, so that they compare, a scale a unit when the column's `unit` names the
  row's (`unit: "{unit}"`; the heading then says *a scale a unit*), each cell's hover words saying its scale; no row is
  drawn on a scale of its own unless it is alone in its unit, and then its words say so), `actions` (the
  row's verbs as buttons, B7) and `indicator` (a goal against its target), and `group` with `totals` and
  `group_head` (rows under a heading per value, folding; since 2026-12-01 `folded: true`, each heading folded at
  first, saying how many rows it holds: a count by the group's columns, an agent's What it made, by materialization). Since 48cf3d214: `lines` (a list cell a value a line) and
  `none`. Since round 4 of phase 6 (2026-11-30): `finished: hide` (the finished items left out until shown, "N
  finished (their states) not shown · show": the query asked with `:finished`) and `address: true` (its sort, search,
  page and finished kept in the page's address, `sort=`, `q=`, `page=`, `finished=show`, so a link or a reload draws
  the same list; one such table a page); the pager says "1 to 25 of N" when the answer gives its total; a model
  query's `items` is paged, sorted and searched by the source (`:n`, `:offset`, `:sort`, `:q`, `:finished`), its
  answer carrying `total` and `hidden`. Since round 5 (2026-11-30): a column's `unit` may be `{COLUMN}`, the row's
  own (a goal's `unit` reading), and a number in a time unit kept in hours (`h`, `hours`) is said as a duration, in a
  `number` cell and an `indicator`'s value, setpoint range and ends alike (0.35 h: `21m`). Since round 6: `sizes`
  (with `page`: the viewer chooses the rows a page, `size=` in the address), a column `...` (the answer's other
  columns in its order, those named or said in another column's `text` left out: a query whose columns are not known
  when written, `its fields`), and its `flex` column never crushed below 160 px (the table scrolls). Since 2026-12-05 (approved
  by the owner as an option): `cut` (`{after: N or a column of the head query's row, its first number; label: words
  with the head row's {column}s}`), a muted dashed hairline after the first N rows with its words: a limit in a list,
  as a chart's setpoint dash (a goal's gap: its objects now, the rule at its desired level). Not built: the format
  `segments`, a link `to` a dashboard, `width` and `align`, a default `sort`. Since 2026-11-30: a `sortable` table not
  paged sorts its rows on the page as well (numbers as numbers, the empty last), so a heading's click sorts an answer
  whose source does not read `:sort` (SQL's, PromQL's).
- **Built from:** components/Table.tsx (DataTable), items.tsx ItemsTable, GoalsTable, the stays table and MiniHist
  in panels/kinds/stats.tsx, runs' DurHist. Seen at `/factory/qa/note` (the item list), `/goals`.

### C2. Stat tiles — takes S2 (profile *stat*), S1 (each series' last)

- `value` (a column, or a series' `last` / `max` / `median over the window`), `label`, `unit`, `decimals`, `of`,
  `href`, `level`, `spark` (a series cell, drawn small), `cap` (a bar of value against cap: a day's spend against
  its budget), `group` (tiles grouped under headings, a dim), `hide_zero` (a tile with nothing to show is not drawn:
  glance's rule).
- **Built** (panel `stat`): `value` (a column; none: the last), `label`, `of` (the line under each tile, filled from its row: a template of 4.3's `says:`), `unit`, `format` (number, duration, share
  or ago), `href` (a column of each tile's link), `empty`; a tile's click may set a variable (B2); `quiet:` honoured
  (nothing to say, not drawn). From S1: a query (or a list of them) answering series draws a tile a series, its value
  the last it read, its label the entry's `name` (a query of one series) or the series' own, its unit the series' or
  the entry's (v2's goal page: its signals beside the loop, y, e, d, v, u and AI today). A row's `unit` column is its
  tile's unit. Since round 4 of phase 6 (2026-11-30): `group` (a column: tiles under a heading for each of its
  values, in the order first met; a counted query's heading its entry's `group:`), `hide_zero` (a tile whose number is
  0 or none not drawn; none left: `empty`'s words, or with `quiet` not drawn), `count` (`true` or a list of query ids:
  each counted query one tile, its number how many rows it answers, its words the entry's `name:`, its link the
  entry's `href:`), `cap` (a column or a number: a thin bar of the number against it, "of CAP" under it, over it "over
  its cap of CAP" in red with the words), `segments` (a column of `{state, n, finished}`: a thin bar a part a state, as
  wide as its count, the finished lighter) and `to` (what `href`'s column names: item, materialization, agent, goal, path
  or dashboard); a stat of several table queries draws every query's rows. They replaced the `glance` kind. Not
  built: a series' `max` / median, `decimals`, `level`. Since 2026-11-30 (ported from the old stat family): `spark` (a
  column of a series cell, drawn small in ink under the tile's number; from values over time, `spark: true`, each
  series' own over the window; since 2026-12-05 the tiles' sparklines share one scale from zero, a scale a unit).
- **Built from:** overview.tsx TileView and StatesBar, PanelView's `stat` form. Seen on `/overview` (At a glance).

### C3. Time chart — takes S1

- `style`: `line`, `step`, `area`, `stacked`, `bars` (over time), `points` (a dot each: cycle time).
- `split`: by `role` (levels and rates are never one plot: each its own pane, headed with its unit, as the chart
  kind does now) or by `unit`; `legend` (with `last`, `max`); `y` (min, max, log); `band` (a region shaded from two
  values or a one-row query: a goal's setpoint and tolerance); `fan` (lo/hi roles); `marks` (times marked from a
  table: crossings); `coarsen` (buckets summed so at most N are drawn: materialization-arrivals' rule).
- **Built** (2026-11-29, bddfd3694 and 7de52ba1c, the component sheets' options v1 to v3 use; panel `time-chart`,
  lib/timechart.ts):
  - `style` (`line`, `smooth`, `step`, `area`, `stacked`, `bars`, `points`; none: levels step, rates a line, counts bars);
    `stacked` is a stack since round 6 of phase 6 (2026-11-30): its series drawn on one another from zero as a
    cumulative flow diagram (the first on top, the last at the bottom), each band between its own top and those
    under it in a grey of its own with a hairline edge, the legend's key that grey, the readout each one's own value;
    several bar series unstacked stand side by side in each step, each its grey;
  - `stack` (`stacked`: a pane's series each on the ones before it; `percent`: each step's share), `nulls` (`gap`,
    `connect`, `zero`), `points` (`always`: a dot at each value of a line) and `width` (a line's px), ported from the
    line and bar families (D9);
  - `split` (`role`: each kind, level, rate or count, its own pane; `unit`: each unit its own pane too; each pane
    headed with its unit: a model query's level series carries its stock's declared unit; since round 6 of phase 6,
    `series`: each series its own pane, headed with its name, unit and value now: an item's numeric fields, a chart
    each);
  - `range` (round 6: `window`, none, the page's window; `series`: the times its series hold, first to last, a bar's
    half step beyond each end, the axis in dates past a day: one item's own life, its numbers' changes and its events'
    buckets, not the window; Story 5: `{query: ID}`, the times that query's rows cover, first start to last end, so a
    Spans panel of the same rows, `range: spans`, and the chart share one axis); a stacked bar's grey is its legend's
    key, and a count's legend says its total;
  - `series` (`{ID: {style, dash}}`: a query's own drawing; lines in ink told apart by dash, never by hue);
  - `legend` (`end`: each series named with its value now at its line's end; `below`, with its last; `none`);
  - since round 6 of phase 6 (2026-11-30): a pane in seconds (a query entry's `unit: s`) headed "durations", its scale
    and readout said as durations (4m, 2h 10m); `band.label` (the words it is named with, built beside this round: `median`; none:
    `setpoint N`); `steps` (2 to 1000: how many steps its queries ask the window in, none 120; a cycle time asks 1000, so
    items finishing close together are each a dot);
  - `y` (`{min, max, clip}`; `clip`: `p95`, `outliers` or a number, a value above it cut with a break and named under
    the chart; `outliers` is above the far fence, q3 + 3 IQR, of the values read, so the zeros before the record
    starts do not count: the collectors' 6 h backfill is cut so);
  - `band` (a setpoint a muted dash, or two values shaded: `{query, value, values, on}`);
  - `marks` (`{query, label, delta, emphasis}`: times from a query's rows as muted dashes, with the series' change
    across each; Story 5: `query` one or a list, `label` a column or a list (the first a row has), `emphasis` a column
    whose true rows are marked in full ink, solid, their words in ink: a bad event; a click follows its id with `on:
    {click: link}`);
  - `mode: response` (panes y and r, r dashed and the band where the goal is met shaded; e = r − y and u on one time
    axis, each with its symbol, value now and scale) with `u` (`{style: impulses, effort: ID}`: a dot a change made,
    a hollow dot a run that made none, over the effort bar of its runs). The model query `goal g | show r, y, e, u |
    as series` answers each its role, r with its band and u with its runs;
  - `limits: xmr` (the centre line, the mean, and the natural process limits, mean ± 2.66 × the mean moving range; a
    point outside drawn open and named) with `exclude` (`{first: N}` or `{query: ID}`, and `say`: a named special
    cause left out of the limits and drawn off the scale);
  - `empty` (text, or `{say, head}` filled from a one-row query: "not measurable yet" in grey, never as failing).

  A query entry's `kind`, `role`, `unit` and `name` say how it is drawn, never what is asked. On a shared axis (B5)
  a hovered time is a crosshair; a drag sets the window (B4); a series' name may set a variable (B2). Not built:
  `y.log`, `fan`, `coarsen`, a legend's `max`.
- **Built from:** charts/Plot.tsx and Chart.tsx (uPlot), FlowChart.tsx (stacked states). Seen on `/overview` (its
  stocks, its flows).

### C4. Bars — takes S2 (category and measures; profile *ranges*), S4

- `category`, `value` (one or several, `stacked`), `range` (`[lo, hi]`: the median solid, the 90th percentile
  lighter), `mark` (one value marked on the bar: an item against its peers), `orientation`, `format`, `count` (a
  column said beside each bar), `top` (the N largest), `histogram` (an S4: a bar a bucket or a category).
- **Built** (panel `bars`): `category`, `value` (one column), `range` (two columns: solid to the first, lighter to
  the second), `format` (number, duration or share), `columns` (said beside each bar: what `count` was to be; each a
  column's name, or `{name, title, format}` in its own format: a state's objects now as a number beside its median and
  90th as durations), `sort` (`value-desc`, `value-asc`: ported from the bar family, D9),
  `hover` (`{column}`), `empty`; bars in greys; a bar's click may set a variable (B2). Since round 6 of phase 6
  (2026-11-30): `mark` (a column's value marked on each bar, a tick in ink, each bar then scaled to its own row; a row
  whose mark is past the range's second in amber: one item's time in a state against its peers', which replaced the
  `item-compare` kind) and a beside column's `none` (what an empty cell says). Since 2026-12-04: a beside column's
  `unit` (as the table's: `USD`), and the category's own entry in `columns` (`{name: parent, title: parent}`) its
  heading only; each bar scaled to the largest however small (a sum of cents was drawn against 1). Not built: several values and
  `stacked`, `orientation`, `top`, `histogram`.
- **Built from:** charts/Bars.tsx, StayBar in stats.tsx, costs' TopBars. Seen on a materialization's page (Time in each
  state).

### C5. Spans (timeline, Gantt, band) — takes S2 (profile *spans*)

- `lane` (a column, or `{column, link}`; one lane: a band), `start`, `end` (null: open, drawn to now), `label`,
  `emphasis` (a true column's spans in full ink, the rest lighter: it replaces `colour`, since a hue for data is not
  allowed: DESIGN.md §8.1), `range` (the window, or the spans' own), `open` (a span's click), and (2026-11-29, the
  component sheets) `lanes` (kept when empty), `still_open` (outline or dashed), `now`, `label_at` (inside, after,
  auto, hover); a span whose start is its end is a tick.
- **Built** (panel `spans`, bddfd3694): every option above but `open`, which is the panel's `on:` (B2 set, B3
  beside), with `hover` (`{column}`) and `empty`; `range: window` takes the page's window and the time axis it shares
  with a Time chart (`axis: share`, B5); a drag across it sets the window (B4).
- **Built from:** charts/ItemCharts.tsx StateTimeline. Seen on an item's page (Its states over time). Also draws the
  Timeline the old page had (not ported: README).

### C6. Graph — takes S5

- `layout` (`layered` left to right or top to bottom: ELK), `node` (its label, a measure shown in it, its style by
  kind or flag: `chip` for states, faded for not reached, double-boxed for finished), `edge` (its label from a
  measure: a move's count), `counts` (with or without numbers), `select` (a node's click: filters a list bound to it,
  or follows its link).
- **Built** (panel `graph`, c65dd0fd0): `layout` (right or down), `node` (`{label, value, finished, faded}`: the
  fields drawn), `edge` (`{label}`), `counts`, `select` (`{set: VARIABLE, from: id or label}`, B2; none: a node
  follows its link, a state's list), `empty`. Fed by the model query `materialization P | moves | as graph` (a state a
  node with its items now, a move an edge with its count and the median time before it, the arrivals); it replaced
  the `materialization-states` kind (round 2 of phase 6). A materialization's states as a map are drawn by C11 from
  `materialization P | as process`.
- **Since story 9** (2026-12-02, docs/stories/09-how-do-my-kinds-of-things-relate.md; the owner: "every recommended
  answer"): boxes and an edge's words, for an entity-relationship diagram of `$system | where kind = materialization |
  associations | as graph`: `node.lines` (a box: lines of words under its name, each a template over the node's
  fields), `edge.text` (an edge's words, a line each, templates over its fields; drawn with counts off too),
  `edge.ends` (`{from: FIELD, to: FIELD}`: words at each end, beside the node they count: the multiplicities),
  `edge.dashed` (a field: true, or the word inferred, drawn dashed), `edge.link` (a field holding the address an
  edge's click follows) and `group` (a field of the nodes, or `group`, the answer's own: each group's nodes boxed
  together under its name). Boxes are joined square, each line leaving and entering a box's side at a place of its
  own; an edge of a node to itself is a loop over its box. S5's fields may hold words (`type: text`). The answer's
  `said` lines are drawn under it.
- **Since 2026-12-16** (the owner, on the writers graph): pointing at an edge lights it and its two nodes, at a node it,
  its edges and its neighbours, in the interaction accent, the rest faded (as the diagrams trace a line), leaving
  restores it; `node.rung` (a field holding an agent's rung; none: `rung`, when the answer carries it, as `writers`
  now does): a node with one is an agent's block, drawn in the Blocks diagram's ink with its rung's word small before
  its name, one without (a kind of thing, a state) a plain box; an edge's words placed on its own line where they
  overlap no box, no other edge's words and no end's words, and as few other lines as can be (its place as drawn
  first, else the nearest better place along the line, over or under it, either side of it).
- **Since 2026-12-16, the ERD** (adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review;
  [record-shape.md](bible/proposals/record-shape.md)): `node.datasheet` (`{of: fields, fields: N}`): each box its
  kind's datasheet (C19): its name and facts, two lines of description, up to N fields (6), each its name, its type's
  word and what its items hold; "▸ N more fields" opens the box in place over the graph as a fold that does not grow
  the solved panel (capped, with its own scroll; chosen over telling the solver the opened size). Relation fields leave
  the box and become its edges. Written in the query as `as graph nodes as schema` (or `nodes as datasheet`) on
  materializations; it is also the default drawing of `associations | as graph`. The edges carry the fan-out: "4 → 12"
  (parents linked → children; "8 of 12 → 793" when not every parent links) and "3 each (2–4)" (the median a parent
  and its range; "1 : 1 each" one-to-one). `edge.orders` (a field; empty: the edge does not decide the layers and is
  drawn where its ends fall: a one-to-one). The layers come from the relations' declared `precedence:` and their N:1 or
  1:N direction (the kind a relation names first); the writers' first events are only a tie-break, given to the
  layout as input order, never a pinned position (invariant 14). `node.lines` stays for a plain box of words.
- **Built from:** components/StateGraph.tsx and items.tsx MaterializationGraph. Seen on a materialization's page (Its states),
  and the Diagrams page (How they relate).

### C7. Log — takes S10

- `fold` (runs of identical events folded), `detail` (a click opens the event beside the page), `changes` (each
  event with the move and the field changes it made: an item's history), `page` (server paging, `after` for what is
  new: a live tail), `filter` (the filter bar: the query box, unexplained only, the scope's words, show runs).
- **Built** (panel `log`): its query the event query's text (`query: {events: QUERY}`, D3, through the record's
  index: eventquery.listed) or a model query answering `as log`; `fold` (runs of identical events one row, opened
  beside the page), `compact` (without its item and source columns), `empty`; the panel's `live: true` is its live
  tail (B11). A query naming a variable not chosen yet says so ("Nothing chosen yet: $session"). Since c65dd0fd0:
  `filter` (the filter bar: the query box, unexplained only, the scope's words, show runs) and `changes` (each event's
  move and field changes, for one item's events). Since round 4 of phase 6 (2026-11-30): `page` (1 to 500 events a
  page, newest first, with Prev and Next: an event query asked with `n` and `offset` through the index, a model query
  with the page's `n` and `offset`); one item's events in a model query (`item I | items | events`) are its history,
  the events its materialization folds into it with each one's move, changes and refusal, the transcript lines a `where`
  leaves out counted (it replaced the `item-history` kind). Since round 7: `{events: ""}` (no query of its own: the
  record's newest events, the agents' runs and the AI sessions' lines left out, as `ergostat event` lists them),
  `filter`'s `remotes` (each of the model's remotes a link: its events, read there, in the log's place), `address`
  (an event query's filter kept in the page's address, `q=`, `runs=1`, `remote=` and the scope's `match=`, `about=`,
  `item=`, `machine=`, `from=`, `to=`, `window=1`, so a link opens the same view; its runs the agents' runs' events)
  and `read` (the line saying how the query was read: matched, shown, through the index or scanned, capped, dropped,
  how long); it replaced the `events` kind (the Events page; the Query page on the events source since 2026-11-30, docs/stories/02-query-page.md). Not built: `detail` apart from the fold. Since Story 4 (2026-11-30, docs/stories/04-item-work-log.md; the owner: "all as recommended"): a **work log**,
  a model query's events of several items (`item I | items | with runs | with sessions | events`), drawn by `changes`
  as one history, each row's `via` at its right, a session and a run a row each; `open` (`{session: transcript,
  run: log}`: a session's row opened in place to its conversation, drawn by the Transcript's own code, C18, and a run's
  to its log's last 15 lines, C8's log-tail, each asked by the panel as a model query of that one row, never by the
  component) and `order` (`newest`, the default, or `oldest`, as a diary reads). It leads every item page.
- **Data:** the event record, the third source (D3). **Built from:** components/events.tsx EventsTable, recordEvents.tsx, itemParts.tsx ItemHistory. Seen on
  `/query?source=events`, an item's page (History).

### C8. Document — takes S11

Text in a format. Since 2026-12-16 (adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review) a thing drawn by its fields is C19, the
Datasheet: `format: fields`, `layout: row`, `arrange: shape` and the page's head (`crumbs`, `heading`, `kind`, `name`,
`trail`, `columns`, `under`) moved there. The old `kind: document` with `draw: {format: fields}` is read as a datasheet
(with `arrange: list` when it said no arrange, layout, crumbs or heading).

- `format` (markdown, yaml, json, code, log-tail), `fold` (shown when asked: "As the model defines it"),
  `lines` (a log's tail: the last N).
- **Built** (panel `document`): `format` (markdown, yaml, json, code or log-tail), `column` (the column holding the
  text), `rows` (the query of its text; the others a diff's other side), `fold`, `empty`, `diff` (`{against: a query
  id or a column of the same row, context: all or N}`): each line added (+) or taken out (−) marked in the margin, the
  added on a grey wash: a model change's draft against the model as written, and the Inbox's change drawn the same
  way. Since round 5 of phase 6 (2026-11-30): `format: log-tail` (a log's end, in mono) and `lines` (1 to 1000 lines
  drawn, the rest behind "Show all N lines": a log-tail's last N, any other text's first N); an agent's log's end is a
  document of its block's reading `log` (it replaced the `agent-log` kind). `text` (`draw: {text: ...}`: the
  document's own words, in its format, Markdown when none; it asks no query, and a query beside it is a model error),
  the smaller change of the two for a literal (it replaced the `note` kind). `quiet:` honoured.
- **Built from:** Markdown.tsx (Markdown, Code), JsonValues.tsx. Seen on an agent's page (the end of its log).

### C9. Dynamics diagram — takes S6 · C10. Blocks diagram — takes S7 · C11. Process map — takes S8 (and S5)

The three diagrams (invariant 9: the diagram is primary). Custom by nature: their shapes are ergostat's own
sub-models, drawn as each discipline draws them (docs/MODELLING-WELL.md).

- Shared options: `system`, `compact` (flows or signals alone, ergostat's own subsystems left out), `controls`
  (views, the system drawn, zoom, export), `legend` (**[proposed]**: how to read it, drawn with it: replaces the
  `legend` kind), `goal` (Blocks: one goal's loop: replaces goal-control's drawing), `materialization` (Process: one
  materialization).
- **Built, shared** (panel `diagram`, a2954fdd0): its query is one model query (`query: {model: TEXT}`, 5.1), and
  the view is what the query answers (`as dynamics`, `as control`, `as process`); a diagram still written with
  `address:` is a model error that names the model query to write. `system` (the query's `$system`), `compact` and
  `controls` are the panel's parameters. `goal` and `materialization` are the query's steps (`goal g | as control`,
  `materialization p | as process`), not options. Its `draw:` options are offered by the view its query draws
  (`DRAW_VIEWS`). `legend` (round 4 of phase 6, 2026-11-30: `true`, under the drawing "How to read the stock and
  flow diagram / block diagram / process map" and the view's marks, each with its meaning; with `controls: true` the
  view the address names) replaced the `legend` kind. A panel's `views:` (any panel's key) draws it only beside those
  of the address's diagrams: the lists beside the Diagrams page's drawing.
- **C9's own** (5ac040724, a87a77bd9; the sheet K-Dynamics, v1's proposals 2, 3 and 9). Always: the readable stock
  and flow (a stock's name and its level with its unit muted, its goal's setpoint a short line under; double-line
  pipes with a filled head; bowtie valves; each flow's label under its valve: its name, its rung word and block,
  "program block ec2-feed", its rate; information links in the lighter ink with their sign). Options: `layout`
  (`chain`, none: the stock-and-flow chain as Sterman and Vensim draw it (chain.ts, deterministic, no ELK): the main
  chain, the longest path of stocks joined by flows, on one row at a fixed pitch, wrapped at the width with each row
  turning back; side chains on rows of their own; inflows from clouds stacked left of the first stock, the last
  stock's outflow on along the row, every other cloud flow down from its stock; a flow that skips stocks or goes back
  under the row; information links orthogonal outside the chain, above going forward, below going back, never across
  a stock; a goal's auxiliaries in a band over their stock; no label over another; `snake`: the same, wrapped at
  `per-row` stocks (4)), `loops` (the feedback loops marked ↻, by name, tag or goal, or `all`: its tag, its name
  muted, inside the loop it names), `subscript` (`{flow: NAME, by: source}`: an SD array, a pipe a source of the flow's events,
  each `NAME[source: VALUE]` with its rate, read by the model query itself from the item index, never the record;
  `by:` anything else is refused at load), `pending` (a dashed frame with words for each materialization that counts no
  stock or flow yet, and, with the whole of a system drawn, each materialization still being drafted: an
  `ergostat.unexplained` item not yet explained or ignored whose source is a block drawn, saying what it is doing,
  its name a link to it; never drawn as failing), `levels-only` (Level 1: the stocks and their levels alone, a stock
  named without its chain's prefix, its full name on hover), `per` (min, h or day: every flow's rate in that one
  unit, the number and /UNIT alone, so a diagram says one rate unit). `spark: level` (design v5: each stock's level over the window drawn under the chain at its x, stepped in ink, its range and value now in 11 px; from the answer's own points).
- **What moved, C9 and C10** (owner, 2026-12-02: "when we do show numbers, can we do something to show which parts
  are active?"). Not an option: while a drawing shows its numbers (Dynamics always; Blocks with Values on), a part
  where nothing moved in the page's window is drawn in the muted grey (`--ancillary`), still legible and in place,
  and the rest in ink: de-emphasis by tone, never hue (DESIGN.md §8.1). Pointed at or chosen, it is ink again.
  Active: a flow that moved anything; a stock whose level changed or that holds something; a block that ran, is
  running or decided; a sensor that read; a goal whose error is not 0 or that is off; a disturbance whose rate is not
  0; a wire or connector whose ends both are, or whose signal moved. Not known (nothing read) is active: what is not
  measured is never greyed. Each node and edge of the answer carries `active` (activity.py, from the snapshot of the
  window the numbers are read over); the legend says "grey: nothing moved in the window". With the numbers off, the
  drawing is as before.
- **C10's own** (ebd9374ee; the sheet K-Blocks, v2's Proposal 1): `layout: row` (each goal's loop as one textbook
  row, r → Σ → controller → actuators → Σ ← d → process → y, the sensor on the return path below, the same geometry
  for every loop; `system`, none: the whole control system as the Diagrams page draws it), `values: live` (each
  signal's value under its wire: r, e, u, v, d, y, yₘ; `none`: the symbols alone. A loop row's default is none, except on the Query page (its one answer and the bare slice's Control section), where every control diagram, rows included, starts live (owner, 2026-12-03); a row has its own Values button too, kept per viewer as the whole diagram's is. The
  whole diagram's (owner, 2026-12-02: like the stocks diagram) is live: each named wire's value now small and grey
  under its symbol, a disturbance's and an output's under theirs, the layout leaving room (r the setpoint, e = r − yₘ,
  y a level with its unit, yₘ the last reading with its age on hover, u a block's runs going or the rate it moves, d a
  rate; a value not known says nothing), read from the answer's own `signal.now` (blockdiagram.py `reading`); the
  canvas's Values button, beside Fit, turns them off or on for that diagram (`aria-pressed`), kept in the viewer's
  browser over the panel's default; off is the textbook drawing alone, as before), `live` (a block working now
  drawn heavier), `mark` (the current step of a stuck or correcting loop, heavier with its word: `true`, where its
  steps say, `{part, says}`, or `{stops: off}`), `notes: stuck` (one line under the loop: where it is stuck or what it
  is doing); `compact` draws the sums, actuators and stock alone. A goal nothing acts for has a dashed controller,
  "nothing acts for it"; a process that is not a stock is "P, not identified". Status by weight and words, never
  colour, with one exception the owner allowed (2026-11-30, Story 3's question 1): with `mark: {stops: off}` the one
  part where a stuck loop stops says its word for what stopped in red ("stops here: failed"; failed, never ran,
  capped, not run), a quiet step's in amber ("waiting for you", "nothing produced", "sent back"), always with its
  word; everything else on the drawing stays ink. The word
  inside each block's box is its `function:` (the model's, one short verb: "draft", "test", "review", "write"; owner,
  2026-11-29), else a built-in's law, else guessed from its name; the row says which (`fn_class`: literal or
  computed).
  **What is written inside a block** (owner, 2026-12-04, [block-symbols.md](bible/proposals/block-symbols.md);
  **[accepted, not built]**): one mark per block, decided once on the server and drawn alike by the whole diagram and
  a row: its law as the textbooks write it (the *z*-form when sampled), a sketch of a nonlinearity (the relay with its
  band, saturation, a lookup's own table), else its operator (*f*(·), *f̂*(·), *f*(*x*, ·) with reset and *x*₀ for a
  resident, Σ *f*(*e*ₖ) for a block that integrates), with its source (declared, identified, structural); the mark on
  top and the `function:` word small beneath it in the box, the name and rung under it.
- **C11's own** (efdca648e; the sheet K-Process, v3's proposals 1 and 4; spec/dashboards.py `DRAW_DIAGRAM`):
  `node {wip, median, tokens}`, `tokens_most`, `counts`, `times`, `hide_unreached`, `grid`, `value_stream {steps,
  suppliers, owner, queues, bottleneck, ladder, sources, written}`, `exceptions`, `empty`. Any of them draws the map
  on a fixed column grid (components/diagram/processGrid.ts): short names in the boxes, the full name on hover, counts
  in the gap above each line, a finished state double-ruled. Each row is its main path (the declared states in order)
  and its common exceptions alone (`exceptions`: the bypasses and returns carrying at least 2% of the row's arrivals,
  the 3 largest; `all`: every one), each said in words ("43 pending → deprovisioning") in a strip outside the row;
  the rest summed in one line under it ("and 22 rarer moves, 31 items"). One item's map (`item I | as process`,
  Story 5's G1) carries its own `path` in the answer (its states, its moves, where it is now): its states and moves
  in ink (a move it made always drawn, however rare), the rest in the lighter tone, the state it is in now ringed;
  data, never an option. A click on a state may set a variable (B2);
  an item named in a state is a link (B1). The value stream's `sources` box stands before its steps (the collectors,
  their events in the window and a minute) and its `written` box after them (the model's own materializations, each its
  objects and the events it took); its lead-time ladder runs across every step an item reached (the waits on the upper
  line, the work on the lower, 0s said), an open item's steps ahead dashed, a rung's words `ladder: {label}` from its
  item's fields. Their numbers are the materialization's readings (model query 5.6) in the `as process` answer:
  `states`, `ladder` (each stay with its item's `fields`), `blocks`, and for a map of ergostat's own materializations
  alone `sources` and `written` (the index's counts, never the record). `drop where internal` leaves ergostat's own
  materializations (`ergostat.*`, `session`) out of a system's map. `source: try` is
  not built: a change records its draft's body, not its try's states and moves, and folding the draft again would
  read the record.
- **Built from:** components/diagram/ (DiagramCanvas, the three drawings, ELK, libavoid; dynamicsDraw.ts, chain.ts,
  Blocks.tsx, processGrid.ts). Seen at `/diagrams`.

### C12. Decisions — takes S2 (profile *actions*), drawn once per entry (owner, 2026-11-29)

What waits on the owner (the Inbox). A query answers the inbox's entries as a table (a row an entry, over
`ergostat.inbox`'s items); the panel is **repeated by** its rows (the old page's *repeated panels*, by a variable or
a query's rows: restored with this component), and the Decisions component draws one entry. Its fields, in the
structure the owner asked for: **type** (what kind of decision), **subject** (what it is about), **verb** (what is
asked: approve, accept, deny, done), **change** (what it would change, with its diff), **evidence** (what was found,
and by whom: the first two shown, the rest a click away), **from** (who or what asks), **age**, and its **action
buttons** (the row's `verbs`, answered as *Actions are not queries* below says).

- **Built** (panel `decisions`, preset `inbox-decisions`): `answer` (the action set: `inbox`, the one in
  spec/dashboards.py `ANSWERS`), `empty`, `why` (a column of the row said under the title, "why: ...": the `inbox`
  step's `root`, what holds the goal the entry is about; the owner, 2026-11-30), `link: entry` (the title opens the
  entry's own page, `/ergostat.inbox/KIND/KEY`: Story 3); a decision a row, flat between hairlines (no card): type, subject, the change
  with its diff (drawn as C8's `diff`), the evidence, who asks with its rung, its age, and buttons naming their
  object; alike requests folded with Deny all; the list holds still while read. Repeating is the panel's `repeat:
  row` (B9), no longer a `draw:` option (3543c595f).
- **Built from:** components/Decisions.tsx. Seen at `/inbox`.

### C13. XY — takes S12, S1 (two signals), S2 (two measures)

The old `plots-xy.js`: a **scatter** (`size`: a point size or a numeric field whose area it shows; `opacity`;
`trend`: none or linear, its slope and R² said; `color_by`: series or a field) and a **phase portrait** (one signal
against another in time order: `direction` marks, `fade` older points, `markers` for start and end, desired levels
dashed). Also the line whose X is a number, not time (`style` linear, smooth, step-after, step-before, step-middle;
`fill`; `stack`; `points`; `nulls`).

- **Built** (panel `xy`, D9): `form` (`scatter`, `phase`, `line`), `x`, `y` (a table's columns; none: its first
  number and the next), `size`, `opacity`, `trend`, `color_by`, `direction`, `fade`, `markers`, `style`, `fill`,
  `stack`, `points`, `width`, `nulls`, `unit`, `empty`.

### C14. Frequency — takes S13

The old `plots-freq.js`: a **Bode plot** (magnitude in dB over phase in degrees on one log frequency axis;
`coherence`: shade, hide-low, off; `phase_wrap`: unwrapped, wrapped), a **Nyquist plot** (equal axes, the unit
circle, the critical point −1, arrows the way frequency rises; `unit_circle`, `mirror`, `coherence`) and a
**pole-zero map** (the s-plane with its unstable half shaded, or the z-plane's unit circle). An estimate where
coherence is low is shown as unreliable, never dropped quietly.

- **Built** (panel `frequency`, D9): `form` (`bode`, `nyquist`, `pole-zero`), `coherence`, `phase_wrap`,
  `unit_circle`, `mirror`, `empty`.

### C15. Distribution — takes S4, S1

The old `plots-dist.js`: a **histogram** (`bins` auto (Freedman-Diaconis) or N; `cumulative`; `normalize`: count,
percent, density; `stack`) and a **box plot** (`whiskers`: tukey, min-max, p5-p95; `outliers`; `orientation`;
`violin`: a kernel density of the same values).

- **Built** (panel `distribution`, D9): `form` (`histogram`, `box`), `value` (a table's column; none: its first
  number), `by` (a box for each of its values), `bins`, `cumulative`, `normalize`, `stack`, `whiskers`, `outliers`,
  `orientation`, `violin`, `unit`, `empty`.

### C16. Heatmap — takes S12, S4 (bins over time), S5 (its adjacency matrix)

The old `plots-heat.js`: points counted into cells of X by a binned Y, or a histogram's buckets over time (the
latency heatmap: each bucket a row labelled by its bounds), or a graph's adjacency matrix; its scale in a margin
(`y_bins`, `scale` linear or log, `palette` sequential or diverging, `empty` blank or zero).

- **Built** (panel `heatmap`, D9): `x`, `y`, `y_bins`, `scale`, `palette`, `empty`, `unit`.

### C17. Candlestick — takes S1 (candle roles)

The old `plots-candle.js`: each bucket's open, high, low and close (`style`: candle, ohlc-bar, hollow; `volume`: a
count pane under it; `up_is`: good or bad).

- **Built** (panel `candlestick`, D9): `style`, `volume`, `up_is`, `unit`, `empty`; its query asked as candles
  (lib/forms.ts `ask`).

### C18. Transcript — takes S10 (profile *transcript*) (owner, 2026-11-29)

An AI session's record as a conversation: the `claude.*` events of one `session` item (transcripts.py), threaded by
`causedby`. User and assistant messages as markdown; each tool call one line (the tool's name, then its command or
key argument in mono), opening to its input JSON; a result cut to `cut` lines with "Show all N lines"; thinking
folded to one line with its tokens; a right margin per turn of its number, tokens in and out, and cost; a live tail
while the session runs. Not C7 with options: a turn is several records, a call is paired with its result, the text is
markdown, and the cost is per turn.

- Options: `fold` (`tools`, `thinking`), `cut`, `margin`, `live`, `controls` (Expand all, Show its thinking, Raw
  JSON), `links`, `who`, `order`.
- Scope: `$item`, the session the address names (its own page, `session/...`). A table of a block's sessions opens
  that page (B1: `on: {click: link}`), never a Transcript beside the list (the owner, 2026-11-29).
- Uses: every AI block's sessions (drafter, model-reviewer, modeller, redesigner, improver), and a person's own
  `claude` sessions run as agents. The sheet: the component sheets' Transcript (2026-11-29).
- **Built** (panel `transcript`, fecfc03d9; components/Transcript.tsx): `fold` (`{tools: line | open | hidden,
  thinking: folded | shown | hidden}`), `cut` (none: 6), `margin` (turn, tokens_in, tokens_out, cost, time; none: all
  but time), `controls` (expand, thinking, raw, follow), `links` (`ids`: ids of known kinds in the text are links;
  `none`), `notes` (`shown` | `hidden`; none: shown: a margin of sidenotes between the conversation and the turn's
  numbers, each level with what it is about (Tufte; on a phone, folded back under it; the owner, 2026-12-05: "as a
  margin to the right or left of the message, they are annotations on the message"): an item, a link to it, how it was
  linked, and the fields it changed, `field  before → after`, folded from the events, plain small text. How
  (ergostat/chatnotes.py; every note says it): **by id**, exact: a call that asked for an action (its `tool_use`, the
  id Claude Code sends in the call's `_meta`) and what its command recorded (`causedby` its request,
  `$ERGOSTAT_CAUSE`); a Bash, Edit or Write call whose object (claude_objects.py, keyed by the call's id: the file,
  test, commit, branch or pull request it touched) is an item or is what an item's field names, or whose command or
  path names an item's id; a resident's status line whose claim was made by that message (the claim's `said_in`, the
  message's id), with the item's hold in that claim's run (the lease taken on it, or the turn that held it); an
  answer, the message it answers; **held**, a frame: what the session held while a stretch of its turns ran (a
  resident's turns, a run's leases), a hairline down the margin the length of the stretch, the item and its holder
  where it begins, never a change (the owner: "a very good heuristic"); **seen afterwards**, inferred: a change to a
  call's item no id joins to it, recorded within two minutes after it; **refers to**, inferred: what a message's
  words refer to, from the text linker (`ergostat/chatlink`, another's work; none, nothing). The inferred in italic
  (invariant 11); `notes: {shown: true, correct: true}`, the action set `correct`: an inferred **refers to** gains
  `right · not this` on hover or focus, plain muted words; said right it is upright, `refers to, you said` (declared),
  said wrong its line goes with `undo` in its place until the page is left; each word one `ergostat.textlink.corrected`
  event about the session, the viewer's (`POST /api/textlink/correct`), the linker's truth (source d); built
  2026-12-06 at the owner's yes, [textlink-correct.md](bible/proposals/textlink-correct.md)), `who`
  (`{user, assistant}`: the words for each role), `order` (oldest or newest first), `empty`, `send`
  (`{about: agent | item | session, placeholder, when: running | always}`: a plain box under the conversation whose
  words are the owner's message about the page's thing, `POST /api/message`, delivered to its running session as its
  next turn; built minimal 2026-12-04 for stories 13 and 14, its proposal
  [transcript-send.md](bible/proposals/transcript-send.md)), `height`; **with `send:` it is a chat** (approved with
  [dialogs.md](bible/proposals/dialogs.md), 2026-12-04; transcript-send.md 3a): oldest at the top in a scroll box
  `height` pixels tall (none: 560; a dialog's own in a dialog), the box pinned under it, following new turns only while
  the reader is at the bottom ("N new turns ↓" else), the owner's messages still waiting (the panel's second query,
  `queue`) at its bottom, a resident's turn prompt folded to one line; what the owner sends is drawn in the
  conversation at once, under *you*, with "waiting for its answer" in plain words (in ink, no spinner), followed
  (`GET /api/messages?id=`) until it is answered, the panel asking live meanwhile so its turn and answer come in
  without a reload, the answer drawn under it if it comes before the turn (*desk, AI agent, in session/…*); Enter
  sends, Shift+Enter is a new line (the owner, 2026-12-05: "when I send a message it doesn't show up in the chat until
  after the agent has responded"). A chat is set as pages to read (the owner, 2026-12-05: "it should feel like
  scrolling through pages of well-formatted text"): a measure of about 68 characters, centred; the agent's words in a
  book face with a generous leading, real Markdown (headings, lists, code, tables); the owner's in the page's face,
  indented behind a hairline; each speaker's name in small capitals over its words (the agent's with its rung,
  invariant 4); never bubbles or colour; a hairline and room between turns; a resident's session counts as reachable when it ended (a
  message takes it up again), and a third query `reachable` (rows: the box reaches something with no conversation yet,
  a resident that never ran) keeps the chat drawn, empty, with its box (2026-12-04, saying hello to a resident:
  ordinary reviewed code on C18, no new component); `order: newest` refused with it; `live` is
  the panel's `live: true` (B11), with Follow. Its query is the model query `all | sessions | where id = $item |
  events | as log` (every session's events read whole, oldest first, each turn its tokens in and out, its model and
  its cost at that model's price, and whether the session still runs). HTML in the markdown is shown as text. Seen on
  a session's own page (`session/...`), which a row of an AI block's sessions' table opens.

### C19. Datasheet — takes S2 (profile *datasheet*), S9

*Adopted with changes, 2026-12-16, by the coordinator on the owner's instruction; for the owner's review.*

One thing drawn by its attributes, each laid out by its type and size, top to bottom like a textbook's definition of
a thing; never a grid of equal cells (the owner, 2026-12-16: *"this is not a table"*). Split out of C8, whose fields
it took over. The reviewed proposal is [record-shape.md](bible/proposals/record-shape.md) (with its review,
[record-shape-review.md](bible/proposals/record-shape-review.md)); its decisions are at its top. It fetches nothing:
its panel asks.

- **Its layout, in order:** a head (its kind word small and grey, its name, its facts on the same line); a lede in the
  thing's own words; a red "off" line, with the word and where its loop is stuck, only when a goal is off (nothing for
  fine); a grid of short values, label above value, four across at most; maps with shared keys as one aligned table
  (a list of maps with the same keys, a goal's loop, is one table too); long lists inline, the first 16 and "and N
  more"; the materialization's `sections:` each under a small grey label and a hairline (a section of one field
  labelled by the section alone); the key and the bookkeeping (`about: process`) folded, "N more fields". Every cut
  value shows whole on hover (a title) and links to its source where it has one. Readings of the same field (mean uses,
  p90 uses, max uses) are one table of their statistics under that field's description; a grouped reading (count by
  rating) is a map drawn as an aligned table. A schema (S9, `as schema`): each field its name and type's word on one
  line ("inferred" after it when not declared), its description, its values, its fill only when not full; the key in
  the head. No frame, card, shadow, stripe, chip or badge; hairlines only between sections and table rows.
- **Grain:** `as datasheet` draws one, for the slice's focus (an item, a goal, a materialization, a part; more than one
  row is an error suggesting `per item`); `as datasheet per item` draws one per item, stacked, at most `first` (20),
  then "and N more", with no links between them.
- **Built** (panel `datasheet`; `spec/dashboards.py` `DRAW["datasheet"]`): `arrange` (`shape`, none: the layout above;
  `list`: a name and its value a line), `layout: row` (one wrapped row of labelled values, a page's head facts),
  `crumbs: address` (the page's head: breadcrumbs from the page's address, system path / kind / name, its name after
  its kind word, its other fields beside it), `kind` (the head's kind word: a column or `{column}`s, a rung said in
  words), `name` (a column or `{column}`s), `trail` (a link up one level: "Up to modelling"), `heading` (1 to 3: a head
  of its own without breadcrumbs), `columns` (the fields said, in order, each as a table's column; with crumbs or
  heading, beside the name), `under` (a column said as a paragraph under the head's line), `rows` (the query whose
  answer it draws), `fields` (the attributes drawn before "N more fields"; a box in a graph: 6), `first` (per item: the
  datasheets drawn before "and N more"; 20), `head` (false: no head line, the page's own head says it), `empty`. A click
  (`on: click: {set: VAR, from: field}`) is allowed on it (a schema's field). Its options may also be written as words
  after the model query's `as` (`as datasheet fields 8`; what changes the data is a step before it, `| first 5 | as
  datasheet per item`); the same option in the query and in `draw:` is a `check` error ("say it once, in the query or in draw:"). A page whose dashboard holds a head draws no
  title of its own (lib/designs `headed`). Its size is told to the solver as drawn (lib/layout/facts.ts).
- **Taken over from C8** (its fields document's history, as built there): `layout: row` (ca40ff2ef: the fields as
  one row of labelled values, a page's head facts); the page's head (7de52ba1c, the sheet K-PageHead: `crumbs:
  address`, `kind`, `name`, `trail`; every v1, v2 and v3 page opens with it); since round 6 of phase 6, each value drawn
  as it is (a map as rows of its keys, nested; a list as its items, a list of notes a line each; a link pair, `{text,
  to}`, a link; a text of several lines as Markdown; a time or a duration said as one), never JSON; `columns` without
  a head (those fields alone, in order, each as its C1 column draws it, a `none: ""` one with no value left out,
  `title: ""` no name); an answer's column's `note` (said small beside its name) and `apart` (folded under that label,
  after the rest: a built-in's bookkeeping); `heading`, `columns` with a head and `under` (they replaced the
  `materialization-summary` kind; the fields document replaced `item-summary`, `item-why` and `item-fields`);
  `arrange: shape` (2026-12-15, the owner's mockup): each field placed by its value's shape, from facts the answer
  gives (each column's typical text length and words, a list's typical items, across the materialization: `length`,
  `words`, `items`; `key`; `about: process`; `section`), never a field's name (lib/fieldShape.ts); a short field
  naming a key (or ending in /KEY) marks its row in a table of maps in words. `quiet:` honoured.
- **Not built** (out of scope, 2026-12-16): the loop drawn as a graph of datasheets; several datasheets side by side
  (the proposal's `side`, with `better:`); readings drawn as bars; a datasheet against a past time; C7's open event as a
  datasheet.
- **Built from:** components/Datasheet.tsx, lib/fieldShape.ts (the layout), components/general.tsx (FieldLines,
  PageHeadView). Seen on an item's page (its fields), a goal's, an agent's and a materialization's page (its head, its
  schema), and in a graph's boxes (C6 `node.datasheet`).

### Not a component: the dialog frame (owner, 2026-12-04)

A **dialog** is one panel of another page, by reference (`/agents/integrator#chat`: the agent page's `chat`), bound as
that page binds it, shown at the right edge without leaving the page under it: B3 (*open beside*) with a panel (5.5).
Its frame (`components/Dialog.tsx`) draws no shape and asks nothing of its own (the panel inside asks `/api/query` as
any panel does), so it is not a component: a side sheet in the side panel's place, as wide as the panel's size, the
page keeping 560 px (narrower, and on a phone, the whole width); a landmark, not a modal. A conversation (a
`transcript` panel) is the exception (the owner, 2026-12-05: "it should open as a dialog box and not part of the right
side-bar"): a large dialog centred over the page, modal (focus kept in it; ×, Escape or a click outside closes it), the
page under it covered flat in its own background, a hairline frame, no shadow; on a phone, the whole screen. Kept in the address as
`dialog=` (Back closes it, a refresh or a link opens it). One panel always; never a dialog of a panel of the page it is
opened from. When to use a dialog, a page or the side panel: DESIGNING-PAGES.md section 5, *Dialog, page or side
panel*. The proposal and its review: [dialogs.md](bible/proposals/dialogs.md).

### Not a component: a saved query's page and the nav bar's queries (prototype ahead of approval (owner, 2026-12-05); owner decides)

A saved query (`ergostat.query/SIGNATURE`, ergostat/savedqueries.py) opens at its object's address as a dashboard of its
answer's panels: each panel is its query and the component its kind names, drawn by `DashboardView` as any dashboard is
(a bare slice by the Query page's slice view), so no shape or component is added. Around it, a page head
(`pages/query/SavedQueryPage.tsx`: its name, who named it, how often and how long it was looked at; Rename, Pin, Remove,
Accept, Dismiss) and, in the shell, the nav bar's five queries, **proposed ▾** and **Say…** (`components/Shell.tsx`).
These are hand-built rather than panels: the nav bar and the header are the shell's, not a page's. Whether the head
should be a panel kind (a Document with `crumbs:` and actions) is the owner's to decide.

### Not a component: the page's query (prototype ahead of approval (owner, 2026-12-05); owner decides)

The owner: *"it's worth just putting the query editor text box at the top, it can be very small and short with minimal
padding and margins, it should always be shown, and it should auto-resize when the content of the text box is
multi-line, it should also have syntax highlighting and autocomplete suggestions."* Every default dashboard's first
panel is `{kind: page-query, id: page-query, size: full, fit: true}` (current.json): what the page is about, its
`$slice` (12.6 of the model algebra) written out as a model query (`lib/pageQuery.ts`, as `modelquery/slices.py`
writes it: `$system`, `$system | goals`, `all | goal X`, `all | block X`, `all | materialization P`, `all | item ID`), in
the query editor the Query page uses (components/query: its highlighting and its completion, GET
/api/query/complete). One line, no heading, the box's hairline alone; it grows with its lines and shrinks back. Enter
says it, Shift-Enter starts a new line: unchanged, nothing; another value of the page's own scope (another item, goal,
agent, materialization or system) goes to that page; anything else opens the Query page with it (until the layout solver
makes the page follow its query). It asks nothing and draws no data shape, so it is a kind of panel
(`panels/kinds/pageQuery.tsx`, spec/dashboards.py `KINDS["page-query"]`, not counted in a dashboard's 24) and not a
component; the variables are drawn under it and the page's head. An owner's own dashboard shows it only if it places
it. Whether it stays a panel kind or becomes the shell's (as the nav bar is) is the owner's to decide.

### Not a component: actions are not queries

A button that answers something (approve, deny, done, accept a change, overrule a verdict) writes; a query never
does. A configuration names an **action set** (`answer: inbox`), never a URL: the action sets are a fixed list in
the server, each one of the writes ergostat already has (POST `/api/inbox/ID/VERB`, `/api/action/...`,
`/api/verdict/...`, `/api/intent/...`, `/api/control/...`, `/api/proposals/ID/accept`). The row's `verbs` column says
which buttons it gets; the component posts `{set, id, verb, input}`; after it answers, the panel asks its query
again. A public reader is refused every action, as every write is today. (Built: `answer: inbox` alone, on C12.)

---

## 4. The rules of use

These apply to every change to the page: an agent's and a person's.

### 4.1 When to consult the Bible

**Before any UI change.** A new page, a new section, a panel, a table column, a chart, a badge, a button: read
section 3 first and find the component that draws it. Most changes are then a configuration (4.3) and no React.

### 4.2 When to stop and think about design instead of code

Stop, and write down the design before writing code, when any of these is true:

1. No component in section 3 draws it with its current options.
2. You are about to write a `.tsx` file under `components/` or `components/panels/`, or a new endpoint a panel would
   call (a panel's data comes from `/api/query`: section 5).
3. The data is not yet in either store (`promql` or `sql`): first ask whether it should be an object (a materialization
   folded from events: CLAUDE.md, *The page*) or a model view (C.0).
4. Two existing uses would be drawn differently for the same data, or one page would draw the same thing twice.
5. The owner asked for something that sounds like a new kind of panel.

Then: is it a new **option** on an existing component (a column format, a style)? That is a small change, reviewed
as code. Is it a new **component** or **shape**? That is the process in 4.4, and you stop and ask.

### 4.3 A use case is a configuration

A panel is `{name, query: ..., kind: COMPONENT, draw: {...options}, note, says, size, fit, quiet, on, axis, repeat,
live}`, in YAML (`on`, `axis`, `repeat` and `live` are its behaviours: 5.5). **Amended 2026-12-03 (the owner's D16,
[model-algebra.md](proposals/model-algebra.md) 13):** a panel has a `name` (its heading), and its `kind` is inferred
from its model query's `as`: a kind `as` names (`as stat`, `as bars`, `as spans`, `as decisions`, `as transcript` ...),
else the shape's first component in 2.15's matrix (table → Table, schema → Datasheet (since 2026-12-16), series → Time
chart, log → Log, document → Document, dynamics, control and process → Diagram, graph → Graph, points → XY, distribution → Distribution, response →
Frequency). `kind:` is written only where neither says it: a SQL, PromQL or preset query, whose shape is known only
when it is asked, or a kind its shape has no word for (a table drawn as a Document). A panel's model query ends in
`as` and draws one rendering (D6, D10). `panel:` and `title:`, the old words, are still read for one release
(`ergostat check --migrate-queries` writes the new form). So a use case is still a query + a component + options; the
component is inferred from the shape:

```yaml
- name: Its fields
  kind: table                                    # schema → a Datasheet; its rows as a Table, named
  query: {model: "$slice | as schema"}
  draw: {columns: [field, type, values, filled, nulls, distinct, spread], emphasis: key}
- name: What acted
  query: {model: "$slice | runs | as spans"}     # as spans: a table, drawn by Spans
- name: Stays
  kind: bars                                       # a preset: its kind written
  query: {preset: materialization-stays}
```

- `query:` is one of: `{model: TEXT}`, `{sql: TEXT}`, `{promql: TEXT}`, `{events: TEXT}`, `{preset: NAME, ...its
  parameters}`, or a generator
  (`{items: {...}}`, `{series: ...}`, the shortcuts query/sources.py writes). Several queries are a list, each with
  an `id` (a graph's nodes and edges; a table's sparkline column; a caption's `head`).
- `draw:` holds the component's options, by the names section 3 gives.
- `says:` (an option of the panel frame, every kind's; built 2026-11-29): the line under its heading **filled from its
  answer**, said in its `note`'s place, so a figure's caption is a conclusion of its data ("3 sources' events no
  materialization takes yet, 9,429 events in all"), not a description of the panel. A **template**, never code:
  `{column}` the row's value as the page says it; `{column|FORMAT}` in one of the page's formats (`number`,
  `duration`, `ago`, `time`, `clock`, `share`, `text`); `{#rows}` the rows' number; `{sum(column)}` (`min`, `max`,
  `mean`) over the rows. A list of templates is tried in order and the first whose every value the row holds (none
  empty) is said: `["Stuck at {stuck at}", "{state}; {acting} acting"]`; when none can be, the `note` is. The map
  form `{text, query, from, row}` reads another answer: `from` one of the panel's queries by id (none: its rows'
  query, else its first), `query` a query of its own (a diagram's, whose answer is a drawing, not rows), `row`
  `first` (none) or `last`. A series answer is read a row a series: `name`, its last `value`, `min`, `max`, `mean`,
  `sum`, and the answer's `step` (round 6: "{sum(sum)} events, a bar each {step|duration}").
  The same templates fill a stat's line under each tile (C2 `of`) and a table cell's words (C1 a column's `text`, its
  link still its value's). Checked as the model is read (spec/dashboards.py `template_problem`); drawn by
  web/ui/src/lib/says.ts. Since round 6 of phase 6 (2026-11-30) a `says:` line may hold a link, `[words](/path)` with
  an address ergostat wrote filled from the row (a materialization's reading `process map`: "36 finished in the window,
  the median took 5m · [process map]({process map})"); any other text is said as written.
- Parameters come from the page's address (`$system`, `$materialization`, `$item`, `$agent`, `$goal`), its window and
  the dashboard's `variables:` (section 5: 5.2, 5.5).
- Where the YAML lives: appendix A.

### 4.4 Proposing an addition to the Bible

Additions are rare and costly by design. An agent never adds a component or a shape on its own.

**For a feature request:** find the shape the data has (section 2) and a component that draws it (2.15, section
3), and configure it. If none fits, stop: propose the new shape or rendering to the owner by the steps below. Never
just build it.

1. **Show it cannot be configured.** Write which components were tried and the option each would need; why a new
   option on one of them is worse than a new component.
2. **Write the proposal** in `docs/bible/proposals/NAME.md`: the shape it takes (a new shape only if no shape in
   section 2 carries its structure), its options, at least two uses today (one use is a configuration, not a
   component), what it replaces, and its cost (code, tests, the editor's form).
3. **Extra review:** a reviewer who did not write it reads it against sections 2 and 3 and writes their verdict in
   the proposal (approve, reject, or "an option on C-N instead").
4. **The owner decides.** Only the owner adds to the Bible. Their decision is recorded in NOTES.md and in this file's
   history; then the component is built, with its options declared for the editor and a browser smoke test.
5. **Removing** a component or a shape follows the same steps: rarer still, since configurations name it.

## 5. The query layer

### 5.1 How a panel holds its query

Four sources, each a query language written as text (NOTES.md, 2026-11-29, amending 2026-11-25's two): `promql`
(VictoriaMetrics), `sql` (the item views of the materializations' SQLite), `events` (the record: D3) and `model` (the model
query, a graph query over the model that answers S5, S6, S7, S8 or, for its parts' readings, S1 and S2: proposal
[model-query](bible/proposals/model-query.md)). A model query writes the PromQL, SQL and event queries its answer needs
and asks them; they are shown, never edited (the model query is). Model queries are the components' common interface;
hand-written PromQL and SQL are for the edge cases. A panel's `query:` is the text of one of the four, or something
that **writes** SQL or PromQL:

- a **generator** (the shortcuts: item fields, moves, states, series, item sets): it expands to one query of one
  source, and the answer already carries what it asked (`compiled: [{source, text}]`, query/engine.py);
- a **preset**: a named configuration whose query is SQL or PromQL text with parameters (appendix B gives each).

As built, a component's `query:` is `{model: TEXT}`, `{sql: TEXT}`, `{promql: TEXT}`, `{events: TEXT}` (a log's) or
`{preset: NAME, ...its words}`, or a list of them each with an `id` (spec/dashboards.py `KIND_OPTIONS`); a diagram's is
one model query. The editor's source switch lists the four (8d710266e). The events language is asked through
`/api/query` as a log of the window's events, read through the record's index (eventquery.listed), never by scanning
the record.

The editor shows the expansion and lets it be edited (5.3); an edited expansion is saved as plain `sql:` or
`promql:`. Nothing else is a data source; a sensor that reads an external system is a sensor.

### 5.1a The model query as a source (built 2026-11-29)

The grammar, its steps and its answers are the proposal [model-query](bible/proposals/model-query.md) (revision 3,
accepted, D7; revision 4, the owner's review, 4572aa1c3). Built in `ergostat/modelquery/` (a2954fdd0): the model's
graph built once a model load (graph.py: node kinds with budget; edges flow, information, signal, fills, counts);
the grammar, read by recursive descent with every error's place (parse.py); the selecting steps (`connecting`,
`path`, `around`, `goal`, `loop`, `item`, `materialization`, `budget`, `keep`, `drop where`, `drop edges` with stubs,
`fold`, `open`: select.py); `where`, `show`, `sort`, `first`; the expand steps to rows (`states`, `stays`, `fields`,
`items`, `moves`, `runs`, `sessions`, `events`, `definition`, `inbox`: rows.py), each its own SQL with bound words
over the stable views by `materialization = :materialization`, or an events-language query through the record's index; and
`as` naming the data shape: `table`, `series`, `distribution`, `graph`, `log`, `document`, and `dynamics`, `control`,
`process` (answer.py, control.py). Each reading is **compiled** (a query it writes, shown), **literal** (from the
model) or **computed** (ergostat's own number). Since a674527d1 `items` carry their materialization's declared fields
(where, sort and show compiled into their SQL), `states` carry Little's law (arrivals, wip L and stay W = L / λ over
the window) and a level over time from the spans, never the record.

- **Approved and built 2026-11-29** (the owner: *"if you want me to approve model query extensions, then yes"*;
  the proposal's section 12): `follow FIELD` after `items`, to the items a relation the materialization declares names
  (compiled through `item_links`, bound; `ergostat.unexplained` declares `change` a relation to
  `ergostat.model-change`), and `field PATH`, a list or map field as rows (`field review.findings`); step names in the
  model (a materialization's `steps:`, or a `processes:` entry for one the model does not define: spec/steps.py, checked),
  so `states` and `items` carry a `step` column and C11's value stream reads its steps from the model; and a
  materialization part's readings `objects`, `open`, `events taken`, `kinds of event`, `fields`, `arrivals` (an hour; `as
  series` a count a step). A goal's loop answers `states` and `items` of the materialization its stock counts.
- **Round 5 (2026-11-30, under the same approval; the proposal's section 12):** the expand step `refused` (`item I |
  items | refused`: one item's refused changes, newest first, from its fold, one item's events), a block's readings
  `prompt` and `log` (its own files read as its agent page reads them: inside the project only, never the state
  directory, the paths taken out: D4's smallest form), and a goal's setpoint in its unit's words (`keeps`, `r`) with
  its `unit` reading.
- **Round 6, later (2026-11-30):** a block's readings for its page (`machine`, `serves`, `engaged`, `mode`, `defined
  at`, `definition`, `about`, `commanded by`, `commands`, `working now`, `rung over versions`, `on blocks`, `what`,
  `what heading`, `ran`, `failed in window`, `durations`, `took p50`, `took p90`); a run's `lease`, `given back`,
  `asked`, `item`, `cpu`, `memory`, `said`, `note` (its lease's end folded into it in the item index, layout 18); a
  goal's `proposals` and its `control says`, `process`, `fit`, `not proposed`; C1's action set `control`.
- **Round 6 (2026-11-30, under the same approval):** the expand steps `parts` (`goal G | parts`: its loop part by
  part in order, each part's agent and rung and its last reading) and `decisions` (`goal G | decisions`: its
  controller's decisions in the window, alike folded, counted); a goal's readings `trend`, `stock`, `sensors`, `last
  read`, `measured from`, `measured by`, `remedy` and `description`; a run's `rung`, `took`, `produced`, `error` and
  `tokens` (`runs`). A goal's page is tables and documents of these (goal-error, goal-parts, goal-acting,
  goal-measure, goal-runbook and goal-decisions deleted). A block's readings over the page's window and as the
  Agents list says it: `rung n`, `rung hint`, `roles`, `hints`, `exception`, `not run` (each with its `why`), `last
  run`, `runs when`, `runs in window`, `cost in window`, `tokens in window`, `cpu in window`, `peak memory` (ladder and
  agents deleted).
- **Asked:** `/api/query` with `{source: "model", text, vars, params}`, through the same cache and budget as the
  others. Variables are tokens bound from the request's `params` and `vars`, never spliced into the text.
- **Of a draft:** `draft: ID` beside it (the id a try of a materialization gave, `POST /api/materializations/try`; bound, never
  text) answers it of the model with the draft in it and the draft's own record (spec/trying.py `scratch`). While a
  materialization is edited its page asks so every model query that names it (`materialization $materialization`): its graph of
  states, its states over time and its stays draw the draft's states and moves, not the recorded ones (the owner,
  2026-11-29: "the draft's states"). A draft no longer kept says so.
- **Edited:** in the query box (8d710266e: components/query/modelQuery.ts), drawn in greyscale weights and the page's
  ink tones, completed at the cursor from the model's words (modelquery/complete.py, fed by `/api/query/fields`),
  checked as typed (`GET /api/query/check`, the error underlined where it is). Beneath it, the answer's shape, size
  and readings, and **Compiled**, folded by source, each query saying the part and reading it is for.
- **Copied:** each compiled query starts a panel of its own with "Copy as a custom panel" (d632e878f): the window
  and the page's words stay parameters (`:since`, `:until`, `:step`, `:NAME`; PromQL's `$window` and `$WORD`), and
  only a value no page word holds is written in, named in the copy's title. The copy is not linked.
- **Empty, not failing:** a query that selects no part answers no rows, and a series of parts the model has none of
  yet answers an empty series saying "not measurable yet", drawn in grey; a bad query stays an error.

### 5.2 Parameters and the window

- **SQL: bound, never written in.** The window is bound (`:since`, `:until`, `:step`: datasources/sql.py), and so
  (built, d1f58f50f) are the page's words, from a fixed list (query/parse.py `PARAMS`: `:system`, `:materialization`,
  `:item`, `:agent`, `:goal`, `:session`, `:field`, `:state`, and the list's `:n`, `:offset`, `:q`, `:sort`), and the
  dashboard's variables (5.5) as `:NAME`, each as SQLite parameters (one value, or null; `$NAME` in SQL is refused,
  saying to bind it). A page's own word (`:system`, `:materialization`, `:item`, `:agent`, `:goal`, `:session`: query/parse.py
  `ADDRESS`) is read from the page with nothing written beside the text, as a model query's `$WORD` is (2026-11-29:
  before, a `:system` with no `system: $system` beside it was bound null and matched nothing, silently); one the page
  has not is an error naming it (`check` at its line, the source when asked), except in the all-or-one form, a query
  that tests `:WORD is null`. A preset reads the page's words it takes the same way. No value can change what a query means, so SQL keeps refusing text interpolation
  (`_interpolate.py`: "fail closed"). A preset therefore reads the stable views filtered by `materialization =
  :materialization`, never a materialization's own view by name (a view name cannot be a parameter; and `ergostat.*`
  materializations have no own view, their names not being plain words).
- **PromQL: interpolated by position**, as before (`$name`, escaped for where it stands: a string, a regex after
  `=~`, a bare name), variables too. Built (d1f58f50f): the derived words the page binds beside the address's,
  `$materialization_metric` (the materialization's PromQL name, promnames.py: `gap` for `gap`, `merging_gap` when prefixed),
  `$system_stocks`, `$system_flows`, `$system_blocks` (the names the system contains, as a list for `=~`), and
  `$window` (the page's window as a duration, for a range selector) (datasources/__init__.py).
- **The event query:** `$NAME` is a constant of its parse (`GET /api/events?vars=`), never text: a dashboard's
  variable or the page's word of that name (`$agent`, sent as a variable is).
- **The model query:** `$NAME` reads the page's word of that name (the words SQL binds as `:NAME`) or a dashboard
  variable, with nothing written beside it; a word the page has not is an error naming it, never the whole model.
  A variable that is all, or has none chosen, makes `where PROP = $NAME` filter nothing (2026-11-29).
- **Scoping by system** in SQL: built, `model_contains(system, kind, name, ancillary)` (C.0), so `:system` is a join,
  not client-side filtering.

### 5.3 How the server runs it

One endpoint for every source: `GET /api/query?q=` (base64url JSON of `{queries, since, until,
points}`), each query `{source: promql | sql | events | model, text, vars, params}` or a generator (query/parse.py),
every answer `{id, shape, ...}` (query/engine.py `answer`). Its guards stay as they are:

- **SQL:** one SELECT; the text is prepared first on an empty stand-in of the index under SQLite's authorizer (only
  SELECT, only the views and the text's own `WITH` names, only the functions in `FUNCTIONS`), then run on a
  read-only connection whose temp views are the only readable tables; 10 s, 5,000 rows, 8 MB, 16 MB a value
  (`_itemviews.check`, `opened`).
- **PromQL:** a range query to VictoriaMetrics only, held to the project's series by `extra_label=project=KEY`;
  4,000 characters, 50 series, 1,000 points, 10 s.
- **Variables:** at most 8 a query (`MOST_VARS`), each at most 200 short values.
- A public reader (`open: read`) is refused PromQL, SQL and the events language, as before; a model query is
  answered (query/engine.py `answer`: it is asked before the reader's refusal, the queries it writes its own).

Built with phase 2 (d1f58f50f), once proposed here: a SQL query's `params` (the bound words of 5.2); the long-form
series (`time, label, value`) and the nested cells a panel declares, in `_frame`; the index views and some of the
model views of C.0. One endpoint stays one endpoint: splitting it would split the cache, the budget (`REQUEST_SECONDS`)
and the batching a dashboard's panels share.

### 5.4 What the editor becomes

1. **The query** decides what can draw it: the dropdown of renderings lists those its answer's shape allows (2.15),
   the rest greyed with the shape each needs and how to ask for it. Picking a rendering first works too: the editor
   then says what shape it needs.
2. **Preset** picker beside it: "start from" a preset (Time in each state, Materialization schema, Goals, ...), filtered
   to those whose shape the component takes. Choosing one fills the query and the options; nothing stays linked
   (D5).
3. **The query** next: SQL or PromQL in the query editor (components/query/QueryEditor: completion of views,
   columns, metric names), or a generator's form with its **expansion shown beneath it, editable** ("Edit as SQL"
   turns it into plain SQL). The answer's shape and its first rows shown under it (LivePreview).
4. **How it is drawn** last: the component's options as a form (from its declared options), the columns of the
   answer offered by name.
5. The YAML, as the model will hold it, stays the advanced view, editable.

As built: 1 for every component (D9, 2026-11-30, awaiting the owner's review: panels/editor/PanelEditor.tsx): the
Kind select lists every kind by its label alone, under its heading (General: table, stat, bars, time chart, spans,
graph, log, document; Diagrams; Charts: xy, frequency, distribution, heatmap, candlestick; Others: decisions,
transcript; then "Old kinds, being replaced", the owner's to-do list of the kinds still to delete), a component that
cannot draw the query's answer greyed with what it needs (its whole sentence on hover, lib/pivot.ts `cannot`); the
answer's first rows said as a table on the page says them (a time column a time); a general component draws any table by its defaults, and the preview says
in a quiet line under it what it assumed (`category: source; measures: events, last minute`); changing the kind keeps
the query and the `draw:` options the new kind takes. A source the server lists as unavailable is disabled in the
query's Source select, with its reason. The query panel's own editor (Editor.tsx) is gone; 3 with the model query in the same box
(5.1a), its compiled queries beneath it; 4 (7c1799855: panels/editor/PanelEditor.tsx DrawForm), each declared option
a field (a select of its words, a box for a flag, a number, the answer's columns by name for an option that names
one, YAML for a map; on a diagram only the options of the view its model query draws, on a chart family, xy,
frequency or distribution, only those of its chosen form: `forms` in GET /api/panel-kinds, from each option's words); 5. Not built: the preset
picker (2), "Edit as SQL" (3: "Copy as a custom panel" starts a new panel instead).

### 5.5 Variables and behaviours (built 2026-11-29, 3543c595f)

The component sheets' vocabulary (the scratchpad's Vocabulary sheet, approved by the owner 2026-11-29), summarised in
the proposal [model-query](bible/proposals/model-query.md) (5.3, *Variables are values*) and in
tests/test_dashboard_behaviours.py; declared in spec/dashboards.py (`OPTIONS`, `ON_EVENTS`, `VARIABLE_KEYS`) and
offered to the editor by `GET /api/panel-kinds`.

- **`variables:`** on a dashboard (a materialization's own too): `NAME: {values, default, title}`. `values` is a query of
  its names (`{sql: SELECT one column}` or `{promql: label_values(selector, label)}`) or `none` (set only by a
  panel's click); `default` is `all`, `latest`, `none` or a value. Chosen in the dashboard's top row or by a click,
  kept in the address (`var-NAME=VALUE`) so a link opens the same view. At most 8; a name is never one the page owns
  (`since`, `until`, `step`, `window`, `system`, `row`, `n`, `offset`, `q`, `sort`, `at`). A query reads one as a
  value (5.2), never as text.
- **`on:`** on a panel: `{click: link | beside | {beside: ID} | {set: VARIABLE, from: COLUMN}, hover: detail, drag: window}`,
  checked per kind (a click on `table`, `stat`, `bars`, `spans`, `diagram`, `time-chart`; a drag on
  `spans`, `time-chart`).
- **`axis: share`**: a hovered time is shown on every panel of the dashboard that shares its axis (`spans`,
  `time-chart`).
- **`repeat:`**: the panel drawn once per row: `row` (of its own answer), `$VARIABLE` (each value chosen) or
  `{by: QUERY}` (each row of that query, its first column `$row`; the page's words filled in, and a copy of a model
  query's part titled by the part's name); at most 24 copies.
- **`live: true`**: a live tail, asked again every few seconds, the newest added as it comes (`table`, `log`,
  `transcript`).
- **Rows** (the owner, 2026-11-29: Grafana's rows, "notably because rows can have their own repeat properties"): an
  entry of a dashboard's `panels:` may be a row, `{row: TITLE, repeat, collapsed, panels: [...]}`, a titled group of
  ordinary panels (rows don't nest; at most 12; its panels count toward the dashboard's 24). Its title is a heading in
  the textbook look (17/600, a hairline above, a small fold marker: no box, no fill); it folds and unfolds by its
  title, each viewer's fold remembered in their browser, else `collapsed:` (`true`, or `$VARIABLE`: folded while the
  address chooses it; added 2026-12-01 for story 6's list). `repeat:` at the row (`$VARIABLE` or
  `{by: QUERY}`, any source) draws the whole row once per value or row of the answer, through the same binding a
  repeated panel has: each copy binds `$row` (the first column), the answer's other columns by their names (or the
  variable's value), and for a model query's parts `name` and the part's kind (`goal: events-explained`); its title is
  a template of them (`row: "Goal: {goal}"`), and SQL reads them as `:NAME` (a model query and a panel's word read
  `$row`, the one check can know). Panel-level `repeat:` stays. Edited in place (Add row, a row's
  handle and title field, a panel dragged onto a row's heading goes into it); checked by spec/dashboards.py
  (`ROW_KEYS`, `_row`) and declared for the editor as `row` in `GET /api/panel-kinds`. First use: v2's Goals, a row
  per goal with its loop beside its response.

The behaviours by number, as the sheets name them: **B1** follow a link (`on: {click: link}`: the page built from
the row's kind and id, lib/hrefs.ts, never a written URL); **B2** set a variable (`{set, from}`: the chosen drawn in
the accent alone, a second click clears it, the panels that read it ask again; one set only by a click, `values:
none`, is said in the head of each panel whose query reads it while chosen, "state stopped ×", × letting it go:
round 6); **B3** open beside (`beside`: the
side panel; with a panel's id, `{beside: ID}` or a C1 column's `beside: ID`, that panel of the row's page as a dialog:
section 3, *Not a component: the dialog frame*); **B4** brush time (`drag: window`: the page's window); **B5** shared crosshair (`axis: share`); **B6**
fold (a component's own `fold` option: a group, a long result, thinking); **B7** answer (C12's `answer:`: writes,
then asks again); **B8** sort, search, page (C1's `sortable`, `search`, `page`, bound as `:sort`, `:q`, `:n`,
`:offset`); **B9** repeat by (`repeat:`); **B10** hover detail (`hover: detail`; always on); **B11** live tail
(`live: true`). B4's `$at` (built 2026-12-15 on a `spans` panel, docs/proposals/items-drill-down.md G7): `on: {click:
{set: at, from: COLUMN}}` sets the page's own moment (`at=`, never a variable: `at` stays the page's) to the clicked
span's time, so every panel draws as it was then; a second click lets it go. That panel is asked as of now whatever the
moment (it keeps the whole span), marks the moment with the accent's hairline, and says under it "At TIME, event N of
M · ‹ earlier · later › · now", stepping through its rows' times. `why` and `blocking` decline at a past moment (they
say what holds it now), so a replay shows what it was, not why it waited then. Not built: one instant brushed on a
time chart.

### 5.6 Page designs and the theme

Pages are dashboards (CLAUDE.md, *The page*), and ergostat's own built-in default dashboards are one set, `current`
(web/ui/src/lib/designs/current.json: every page, each panel a model query and a component of this Bible). Story 1's
alternative sets (v1 system dynamics first, v2 control first, v3 process first, v4 control-room levels, v5
question-led), the header's **Design** select and `?design=` were **removed** (owner, 2026-12-05: "focus on model query,
remove other dashboards, improve model query as the primary and only interface"; docs/proposals/model-query-interface.md
has the inventory). A project's `page-design:` takes only `current`; one naming a removed set is a finding
(`removed-page-design`) and `current` is drawn. An owner's own dashboard (copied per D5) still wins over the default.

The colour theme (06cdb903b): one small button at the header's right end steps Auto (the system's), Light and Dark,
set as `data-theme` on `<html>` before the first paint and remembered in this browser (state/theme.ts); the
stylesheet's tokens and the canvas charts follow it.

**The project's own pages** (2026-11-30, the owner's: "I can either save an override for that one overview page, or as
the generic template for all overview pages"): a page drawn from a set is saved at one of two levels, each its own
button in the editing bar, said in plain words: for this one (where Save wrote before: *Save for this overview (qa)*,
*Save for this materialization's list (ticket)*, *Save for every ticket item*) or for every such page in the project (*Save
for every overview in this project*, *Save for every materialization's list*, *Save for every item of every materialization*).
The second is written in the main `ergostat.yaml` under `pages:`, one entry per page name, in a set's own shape (its
`pages`, the panels as `dashboards:` writes them), checked as dashboards are (SPEC §4f). The levels a page is drawn
from, the first that has it: the owner's dashboard for this one > the project's `pages:` > the chosen set's page (its
`items` page for that materialization, then its `pages`) > `current`'s (lib/designs `pageLevels`, a chain, so a level for a
system and its subsystems would slot in at its head). Edit mode says where a page is drawn from in a quiet line (*drawn from: this project's overview (over ergostat's
default)*, *drawn from: ergostat's default*), with **Revert to ergostat's default**. **Copy as a design** (edit mode) gives `pages:` as a set's JSON
(`about`, `pages`, `items`, each panel an `id`), copied and downloaded, so a set the owner iterated by hand in their own
project can be proposed as a built-in one (an addition decided by the owner, as any set).

**One item's own page** (2026-11-30, the owner's): an item's page (an agent's and a goal's included) is saved at a
third level, its first button: *Save for this item only (NAME)* (*this agent only*, *this goal only*), then *Save for
every ITEM-MATERIALIZATION item* (*every agent*: the `page: agent` dashboard), then the project's. Kept under its materialization
by the item's key (`dashboards: items: KEY:`; a built-in materialization's under `pages: P: items:`), drawn first of the
chain (lib/designs `pageLevels`, its head; Resolve.tsx draws the page itself for an item that has one), *drawn from:
this item's own*, **Revert** to the next level.


### 5.7 Size-adaptive rendering and density (owner, 2026-12-05)

The owner: *"panels dynamically adjust their rendering format based on their size; reduce white space, fit more
information on a page."* Every panel's frame measures its own width as it is laid out and resized
(components/charts/panelSize.ts), and each general component draws itself at one of three fits by it. This is an
option on the existing components, not a new one; `draw: {adapt: false}` keeps a panel whole at any width.

| width of the panel | fit | what changes |
|---|---|---|
| 420 px and wider | whole | as before |
| 260 to 420 px | narrow | C3 time chart: each series one row, its name, a sparkline over the window (its goal's band shaded; each on its own scale, from zero when it has no goal, a goal's band setting it otherwise, with a break at its foot when zero is left out) and its last value with its unit, no axes (at most 8, then *and N more when wider*). C1 table: its key columns (`draw.keys`, else its first column, its first link, its rows' state (a column named state, status, health or outcome: 2026-12-07, a phone's goals table never showed "stuck") and its first measure, at most four), with *N more columns when wider* (the dropped ones named on hover). C4 bars: each bar its length alone, the numbers beside it dropped. |
| below 260 px | tiny | as narrow, and: C1 table of more than one row drawn as one stat tile, its row count (`draw.noun`, else *rows*); C2 stat tiles drop their sparklines. |
| below 560 px | (diagram) | C9-C11 drawn reduced, as a dashboard cell's (no names or values on its wires, no Values button). |

Unmeasured (before the first layout, a test with no layout) is *whole*: a panel never flashes its small form.

**The panel as a figure** (the owner, 2026-12-06; his words and the whole rule in DESIGN.md §8.1, *Page
composition*): the panel frame draws no title, no rule and little padding; its content is self-evident (a table's
headings, a chart's axes and units, a stat's label). Under the component, one small grey caption line written from its
data (the constraint model's takeaway for it, else its `says:`), none when there is nothing to say. Its tools float over
its corner on hover. A diagram (C9-C11) on a page is drawn still and fitted; a click off its parts opens it large in a
dialog that pans and zooms. The word *panel* stays.

**A page's `density: compact`** (owner, 2026-12-05, approved as an option: "they can have less margin/padding to be
packed together more ... similar to model query result rendering"): a page's panels packed close, the head's and the
body's padding halved, a table's cells 2 px; each panel drawn whole at its width. A part's detail (the side panel's
`part-KIND` pages, DESIGNING-PAGES.md section 5) is drawn so.

**Density** (the same date): the page's and dashboard's padding, the panel head's padding, a table's cell padding
(4 px over 8 px) and the leading (1.35) are tightened to a textbook's; a panel's title was the body size, bold (none is drawn since 2026-12-06, above). No
boxes, chips or cards were added: what was white space is now data.

---

## Appendix A. Where configurations live

**Today (verified 2026-11-29):**

1. **The model's YAML, `dashboards:`** (spec/dashboards.py `take`), in each file; under a file whose `defaults:`
   sets a system, named `SYSTEM.NAME`. A dashboard named as one of ergostat's own pages (`overview`, `diagrams`,
   `goals`, `agents`, `events`, `inbox`: spec/routes.py `DEFAULTS`, spec/dashboards.py `BUILTIN`) replaces that page
   for that system; one with `page: agent | goal | item | materialization` draws in place of that page; `nav:` puts it in
   the nav bar.
2. **Each materialization's own:** `materializations: P: dashboards: {list, show}`, drawn at `/P` and at each of its items.
3. **The built-in defaults are configuration, bundled with the page:** the default dashboards (`current`; the page designs v1
   to v5 were removed on 2026-12-05) are a JSON file in `ergostat/web/ui/src/lib/designs/` (`current.json` has every
   page; 5.6). Each page is a dashboard as `dashboards:` writes it, checked by the model's own check
   (tests/test_page_designs.py). `lib/pages.ts` only names the pages (`PageName`) and the nav bar's sections;
   spec/routes.py `DEFAULTS` names their addresses; `dashboard_api.default(spec)` makes the model's `default`
   dashboard in Python (each top system's measures and goals). Phase 4 (2026-11-29): `current` moved out of
   `lib/pages.ts` into `current.json`, so every built-in page is the same kind of thing.
4. **The in-page editor's Save** (EditableDashboard → `POST /api/dashboards/save`, web/numbers_api.py `save` →
   numbers/display.py `save`) writes the dashboard into the YAML where it belongs (the system's file, or the
   materialization's `dashboards:`), comments kept, as a display change that must pass `check` and change nothing but
   dashboards, accepted at once and so recorded as a model change (proposals). Reset (`/api/dashboards/reset`) takes
   it out again; Keep (`/api/propose?keep=dashboard`) makes the same change pending, for Accept. Its second level,
   for every such page in the project (`{level: project, page}`), writes the main file's `pages:` (5.6).
5. **Nothing of a dashboard is kept anywhere else.** An edit under way is React state only, lost on reload. The
   browser keeps only: the materialization workbench's draft (sessionStorage, lib/kept.ts) and each goal's status
   hysteresis (localStorage, lib/goals.ts), neither of them configuration. No JSON file holds dashboards.

**Where they live now (phase 4, done 2026-11-29):** the owner's stay where they are (1, 2, 4); a built-in default is
copied into the owner's YAML when they first edit it, and drifts from ergostat's after that (D5). The built-in
defaults are configuration in one form for every set: JSON bundled with the page (3), not the `ergostat/web/pages.yaml`
served by the server this appendix first proposed. Why: the five designs were already that form, checked by the
model's own check as dashboards; bundled, a page draws its default without asking the server first (no request
before every page's first panel, no endpoint to keep); and the sets are the page's, chosen per viewer, never read by
Python. A default page and the owner's replacement of it are the same panels with the same keys, JSON in one and
YAML in the other. The presets stay served (`ergostat/web/presets.yaml`): queries the server answers.

## Appendix B. The 62 kinds mapped **[proposed]**

> **As built (2026-11-30): 20 deleted.** The owner approved deleting the kinds that are redundant and unused, with no
> migration. `items`, `scope`, `items-graph`, `timeline`, `materialization-definition`, `materialization-events`,
> `materialization-arrivals`, `materialization-stays` and `materialization-states-over-time` (round 1, df68e73ef),
> `materialization-states` (round 2: C6 Graph of `materialization P | moves | as graph`), and `daemons`, `quiet-systems` and
> `goal-stuck` (round 3: the snapshot's values read as the model query's readings of the parts they belong to, its
> proposal's section 12), and `legend`, `feedback-loops`, `control-loops`, `glance`, `item-history`, `goals` and
> `attention` (round 4: the diagrams' `legend` option, the model query's `loops` and `attention` steps, C2's `group`,
> `hide_zero`, `count`, `cap` and `segments`, C7's `page`, a goal's `behaviour`) are not kinds of panel any more: each row below says **Deleted**. The *Snap* views this
> appendix proposed were not made: the model query reads the snapshot itself, class computed. A dashboard that names one
> is a model error that says the component and query to write (spec/dashboards.py `DELETED`). `query` is deleted too (D9,
> 2026-11-30, awaiting the owner's review): its chart families are components. `diagram` is kept by design. The other 40 are kept because their replacement draws less; what each lacks is in the inventory,
> [roadmap/panels-consolidation.md](roadmap/panels-consolidation.md). Two mappings below proved short of the kind they
> replace and keep it: `materialization-fields` (the schema preset lacked each field's description, fold,
> `from:`, values not of its type, keys and lengths: read since round 6 as `as schema`'s rows, and the
> kind deleted). The `item-relations` and `item-state-timeline` presets were short too (the waiting
> note and each relation's rule; the band from a `state` field's changes and the moving event's why) until round 6
> of phase 6 read them as the model query's `relations` and `spans` after one item: both kinds are deleted.

Legend: **(a)** a preset: its query and its component; **(b)** custom, keep, with why. *Dup* marks kinds that are
the same use as another. *View* marks a query that reads a proposed view (C.0). *Snap* marks data that today lives
only in the engine's snapshot and enters SQL as a derived view (as the forecast's `forecast_*` tables already do:
made in Python when a text names them, `_itemviews._forecast_tables`). *Record* marks data from the event record, the third source (D3).

Abbreviations in SQL: `P = :materialization`, a goal's object id `'ergostat.goal/' || :goal`.

| # | kind | today (endpoint) | shape → component | query (preset) |
|---|---|---|---|---|
| 1 | note | none | S11 → C8 | literal `text:` (markdown) | **Deleted** (round 6): C8 with `draw: {text: ...}` (its own words, no query) |
| 2 | goals | /api/loops?perf=1 | S2 → C1 (chip, sparkline, link) | SQL: `ergostat.goal` items (`item_list` state) ⋈ `model_goals` (of, op, setpoint, unit) ⋈ `item_fields` (value, off_by); *Snap* `goal_now` (live word, time off, back in, performance); spark column: PromQL `{__name__=~"$system_stocks"}` joined on `of`. Round 3: the model query reads `state`, `why`, `keeps`, `value`, `how far`, `time off`, `back in`, `times off`, `acted` of each goal part (kept: its performance, the shaded sparkline, the detail beside the page) | **Deleted** (round 4): C1 with `all \| where kind = goal and scope = $system \| show ..., y over window, allowed lo, allowed hi, behaviour, acted, urgency \| sort urgency, name` (its behaviour a reading of the background's loop analysis)
| 3 | chart | /api/series | S1 → C3 (split: role) | PromQL `{__name__=~"$refs"}`, or with `system`: `{__name__=~"$system_stocks"}` and `...$system_flows` (generator `series`) | **Deleted** (round 6): C3 of `all \| where kind in (stock, auxiliary) and scope = $system \| as series` (`nulls: connect`) and of `... kind = flow ...`; its own parts `all \| keep stock.A, flow.B \| as series`. A flow no sensor's series reads is its rate as the chart read it (its items moving, its valves' openings, declared, its stock's changes), said under the chart |
| 4 | items | /api/items | S2 → C1 | generator `items` (item sets: state, where, moved, through, followed, search) → SQL over `item_list`, `item_labels`, `transitions`. *Dup of item-list*. **Deleted**: C1 with the model query `all \| materialization P \| items \| where state = S \| as table` |
| 5 | states | /api/items-flow | S1 → C3 stacked | PromQL `sum by (state) (${materialization_metric}_items)`. *Dup: states = materialization-now = materialization-states-over-time* | **Deleted** (round 6): C3 `style: stacked` of `all \| materialization P \| states \| show stage, items \| as series`, its finished line a `says:` of the materialization's readings `finished` and `median took` |
| 6 | cycle-time | /api/items-flow | S1 → C3 points | SQL `select last as time, last - first as took from item_list where materialization = :materialization and state in (select state from model_states where materialization = :materialization and finished) and last >= :since and last < :until order by last` *View* | **Deleted** (round 6): C3 `style: points, steps: 1000` of SQL over `item_spans` (each item first finished in the window: when, and how long since it arrived; `unit: s`), its median a `band` of the materialization's `median took` labelled median, its `says:` the finished and the median |
| 7 | scope | /api/loop-scope (not drawn) | S1 → C3 band | as goal-error. *Dup of goal-error*. **Deleted** (never drawn): C3 `mode: response` with `all \| goal G \| show r, y, e, u \| as series` |
| 8 | items-graph | /api/items-graph (not drawn) | S5 → C6 | SQL nodes `item_list`, edges `item_links` *View*. **Deleted** (never drawn): C1 over `item_links` (C6 is not built) |
| 9 | timeline | /api/items-graph (not drawn) | S2 spans → C5 | SQL `select id as lane, state as label, entered as start, "left" as end from item_spans where materialization in (...) and coalesce("left", :until) >= :since`. **Deleted** (never drawn): C5 over `item_spans` |
| 10 | query | /api/query | any | **Deleted** (D9, 2026-11-30, awaiting the owner's review): its forms are components: line, area, stacked, step → C3 `time-chart`; bar → C4 `bars` (over time, C3 with `style: bars`); stat → C2; table → C1; graph → C6; scatter, phase → C13 `xy`; histogram, box → C15 `distribution`; heatmap → C16; candlestick → C17; bode, nyquist, pole-zero → C14 `frequency`. Its queries the component's `query:`, its options its `draw:` |
| 11 | diagram | /api/graph | S6/S7/S8 → C9/C10/C11 | **(b) custom, keep**: the three diagrams. Data from the model analysis (not a query); live values PromQL; the process map's counts SQL |
| 12 | ladder | /api/agents | S2 stat → C2 | SQL `select rung, count(*) from model_agents where name in (select name from model_contains where system = :system and kind = 'agent') group by rung` ⋈ `ergostat.agent` retired *View* | **Deleted** (round 6): C2 `count: true`, a query a rung (`all \| where kind = block and scope = $system and rung = R`) and a C2 of what stands out (`exception`, `hide_zero`) |
| 13 | agents | /api/agents | S2 → C1 (rung, bar) | SQL `model_agents` ⋈ `ergostat.agent` fields (last_run, outcome); runs and cost per block: PromQL `sum by (block) (sum_over_time(ergostat_run_cost_usd[$window]))` joined on block. *Dup-ish of runs' table* | **Deleted** (round 6): C1 of a block's readings over the window (`runs in window`, `cost in window`, `tokens in window`, `cpu in window`, `peak memory`, `exception`, `roles`, `last run`, `runs when`), `group: [rung]`, `totals` |
| 14 | daemons | /api/daemons (snapshot) | S2 → C1 | SQL over `ergostat.daemon` (state; fields pid, restarts, serves, alarm, why). **Deleted** (round 3): C1 with the model query `all \| where kind = daemon \| show name, object, state, why, serves, restarts, last line, in flight, concurrency, cpu, memory, alarm \| as table`, `quiet` (the daemon parts, as the engine last saw each) |
| 15 | agent-summary | /api/agents/A | S11 fields → C8 | SQL one row: `model_agents` (rung, machine, system, schedule, where defined) ⋈ `ergostat.agent` *View*. *Dup group: agent-summary, agent-what, agent-definition* | **Deleted** (round 6): C8 `format: fields` of a block's readings (`rung, machine, system, serves, engaged, mode, defined at, about`) |
| 16 | agent-what | /api/agents/A (+files) | S11 → C8 | SQL `select prompt, program, rule from model_agents where name = :agent`; its files' text: `file:` (D4) | Round 5: its prompt or program's text is the block's reading `prompt` (kept: by its rung, an AI agent's keys and wrapper, a narrow AI's specification, a decision's answers, a rule's law) | **Deleted** (round 6): C8 `format: markdown` of the block's reading `what` (by its rung), `says: "{what heading}"` |
| 17 | agent-definition | /api/agents/A | S11 yaml → C8 | SQL `select source from model_agents where name = :agent` *View* | **Deleted** (round 6): C8 `format: yaml` of `definition`, `says: "{defined at}"` |
| 18 | agent-place | /api/agents/A | S2 → C1 | SQL `select role, part, goal from model_loop_parts where agent = :agent` *View* | **Deleted** (round 6): C1 of `serves, roles, rung over versions, commanded by, commands, working now, on blocks` |
| 19 | agent-runs | /api/agents/A | S2 + S1 → C2, C3, C1 | split in three presets: tally by outcome (SQL `ergostat.run` group by outcome where block = :agent), cost (PromQL `ergostat_run_cost_usd{block="$agent"}`), latest runs (SQL `item_list` ⋈ fields, newest 10) | **Deleted** (round 6): C8 `layout: row` of its runs over the window and C1 of `runs` (a run's `lease`, `given back`, `asked`: the lease's end folded into its run in the index) |
| 20 | agent-log | /api/agents/A | S11 log-tail → C8 | `file:` its log, the last 40 lines (D4) | **Deleted** (round 5): C8 `format: log-tail, lines: 15` of `all \| where kind = block and name = A \| where log \| show log \| as document`, `quiet` |
| 21 | materializations | /api/items-overview | S3 → C1 (group: system; segments, sparkline) | SQL `select m.system, l.materialization, l.state, count(*) from item_list l join model_materializations m using (materialization) group by 1, 2, 3`; trend PromQL `sum(${materialization_metric}_items)`. Loses each card's state graph (a link to its page instead) | **Deleted** (round 6): a row repeated by materialization (`all \| where kind = materialization and scope = $system ... \| show quiet \| where not quiet`), each a C8 of its readings (`not finished`, `objects`, `arrivals`, `finished an hour`), a C6 of `where id = $row \| moves` and a stacked C3 of its states by stage; the quiet ones a C1 |
| 22 | items-by-materialization | /api/items | S3 → C1 (group) | SQL `select * from (select materialization, id, state, last, row_number() over (partition by materialization order by last desc) as k from item_list) where k <= :n` ⋈ `model_materializations` (system) | **Deleted** (round 6): C1 repeated by materialization (`repeat: {by: QUERY}`), each its own columns (`its fields`, `...`)
| 23 | materialization-now | /api/items-flow | S1 → C3 stacked | as states, `states: groups` summing by `model_states.group`. *Dup of states* | **Deleted** (round 6): as states, its `says:` with `[process map]({process map})`; the each-state toggle is the page's own states-over-time panel |
| 24 | materialization-model | /api/materializations/P | S2 → C1 | SQL `select kind, name, role from model_parts where reads = :materialization` (sensors, stocks, flows, goals) *View* | **Deleted** (round 6): C1 of `all \| materialization P \| counted \| as table` (each part, block, goal, loop and uncounted state with `why` it is there and its `link`), grouped by `kind` |
| 25 | materialization-definition | /api/materializations/P | S11 yaml → C8 (fold) | SQL `select source from model_materializations where materialization = :materialization` *View*. **Deleted**: C8 with the preset `materialization-definition` |
| 26 | materialization-summary | /api/items | S11 fields → C8 (heading) | SQL one row: `model_materializations` (id, description, system) ⋈ `count(*)` of `item_list` | **Deleted** (round 6): C8 `format: fields`, `heading`, `columns`, `under` of `where kind = materialization and name = P \| show name, title, id pattern, objects, not finished, system, description`
| 27 | materialization-states | /api/items | S5 → C6 (chip) | SQL nodes: `model_states` ⋈ counts now from `item_list`; edges: `materialization_steps` *View*. **Deleted** (round 2): C6 `graph` with the model query `materialization P \| moves \| as graph`, `draw: {select: {set: state}}` on a materialization's page (its list reads the variable) |
| 28 | item-list | /api/items | S2 → C1 (page, sort, search) | SQL over `item_list` ⋈ `item_fields` pivoted to the `show:` fields, `limit :n offset :offset`, `count(*) over ()` as total; the Inbox's waiting items → C12 | **Deleted** (round 6): C1 with `materialization P \| items \| show id, name, state, its fields, entered, events, latest, last`, `sizes`, `...` columns, `finished: hide`, `address: true`
| 29 | item-summary | /api/items/I | S11 fields → C8 | SQL one row of `item_list where id = :item`. Round 3: its estimate is the items' `expected done`, `expected by` and `expected why` (kept: its notes, its path in the diagrams) | **Deleted** (round 6): C8 `format: fields`, `layout: row`, `columns` of `item I \| items \| show notes, belongs to, materialization, state, ..., on the diagrams, examples` |
| 30 | item-why | /api/why | S2 steps → C1 | *Snap* `item_why(id, waits_on, says, href)` made for `:item` alone (why/). Round 3: `item $item \| items \| show waiting, next, why, evidence` reads it (kept: its evidence's links) | **Deleted** (round 6): C8 of `item I \| items \| show waiting, next, why, evidence \| where waiting`, `quiet`; `evidence` link pairs |
| 31 | item-relations | /api/items/I | S2 → C1 (link) | SQL `select relation, target from item_links where id = :item` *View* | **Deleted** (round 6): C1 of preset `item-relations`, `item $item \| items \| relations` (each related item's name, title, state, the relation's rule, what it waits on) |
| 32 | item-fields | /api/items/I | S11 fields → C8 | SQL `item_fields where id = :item` ⋈ `model_fields` (unit, declared) | **Deleted** (round 6): C8 of `item I \| items \| fields` (nested maps as rows, ids as links, `apart` folded) |
| 33 | item-refused | /api/items/I | S10 → C7 | *Record*: the refused changesets (not in the index's tables) | **Deleted** (round 5): C1 of `item I \| items \| refused \| as table` (the item's fold, one item's events), `quiet` |
| 34 | item-history | /api/items/I?log=25 | S10 → C7 (changes, page, live) | *Record*. The owner named it as maybe custom; it is C7 with `changes: true`: only its data is special | **Deleted** (round 4): C7 with `all \| item I \| items \| events \| where not type ~ claude.* \| as log`, `changes`, `page: 25`, `live`
| 35 | item-state-timeline | /api/items/I | S2 spans → C5 | SQL `select state as label, entered as start, "left" as end from item_spans where id = :item order by entered` | **Deleted** (round 6): C5 of preset `item-state-timeline`, `item $item \| items \| spans` (its moves, else its `state` field's changes; what moved it on hover) |
| 36 | item-field-chart | /api/items/I?history= | S1 → C3 | SQL long form `select at as time, field, value from item_numbers where id = :item and (:field is null or field = :field) order by at` | **Deleted** (round 6): C3 of `all \| item I \| items \| numbers \| as series`, `split: series`, `range: series` |
| 37 | item-events-histogram | /api/items/I?buckets=30 | S1 → C3 bars stacked | *Record* (an item's events by kind are not in the index). *Dup rendering of materialization-events* | **Deleted** (round 6): C3 of `all \| item I \| items \| buckets \| as series`, `stack: stacked`, `range: series`, `says:` its total and bucket |
| 38 | materialization-fields | /api/materialization-fields | S9 + S2 → C1 (histogram) | the materialization schema preset (C.2). *Replaced by it* | **Deleted** (round 6): C1 of `materialization P \| as schema` (its rows' `fold`, `description`, `from`, `unit`, `holds` and `not its type`); its endpoint deleted |
| 39 | materialization-events | /api/materialization-events (deleted) | S1 → C3 bars stacked (`style: bars, stack: stacked`) | SQL `select cast(at / :step as int) * :step as time, kind, sum(n) as n from materialization_events where materialization = :materialization and at >= :since and at < :until group by 1, 2` *View*. **Deleted**: the preset `materialization-events` |
| 40 | materialization-states-over-time | /api/items-flow | S1 → C3 stacked | as states, unfinished states only. *Dup of states*. **Deleted**: C3 `style: stacked` with `all \| materialization P \| states \| where not finished \| show items \| as series` |
| 41 | materialization-arrivals | /api/items-flow | S1 → C3 (coarsen) | SQL `select cast(at / :step as int) * :step as time, sum(from_state is null) as arrived, sum(to_state in (select state from model_states where materialization = :materialization and finished)) as finished from transitions where materialization = :materialization and at >= :since and at < :until group by 1 order by 1`. **Deleted**: the preset `materialization-arrivals` |
| 42 | materialization-stays | /api/materialization-stays (deleted) | S2 ranges → C4 | worked example C.1. **Deleted**: C4 with the preset `materialization-stays` |
| 43 | item-compare | /api/item-compare | S2 ranges → C4 (mark); S2 → C1 | split in two presets: its time in each state against the peers' p50 and p90 (C.1's query ⋈ its own `item_spans`), and its fields among its peers' (C.2's distribution, its value marked) | **Deleted** (round 6): C4 with `mark` of `item I \| items \| compare`, and C1 of `item I \| items \| placed`; its endpoint deleted |
| 44 | glance | /api/items-overview + /api/status | S2 stat → C2 (group, hide_zero) | SQL, one row a tile: work (each materialization's unfinished, `item_list`), modelling (`ergostat.inbox` waiting, `ergostat.model-change`, `ergostat.unexplained`, `ergostat.finding`, ...), health (`ergostat.run` arrived, `ergostat.alarm`, `ergostat.fault` open, `ergostat.daemon` given-up), each `union all` with its `grp`, `label`, `href` | **Deleted** (round 4): two C2 of model queries, `group`, `segments: by state`, `hide_zero`; the health `count: true`
| 45 | runs | /api/runs | S1 + S3 → C3, C1 | split: runs started per bucket by outcome (SQL over `item_list` ⋈ `item_fields` of `ergostat.run`, long form `time, outcome, n`), and each block's row (runs, failed, durations histogram, p50, p90, cost bar) | **Deleted** (round 6): C3 of SQL over `item_list` (time, outcome, count) and C1 of `where kind = block and scope = $system and ran` (`durations` a histogram cell, `took p50`, `took p90`, `cost in window`) |
| 46 | costs | /api/costs | S1 + S2 → C3, C4, C2 | split per resource: AI spend `sum(sum_over_time(ergostat_run_cost_usd{block=~"$system_blocks"}[1h]))`; CPU and memory from `ergostat_run_cpu`, `ergostat_run_memory` and the daemons' own; top consumers `topk(5, ...)` → C4; the day against its cap → C2 with `cap` from `model_budget` *View* | Round 4: `cap` built (kept: CPU and memory per consumer are in no metric a query reads) **Deleted** (round 6): a row of C3s of `$system \| costs \| show spend` (and `cpu`, `memory`) `\| as series` (a series a line: its own, each internal subsystem's), a C2 of its budgets' `spent` against `cap`, and a C1 of `$system \| costs \| first 8` (a row a consumer, a block or a daemon) |
| 47 | events | /api/events | S10 → C7 (filter) | *Record*: the event query (eventquery.py). D3 **Deleted** (round 7): C7 of `{events: "", system: $system}` (no query of its own: the newest events) with `filter` (its `remotes` among it), `address` (the filter kept in the page's address) and `read` (how the query was read); an item's AI sessions C18 of `all \| item $item \| sessions \| events \| as log` |
| 48 | goal-crossings | /api/loops/G | S2 → C1, or marks on C3 | **Deleted** (round 6): C1 with `goal G \| crossings` (time, crossing, value, how far, link) |
| 49 | goal-decisions | /api/loops/G | S10 → C7 | *Record*: its controller's decisions | **Deleted** (round 6): C1 of `all \| goal G \| decisions \| sort -count \| as table` (alike folded, each a link to the Events) |
| 50 | attention | /api/status | S3 → C1 (group) | SQL `union all` of `ergostat.goal` stuck (with *Snap* `goal_now.stops_at`), `ergostat.fault` open, `ergostat.finding` open, housekeeping; grouped by `part`. CLAUDE.md keeps decisions (the Inbox) apart from this | **Deleted** (round 4): C1 with the model query's `attention` step, `group: [group]`
| 51 | legend | none (static) | → C9/C10/C11 option `legend` | **goes away as a kind**: an option of the diagram it explains | **Deleted** (round 4): the diagram's `draw: {legend: true}`
| 52 | feedback-loops | /api/graph?view=dynamics | S2 → C1 | SQL `select loop, polarity, parts from model_loops where view = 'dynamics'` *View* (worked out once per model version). *Dup group: 52, 53, 54* | **Deleted** (round 4): C1 with the model query's `loops` step, `views: [dynamics]`
| 53 | control-loops | /api/graph?view=blocks | S2 → C1 | SQL `model_loops where view = 'blocks'` ⋈ `model_loop_parts` (agents, rung) | **Deleted** (round 4): C1 with `where kind = goal \| show name, state, keeps, r, value`, `views: [blocks]`
| 54 | diagram-materializations | /api/graph?view=process | S2 → C1 | SQL `model_materializations` ⋈ counts of `item_list`; since when: the record's first time (a `model_record` one-row view) **Deleted** (round 7): C1 of `$system \| where kind = materialization and drawn \| show name, objects, drawn, process map, read since, capped` (the process map's own readings of each materialization, the diagram's answer), `views: [process]`; a state's items now and its detail are the map's |
| 55 | quiet-systems | /api/systems | S2 → C1 | *Snap* `system_now(system, quiet, sentence)`. **Deleted** (round 3): C1 with `all \| where kind = system and quiet \| show name, quiet \| as table`, `quiet` (a system part's `quiet` reading) |
| 56 | goal-runbook | /api/loops/G | S11 markdown → C8 | SQL `select runbook, remedy from model_goals where goal = :goal` *View* | **Deleted** (round 6): C8 `format: fields` of a goal's readings (`state, keeps, why, value, how far, time off, times off, answers in, back in, slowest back, acted, open loop, remedy, control loop, description`) and C1 of `goal G \| loops` |
| 57 | goal-parts | /api/loops/G | S2 → C1 | SQL `model_loop_parts where goal = :goal` (sensor, controller, valves, stock; agent and rung); each part's last reading PromQL. *Dup group: 57, 61, 62* | **Deleted** (round 6): C1 of `all \| goal G \| parts \| as table` (its loop in order: agent, rung, last reading) |
| 58 | goal-control | /api/loop-control | S7 → C10 (`goal`); S2 → C1 | its loop drawn by the Blocks diagram scoped to the goal; the changes proposed: SQL over `ergostat.model-change` whose target is the goal; the identified model's numbers *Snap* `loop_analysis` | Round 4: its tuning, settling and saturation are a goal's readings (kept: the proposals' accept and dismiss) **Deleted** (round 6): C8 of `control says, law, process, fit, ...` and C1 of `goal G \| proposals` with `answer: control` |
| 59 | goal-stuck | /api/loops/G | S2 steps → C1; S2 → C4 funnel | *Snap* `goal_steps(goal, n, step, status, says, href)` (stuck.py), its changes funnel from `ergostat.model-change`. **Deleted** (round 3): two C1, `goal G \| steps \| as table` (each step linked, `to: path`; the one it stops at said) and `goal G \| funnel \| as table` (a bar a step), both `quiet` |
| 60 | goal-error | /api/loops/G | S1 → C3 (band) | PromQL its stock's metric; band from SQL `select setpoint, tolerance from model_goals where goal = :goal`; off-stretches as C3 `marks` from `transitions` | **Deleted** (round 6): C3 `mode: response` of `all \| goal G \| show r, y \| as series`, `says:` its `state, keeps, value, how far, trend` |
| 61 | goal-acting | /api/loops/G | S2 → C1 (rung) | SQL `model_loop_parts where goal = :goal and role in ('valve', 'block')` ⋈ runs of `ergostat.run` by block | **Deleted** (round 6): C1 of `goal G \| where kind = block \| show name, rung, state, failing, runs today, spend today` and C1 of `goal G \| where kind = block \| runs \| first 15` (a run's `rung`, `took`, `produced`, `error`) |
| 62 | goal-measure | /api/loops/G | S2 → C1 | SQL `model_loop_parts where goal = :goal and role = 'sensor'` ⋈ `model_parts` (measured from) | **Deleted** (round 6): C8 `format: fields` of `goal G \| where kind = goal \| show stock, sensors, last read, measured from, measured by` |
**Counts:** of the 62, **59 become presets (a)** of the general components (some splitting into two or three presets:
agent-runs, item-compare, runs, costs); **1 is custom, kept (b)**: `diagram`, the three diagrams; **2 stop being kinds**:
`query` (it is the general panel) and `legend` (an option of the diagrams); and the Inbox's cards, today a branch
inside `item-list`, are **C12, Decisions**, repeated by entry (D2). **Duplicate groups (8, 19 kinds):** states = materialization-now =
materialization-states-over-time; scope = goal-error; items = item-list; materialization-fields → materialization schema;
materialization-events and item-events-histogram (one preset, two scopes); feedback-loops, control-loops,
diagram-materializations (one view, three filters); goal-parts, goal-acting, goal-measure (one view by role);
agent-summary, agent-what, agent-definition (one row of `model_agents`).

Three kinds are **not drawn today** (`scope`, `items-graph`, `timeline`: `NotDrawn` in panels/kinds/core.tsx): their
presets are the first time they draw.

**Where the data is not yet in a store** (the honest part of the mapping): *Snap* rows (goals' live word and
performance, item-why, quiet systems, the stuck steps, the loop analysis) were to need derived views; the model query
reads them from the snapshot instead (round 3: computed readings of a goal, a sensor, a block, a daemon and a system;
a goal's `steps` and `funnel`; an item's why and estimate), and only a goal's performance and the loop analysis's
proposals are not read yet; *Record* rows (events,
item history, refused, an item's events per bucket, goal decisions) read the event record, the third source (D3);
`file:` rows read a file (D4).

## Appendix C. Worked examples

### C.0 The proposed views

All read only, all inside today's guards (5.3). Two kinds:

- **Index views** over tables the item index already has (spec/itemindex.py), written as the existing views are
  (`_itemviews._definitions`): `item_links(id, materialization, relation, target)` over `links`;
  `materialization_steps(materialization, from_state, to_state, n)` over `steps`; `materialization_events(materialization, kind, at, n)`
  over `kind_events`.
- **Model views** made from the model when a text names them, as temp tables (the precedent: `item_state_groups`,
  `item_stages` and `forecast_*`, made in Python in `_itemviews`): `model_materializations(materialization, id, system,
  description, grp, key, source)`, `model_states(materialization, state, ord, finished, grp)`, `model_fields(materialization,
  field, type, "values", fold, unit, description, is_key, computed, "from")`, `model_goals(goal, system, of, op,
  setpoint, tolerance, unit, description, runbook, remedy)`, `model_agents(name, rung, kind, system, machine,
  schedule, prompt, program, rule, source, file, line)`, `model_parts(kind, name, system, unit, reads)`,
  `model_loop_parts(goal, role, part, agent, rung)`, `model_loops(view, loop, polarity, parts)`,
  `model_contains(system, kind, name, ancillary)`, `model_budget(line, daily, by)`. Each is a function of the model's
  version, so it is made once per version and cached, never per row of the record (MEMORY: long-run slowdown).
- **Derived views** (*Snap*) are made the same way from the snapshot, with a `computed` column, as `forecast_*` is.

Both kinds are listed by `views()`, so the query editor completes their names and columns (`/api/query/fields`).

**Built (d1f58f50f, datasources/_itemviews.py):** the three index views; and of the model views
`model_materializations(materialization, id, system, description, key, source)`, `model_states(materialization, state, ord,
finished)`, `model_fields` (as above), `model_goals(goal, system, of, op, setpoint, tolerance, unit, description)` and
`model_contains(system, kind, name, ancillary)`, made once per model version. Not built: `grp` on
`model_materializations` and `model_states`, `runbook` and `remedy` on `model_goals`, `model_agents`, `model_parts`,
`model_loop_parts`, `model_loops`, `model_budget`, and the derived views: what they were for is answered by the
model query instead where it is answered at all (5.1a).

### C.1 "Time in each state" (materialization-stays): SQL + bars

Then (its endpoint deleted in round 2 of phase 6): `GET /api/materialization-stays?materialization=P` (spec/itemstats.py `stays`): over the moves of the newest 2,000
items, per state left, the count, p50, p90 (nearest rank), longest and mean, states in the materialization's order;
drawn as a table of StayBars (median solid, 90th percentile lighter) with p50, p90 and the count.

The query:

```sql
with recent as (                                   -- the newest 2,000 items, as today
  select id from item_list where materialization = :materialization order by last desc limit 2000
), stays as (
  select s.state, s."left" - s.entered as took
  from item_spans s join recent r on r.id = s.id
  where s.materialization = :materialization and s."left" is not null      -- a stay counts once it has ended
)
select st.state,
       percentile(st.took, 50) as p50,
       percentile(st.took, 90) as p90,
       max(st.took) as longest,
       count(*) as stays
from stays st left join model_states m on m.materialization = :materialization and m.state = st.state
group by st.state
order by coalesce(m.ord, 1e9), st.state
```

`percentile` is the item views' own aggregate (`_ranked`, 0 to 100, interpolated as `percentile_cont`); today's
endpoint takes the nearest rank, so a p90 over few stays may differ slightly (D6). `model_states` is the one new
view it needs; without it the order is alphabetical.

The answer is a table (`state` a dim; `p50`, `p90`, `longest`, `stays` measures: today's `_frame` already accepts
it). The configuration:

```yaml
- panel: bars
  title: Time in each state
  query: {preset: materialization-stays}
  draw:
    category: state
    range: [p50, p90]          # the median solid, the 90th percentile lighter, to the scale's most
    format: duration
    columns: [p50, p90, stays] # said beside each bar
    hover: "{state}: median {p50}, 90th percentile {p90}, longest {longest}, over {stays} stays"
    empty: No item has left a state yet.
```

and the preset, in `presets.yaml`, is that `query.sql` and that `draw`, with `materialization` its one parameter.

### C.2 The materialization schema panel (new)

What the owner asked for: the materialization's key, prominently; then each field with its type, its declared values,
how many distinct values it takes (arity), its share of nulls, and a mini histogram (categories when there are few
values, n buckets when it is numeric).

It is **C1, the table**, with a `histogram` column, over one SQL query on the item views plus the definition's
key and types, which the index does not hold.

**How the definition gets in: model views, not a generator. Recommended.** The two candidates:

- a *generator* that writes the definition as literal `values (...)` rows into the SQL: the expansion the editor
  shows is then a wall of literals, stale the moment the model changes, and every other query that wants a field's
  type or unit (item-fields, item-list's columns, the goals' units) needs the generator again;
- *model views* (`model_materializations`, `model_fields`, `model_states`: C.0), made from the model when the text names
  them, as the forecast's tables are: the query stays plain SQL any panel can write, joins the definition to what the
  objects hold in one statement, and the editor completes the columns.

The views win: one place, any query, and a definition is data like any other (invariant 11: `computed` and
"declared or not" are columns, so declared and inferred stay distinguishable).

The rows (one a field, every declared field and every field an object holds):

```sql
with objs as (select count(*) as n from item_list where materialization = :materialization),
f as (select field, value, typeof(value) as t from item_fields where materialization = :materialization),
names as (select field from model_fields where materialization = :materialization
          union select distinct field from f),
st as (select n.field, count(f.value) as filled, count(distinct f.value) as arity,
              sum(f.t in ('integer', 'real')) as numeric, min(case when f.t in ('integer', 'real') then f.value end) as lo,
              max(case when f.t in ('integer', 'real') then f.value end) as hi
       from names n left join f on f.field = n.field group by n.field),
cats as (select field, value, count(*) as c,
                row_number() over (partition by field order by count(*) desc) as k
         from f group by field, value),
bins as (select f.field, min(9, cast(10 * (f.value - st.lo) / (st.hi - st.lo) as int)) as b, count(*) as c
         from f join st using (field)
         where f.t in ('integer', 'real') and st.hi > st.lo and st.arity > 12 group by 1, 2),
hist as (select st.field,
                case when st.arity > 12 and st.numeric = st.filled and st.hi > st.lo then
                  json_object('kind', 'buckets', 'lo', st.lo, 'hi', st.hi,
                              'rows', (select json_group_array(json_array(b, c)) from bins where bins.field = st.field))
                else
                  json_object('kind', 'categories', 'distinct', st.arity,
                              'rows', (select json_group_array(json_array(value, c)) from cats
                                       where cats.field = st.field and k <= 8))
                end as spread
         from st)
select st.field,
       coalesce(m.type, 'not declared') as type,
       m."values" as declared,
       h.spread,
       coalesce(m.is_key, 0) as is_key,
       st.arity,
       round(1.0 * st.filled / nullif(objs.n, 0), 3) as filled,
       round(1.0 - 1.0 * st.filled / nullif(objs.n, 0), 3) as nulls
from st join hist h using (field) cross join objs
left join model_fields m on m.materialization = :materialization and m.field = st.field
order by is_key desc, m.field is null, st.field
```

Text columns come first and numbers after, as today's `_frame` requires; `spread` is the nested S4 cell (2.S2),
parsed because the panel declares it a `histogram` column.

A one-row `head` query for the caption, where the key is said first:

```sql
select m.id, m.key, m.description, (select count(*) from item_list
       where materialization = :materialization) as objects
from model_materializations m where m.materialization = :materialization
```

Cost: bounded by the objects the materialization holds now (`item_fields` is one row an object's field), not by the
record. Today's `materialization-fields` samples the newest 2,000; the preset may do the same (`recent` as in C.1) if a
materialization grows past what 10 s allows (the guard stops it with `limit` either way).

The configuration:

```yaml
- panel: table
  title: Its schema
  query:
    - {id: rows, preset: materialization-schema}
    - {id: head, preset: materialization-schema-head}
  draw:
    caption: "key {key} · id {id} · {objects} objects"     # from head, drawn above the table, large
    columns:
      - {name: field, format: text}
      - {name: type, format: text}
      - {name: declared, format: json, title: values}
      - {name: arity, format: number, title: distinct}
      - {name: nulls, format: bar, unit: share}
      - {name: spread, format: histogram}
    emphasis: is_key                                        # key fields first, marked
```

---

## The owner's decisions (2026-11-29)

- **D1. The lists are fixed.** *"What matters is that we have a fixed list of data shapes and rendering types, and
  that introducing new ones is a slow steady process with reviews and user approval."* Sections 2 and 3, with the
  restored families, are the starting set.
- **D2. The Inbox** is the Decisions component (C12), drawn once per entry by *repeat by*, over a query that answers
  the entries: type, subject, verb, change (with its diff), evidence, from, age, and the action buttons.
- **D3. The event record is a data source.** The Events page's query box (now the Query page's, on the events source) is a query engine already
  (eventquery.py); it is the third source for now, beside `promql` and `sql`, for the log shape (S10) and what is
  counted from the record. (Amended 2026-11-29 in NOTES.md: four sources, D7.)
- **D4. A panel may read a file:** a file as a document (S11), or a component that takes a file's path from a field
  of its data (inside the project only, as `GET /api/file` serves it).
- **D5. Defaults are copied when edited.** A built-in default dashboard is copied into the owner's YAML when they edit
  it, and drifts from ergostat's over upgrades; that is fine. Presets are copied into a panel, not linked.
- **D6. Interpolated percentiles are fine.**
- **D7. Four sources, each a query language** (2026-11-29). `promql`, `sql`, `events` and `model`. *"A model query is
  a source, and it is a source because it has a query grammar that can be written in text ... it has a query language,
  and it generates a result set in one of our supported data shapes."* The model query is the common interface of the
  components; its editor is the query language in a query box, not a form. The grammar and its answers are the
  proposal [model-query](bible/proposals/model-query.md), revision 3, accepted by the owner the same day.
- **D8. The Transcript is a component** (C18, 2026-11-29): the owner approved it from the component sheets, the one
  addition the five Story 1 directions needed. It takes the log shape with the *transcript* profile.

## The owner's decisions (2026-12-04)

- **Dialogs** (the proposal [dialogs.md](bible/proposals/dialogs.md), revision 2, approved with every open question as
  recommended): B3 with a panel by reference, never a new behaviour; a side sheet, not a centred box; `dialog=` in the
  address, one history entry, never a path; always one panel; the rule set for dialog, page and side panel adopted
  into DESIGNING-PAGES.md; C18 with `send:` a chat wherever it is drawn (the agent page too), the harness's prompt
  folded; later, the side panel itself this frame. Built: its first build (the proposal's 10a and 12).
- **Block symbols** (the proposal [block-symbols.md](bible/proposals/block-symbols.md), revision 2, accepted): no
  component and no shape; one field on S7 and the rows, `mark` (a maths tree, a sketch, its source), drawn by C10 in
  both its drawings. A resident is *f*(*x*, ·) with its reset and *x*₀; a block that steps a setting by its goal's
  error alone is Σ *f*(*e*ₖ) (*K*ᵢ only with `gain:`); the mark on top and the `function:` word beneath it, both inside
  the box. Not built yet: its first build is the proposal's section 11.

## Decisions awaiting the owner's review

- **D9 (Claude, 2026-11-30, for the owner's review): the query panel folded into the components; every general
  component draws a table answer by defaults.** AWAITING THE OWNER'S REVIEW: decided by the coordinator while the
  owner was away, after the owner found two ways to make a chart (the components and the `query` panel's ~17 chart
  families) confusing and asked for one level: a panel is a query, a kind and options, and changing the kind keeps the
  query and draws it again. The owner on pivots: *"OLAP and pivot tables had a clear data shape that could be rendered
  by several chart types, so the user experience was that their query would get rendered in some way by every chart
  type, it just wouldn't necessarily be what you intended, and you would continue adjusting it until it looks good."*
  - C13 to C17 are kinds of their own: `xy` (scatter, phase, line over a number), `frequency` (bode, nyquist,
    pole-zero), `distribution` (histogram, box), `heatmap`, `candlestick`, each `{panel, query, draw}` with the
    family's options. The duplicates map onto components: line → `time-chart`; bar → `bars` (over time, a
    `time-chart` of bars); stat → `stat`; table → `table`; graph → `graph`.
  - `query` is in `DELETED`: a dashboard naming it is `bad-dashboard`, the error writing the component its `form:`
    names, its queries as `query:` and its options as `draw:` (spec/query_panel.py).
  - The pivot rule (2.15): every general component draws any table answer by defaults and says what it assumed in
    the editor's preview; the special ones say what they need, and the Kind select greys them (5.4).
  - Not ported: the bar family's vertical orientation and value labels (bars are horizontal with their numbers
    beside); the line family's `step-before` and `step-middle` on the time chart (each draws as `step`); a `gradient`
    fill (drawn as `area`); the old editor's generator shortcut forms (a generator entry `{source: items | moves |
    counts | series | events, ...}` still works in a component's `query:`, edited in its YAML).
- **The Datasheet (C19) and S2's *datasheet* profile (the coordinator on the owner's instruction, 2026-12-16; for the
  owner's review, overturnable by the owner).** The proposal [record-shape.md](bible/proposals/record-shape.md),
  reviewed in [record-shape-review.md](bible/proposals/record-shape-review.md), adopted with changes: named
  `datasheet` (the record is the event record); no new shape (S2's *datasheet* profile, not S14); C19 split out of C8,
  taking its fields, `layout: row`, `arrange: shape` and the page head, C8 left as text in a format; the model query's
  `as datasheet` (`of fields`, `of readings`, `per item`, a bracket of options, the same day made words after `as` by the owner: `as graph nodes as schema`);
  `as schema` drawn by C19; C6's
  `node.datasheet` and `edge.orders` (the ERD, fan-out on its edges, layers from the relations' `precedence:`);
  `items | as table` with no `show` drawing the items' own fields. Not built: the loop as a graph of datasheets,
  datasheets side by side, readings as bars.
