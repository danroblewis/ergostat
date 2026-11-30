# The Design Bible

> **Status: ADOPTED as the starting set (owner, 2026-11-29).** The shapes (section 2), the renderings each allows
> (2.15) and the components (section 3) are the fixed lists. Changing them is a slow, reviewed process the owner
> approves (4.4). The owner's decisions on the open questions are recorded at the end. What is still a proposal is
> marked **[proposed]**: the new views and parameters of the query layer, and the per-kind presets of appendix B,
> each settled when its phase is built. The migration is in [roadmap/panels-consolidation.md](roadmap/panels-consolidation.md).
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
  query: {preset: projection-stays}    # or {sql: ...}, {promql: ...}, or a generator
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

**[proposed]** a `kind` on each series (`level`, `rate`, `count`), so levels and rates are kept apart without the
caller knowing which ref is a stock.

- **Produced by:** PromQL (every range query: `sum by (state) (gap_items)`); SQL whose first column is `time` (wide:
  a column a series) or, **[proposed]**, long form `time, <label>, value` (a series per label: today `_frame`
  refuses text after the time column); the generators `series`, `counts`, `moves` (query/sources.py); `frequency`
  (x is a number: Hz); `x: {type: category | bins}` (query/parse.py).
- **Evidence:** chart, states, projection-now, projection-states-over-time, projection-arrivals, projection-events,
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
  - *points*: `x`, `y`, optional `label`, `href`. Evidence: cycle-time (a dot an item).
  - *ranges*: `category`, `lo`, `hi`, optional `mark`, `count`. Evidence: projection-stays, item-compare.
  - *steps*: `n`, `step`, `status`, `says`, `href`: an ordered list, the first that stops marked. Evidence:
    goal-stuck, the correction funnel.
  - *actions*: a `verbs` column (a list), each a button that answers the row. Evidence: the Inbox cards.
- **Rejected as shapes, folded into the table:** stat, intervals/spans, points/scatter, ranges, funnels, decision
  lists, loop lists. Each is a table whose columns play the profile's roles.

### S3. Pivot (OLAP)

A table whose leading dimensions form a hierarchy, with measures aggregated at each level.

```jsonc
{ "shape": "pivot",
  "dims": [ {"name": "system"}, {"name": "projection"}, {"name": "state"} ],   // outermost first
  "measures": [ {"name": "items", "agg": "sum"}, {"name": "unfinished", "agg": "sum"} ],
  "rows": [ ["factory", "gap", "review", 4, 4], ... ],   // leaf rows, as a table's
  "totals": true }                                       // the component adds each level's subtotal
```

- **Produced by:** SQL `group by` over the dimensions (the wire form is a table; the panel declares which dims are
  the hierarchy, so the shape costs the server nothing new).
- **Evidence:** projections (by system), items-by-projection (system, projection, its newest items), glance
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
- **Evidence:** projection-fields (a number's histogram with its median, a time's earliest and latest, a text's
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
- **Evidence:** projection-states (a state graph: a chip a state, an arrow a move), items-graph (items and their
  relations), the `graph` query source.
- **Merged in:** the state machine of one projection is a graph of `state` nodes and `move` edges (it is also the
  process model of one projection: S8 scoped). One shape, two components can take it (C6, C11).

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
stock, flow, auxiliary, system (boxed, with `quiet`), edges of kinds flow and information, `loops`.

- **Produced by:** ergostat's model analysis (graph.py, dynamics.py, fold.py) from the model, its readings the
  latest values from PromQL. Not a SQL or PromQL query: the model is the source.
- **Evidence:** diagram (view dynamics), feedback-loops, the Overview's reduced diagram.

### S7. Control sub-model

The Blocks view: sensors, controllers, valves, blocks, setpoints, signals, control loops (each with its goal and
what acts for it, by rung). Today `GET /api/graph?view=blocks` (blockdiagram.py `diagram`) and, for one goal,
`GET /api/loop-control`.

- **Produced by:** the model analysis, as S6. **Evidence:** diagram (blocks), control-loops, goal-control,
  goal-parts.

### S8. Process model

Projections and their states, items' moves between them (counts, times), the projections' since-when and the
states items are in now. Today `GET /api/graph?view=process` (process.py).

- **Produced by:** SQL over `transitions`, `item_list` and **[proposed]** `projection_steps` (C.0); the layout is
  the component's. **Evidence:** diagram (process), diagram-projections, projection-states (one projection).

### S9. Projection schema

What a projection is, as its definition declares it: not in the index's tables, so not in SQL today.

```jsonc
{ "shape": "projection-schema",
  "projection": "gap", "id": "gap/*", "key": ["repo", "number"], "system": "factory",
  "states": [ {"name": "open", "ord": 0, "finished": false, "group": "waiting"}, ... ],
  "fields": [ {"name": "priority", "type": "values", "values": ["low", "high"], "fold": "replace",
               "unit": null, "description": "...", "key": false, "computed": false, "from": null} ] }
```

- **Produced by:** **[proposed]** the model views `model_projections`, `model_states` and `model_fields` (C.0),
  joined in SQL with what the objects hold (`item_fields`). Appendix C.2 recommends the views over a generator.
- **Evidence:** projection-fields, projection-definition, item-list (its `show:` columns), item-fields (units,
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
{ "shape": "document", "format": "markdown" | "yaml" | "json" | "code" | "log-tail" | "fields", "text": "...",
  "value": {...} }       // fields: a JSON object drawn as name: value (a one-row table also draws so)
```

- **Produced by:** a literal in the panel (a note); a text column of a one-row SQL answer (a goal's runbook, an
  agent's block as written, a projection's definition); a file inside the project (`GET /api/file`: an agent's
  prompt or log: D4).
- **Evidence:** note, agent-definition, agent-what, agent-log, projection-definition, goal-runbook, item-fields,
  item-summary, agent-summary, projection-summary.
- **Merged in:** the key-value document (an item's fields) is `format: fields`.

### 2.15 Which renderings each shape allows

The editor reads this matrix from code (`ergostat/web/ui/src/lib/forms.ts`: the families' registry, each family's
`shapes`, ported from the old panels.js and frames.js). It offers only the renderings the answer's shape allows;
when someone picks a rendering first, it says what shape that needs and how to ask for it (each family's `reshape`).

| shape | renderings it allows |
|---|---|
| series | line (and area, stacked, step), bar, stat, table, histogram (of its values) |
| series with roles input and output | scatter, phase portrait |
| series with the candle roles | candlestick |
| table of one dimension | bar, table, stat (one row), line (a numeric dimension) |
| table of two dimensions or more | table; pivot it first for bar or line |
| points | line, scatter, heatmap; phase portrait when time-ordered |
| distribution (bins) | histogram, bar; heatmap when over time |
| distribution (samples, quartiles) | box plot; histogram (samples) |
| response | Bode, Nyquist; pole-zero map from a model |
| graph | graph, heatmap (its matrix), table (its edges) |
| dynamics, control, process sub-model | the Dynamics, Blocks and Process diagrams |
| log | the event list |
| document | the document |

### Shapes considered and not kept

Candidates looked at, and where each went:

| candidate | verdict | why |
|---|---|---|
| state machine | merged into S5/S8 | a projection's states and moves are a graph; at scale, the process model of one projection |
| event list / log | **kept** (S10) | nested data, folding, per-event diffs |
| distribution / histogram | **kept** (S4) | nests in a table cell |
| single value with context (stat) | table profile *stat* | every stat kind reads as rows: label, value, unit, href, level |
| intervals / spans | table profile *spans* | lane, start, end, label |
| key-value document | merged into S11 | `format: fields` |
| decision list | table profile *actions* | rows of `ergostat.inbox` items with a `verbs` column (D2) |
| points / scatter | **kept** (S12) | the server's own shape; scatter and phase portrait draw it |
| funnel / steps | table profile *steps* | an ordered table |
| frequency response | **kept** (S13) | the server's `response` shape |
| forecast fan, candles | merged into S1 | lo/hi roles; OHLC roles |

## 3. The components

Eighteen components: eight general ones (C1 to C8), the three diagrams (C9 to C11), the Inbox's decisions (C12),
the five chart families restored from 2026-11-22 (C13 to C17), and the Transcript (C18, added 2026-11-29), each with the options it had then. Each is named with
the shapes it takes, its options, and what it is built from today (its look is the existing component's, so the
"screenshot" of each is that component on today's page: the address given).

### C1. Table — takes S2, S3

The workhorse: most kinds become a table.

- `columns`: which, in order, each `{name, title, format, width, align, unit}`. **Formats:** `text`, `number`
  (decimals, unit), `duration`, `time` / `ago`, `bar` (bar-in-cell, scaled to the column's most, or to `cap`),
  `segments` (a stacked bar of a distribution cell: items by state), `sparkline` (a series cell, or a second query's
  series matched to the row by `join`), `histogram` (a distribution cell: categorical when few values, buckets when
  numeric), `link` (to an item, projection, agent, goal or dashboard: built by lib/hrefs.ts, never written by hand),
  `chip`: **not allowed** (DESIGN.md §8.1: no chips, a state is a word in a column; to be removed) (a state, with its finished/open colour), `rung` (an agent's rung: invariant 4), `json`, `actions` (the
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
- **Built from:** components/Table.tsx (DataTable), items.tsx ItemsTable, GoalsTable, the stays table and MiniHist
  in panels/kinds/stats.tsx, runs' DurHist. Seen at `/factory/qa/note` (the item list), `/goals`.

### C2. Stat tiles — takes S2 (profile *stat*), S1 (each series' last)

- `value` (a column, or a series' `last` / `max` / `median over the window`), `label`, `unit`, `decimals`, `of`,
  `href`, `level`, `spark` (a series cell, drawn small), `cap` (a bar of value against cap: a day's spend against
  its budget), `group` (tiles grouped under headings, a dim), `hide_zero` (a tile with nothing to show is not drawn:
  glance's rule).
- **Built from:** overview.tsx TileView and StatesBar, PanelView's `stat` form. Seen on `/overview` (At a glance).

### C3. Time chart — takes S1

- `style`: `line`, `step`, `area`, `stacked`, `bars` (over time), `points` (a dot each: cycle time).
- `split`: by `role` (levels and rates are never one plot: each its own pane, headed with its unit, as the chart
  kind does now) or by `unit`; `legend` (with `last`, `max`); `y` (min, max, log); `band` (a region shaded from two
  values or a one-row query: a goal's setpoint and tolerance); `fan` (lo/hi roles); `marks` (times marked from a
  table: crossings); `coarsen` (buckets summed so at most N are drawn: projection-arrivals' rule).
- Built (2026-11-29, the component sheets' options v1 to v3 use; panel `time-chart`): `style`, `split`, `series` (a
  query's style and dash: lines in ink told apart by dash), `legend: end`, `y.clip` (cut with a break, named), `band`
  (a setpoint a muted dash, two values shaded), `marks` with `label` and `delta`, `mode: response` (panes y and r with
  the met band, e, u as impulses over its `effort` bar: the model query `goal g | show r, y, e, u | as series` answers
  each its role, r's band and u's runs), `limits: xmr` with `exclude`, `empty` (`{say, head}`); a query entry's
  `kind`, `role`, `unit` and `name` say how it is drawn.
- **Built from:** charts/Plot.tsx and Chart.tsx (uPlot), FlowChart.tsx (stacked states). Seen on `/overview` (its
  stocks, its flows).

### C4. Bars — takes S2 (category and measures; profile *ranges*), S4

- `category`, `value` (one or several, `stacked`), `range` (`[lo, hi]`: the median solid, the 90th percentile
  lighter), `mark` (one value marked on the bar: an item against its peers), `orientation`, `format`, `count` (a
  column said beside each bar), `top` (the N largest), `histogram` (an S4: a bar a bucket or a category).
- **Built from:** charts/Bars.tsx, StayBar in stats.tsx, costs' TopBars. Seen on a projection's page (Time in each
  state).

### C5. Spans (timeline, Gantt, band) — takes S2 (profile *spans*)

- `lane` (a column, or `{column, link}`; one lane: a band), `start`, `end` (null: open, drawn to now), `label`,
  `emphasis` (a true column's spans in full ink, the rest lighter: it replaces `colour`, since a hue for data is not
  allowed: DESIGN.md §8.1), `range` (the window, or the spans' own), `open` (a span's click), and (2026-11-29, the
  component sheets) `lanes` (kept when empty), `still_open` (outline or dashed), `now`, `label_at` (inside, after,
  auto, hover); a span whose start is its end is a tick.
- **Built from:** charts/ItemCharts.tsx StateTimeline. Seen on an item's page (Its states over time). Also draws the
  Timeline the old page had (not ported: README).

### C6. Graph — takes S5

- `layout` (`layered` left to right or top to bottom: ELK), `node` (its label, a measure shown in it, its style by
  kind or flag: `chip` for states, faded for not reached, double-boxed for finished), `edge` (its label from a
  measure: a move's count), `counts` (with or without numbers), `select` (a node's click: filters a list bound to it,
  or follows its link).
- **Built from:** components/StateGraph.tsx and items.tsx ProjectionGraph. Seen on a projection's page (Its states).

### C7. Log — takes S10

- `fold` (runs of identical events folded), `detail` (a click opens the event beside the page), `changes` (each
  event with the move and the field changes it made: an item's history), `page` (server paging, `after` for what is
  new: a live tail), `filter` (the filter bar: the query box, unexplained only, the scope's words, show runs).
- **Data:** the event record, the third source (D3). **Built from:** components/events.tsx EventsTable, recordEvents.tsx, itemParts.tsx ItemHistory. Seen on
  `/events`, an item's page (History).

### C8. Document — takes S11

- `format` (markdown, yaml, json, code, log-tail, fields), `fold` (shown when asked: "As the model defines it"),
  `lines` (a log's tail: the last N), `heading` (its level, when the document is a page's head: a projection's name).
- **Built from:** Markdown.tsx (Markdown, Code), itemParts.tsx ItemFields, JsonValues.tsx, ui.tsx Meta (a
  key-value list), agents/AgentSections.tsx LogTail. Seen on an agent's page.

### C9. Dynamics diagram — takes S6 · C10. Blocks diagram — takes S7 · C11. Process map — takes S8 (and S5)

The three diagrams (invariant 9: the diagram is primary). Custom by nature: their shapes are ergostat's own
sub-models, drawn as each discipline draws them (docs/MODELLING-WELL.md).

- Shared options: `system`, `compact` (flows or signals alone, ergostat's own subsystems left out), `controls`
  (views, the system drawn, zoom, export), `legend` (**[proposed]**: how to read it, drawn with it: replaces the
  `legend` kind), `goal` (Blocks: one goal's loop: replaces goal-control's drawing), `projection` (Process: one
  projection).
- C11's own (a diagram panel's `draw:`, spec/dashboards.py `DRAW_DIAGRAM`; the sheet K-Process, v3's proposals 1 and
  4): `node {wip, median, tokens}`, `tokens_most`, `counts`, `times`, `hide_unreached`, `grid`, `value_stream {steps,
  suppliers, owner, queues, bottleneck, ladder}`, `empty`. Any of them draws the map on a fixed column grid
  (components/diagram/processGrid.ts): short names in the boxes, the full name on hover, counts in the gap above each
  line, bypasses and returns in strips outside the row, a finished state double-ruled. Their numbers are the
  projection's readings (model query 5.6) in the `as process` answer: `states`, `ladder`, `blocks`. `source: try` is
  not built: a change records its draft's body, not its try's states and moves, and folding the draft again would
  read the record.
- **Built from:** components/diagram/ (DiagramCanvas, the three drawings, ELK, libavoid). Seen at `/diagrams`.

### C12. Decisions — takes S2 (profile *actions*), drawn once per entry (owner, 2026-11-29)

What waits on the owner (the Inbox). A query answers the inbox's entries as a table (a row an entry, over
`ergostat.inbox`'s items); the panel is **repeated by** its rows (the old page's *repeated panels*, by a variable or
a query's rows: restored with this component), and the Decisions component draws one entry. Its fields, in the
structure the owner asked for: **type** (what kind of decision), **subject** (what it is about), **verb** (what is
asked: approve, accept, deny, done), **change** (what it would change, with its diff), **evidence** (what was found,
and by whom: the first two shown, the rest a click away), **from** (who or what asks), **age**, and its **action
buttons** (the row's `verbs`, answered as *Actions are not queries* below says).

- **Built from:** components/Decisions.tsx. Seen at `/inbox`.

### C13. XY — takes S12, S1 (two signals), S2 (two measures)

The old `plots-xy.js`: a **scatter** (`size`: a point size or a numeric field whose area it shows; `opacity`;
`trend`: none or linear, its slope and R² said; `color_by`: series or a field) and a **phase portrait** (one signal
against another in time order: `direction` marks, `fade` older points, `markers` for start and end, desired levels
dashed). Also the line whose X is a number, not time (`style` linear, smooth, step-after, step-before, step-middle;
`fill`; `stack`; `points`; `nulls`).

### C14. Frequency — takes S13

The old `plots-freq.js`: a **Bode plot** (magnitude in dB over phase in degrees on one log frequency axis;
`coherence`: shade, hide-low, off; `phase_wrap`: unwrapped, wrapped), a **Nyquist plot** (equal axes, the unit
circle, the critical point −1, arrows the way frequency rises; `unit_circle`, `mirror`, `coherence`) and a
**pole-zero map** (the s-plane with its unstable half shaded, or the z-plane's unit circle). An estimate where
coherence is low is shown as unreliable, never dropped quietly.

### C15. Distribution — takes S4, S1

The old `plots-dist.js`: a **histogram** (`bins` auto (Freedman-Diaconis) or N; `cumulative`; `normalize`: count,
percent, density; `stack`) and a **box plot** (`whiskers`: tukey, min-max, p5-p95; `outliers`; `orientation`;
`violin`: a kernel density of the same values).

### C16. Heatmap — takes S12, S4 (bins over time), S5 (its adjacency matrix)

The old `plots-heat.js`: points counted into cells of X by a binned Y, or a histogram's buckets over time (the
latency heatmap: each bucket a row labelled by its bounds), or a graph's adjacency matrix; its scale in a margin
(`y_bins`, `scale` linear or log, `palette` sequential or diverging, `empty` blank or zero).

### C17. Candlestick — takes S1 (candle roles)

The old `plots-candle.js`: each bucket's open, high, low and close (`style`: candle, ohlc-bar, hollow; `volume`: a
count pane under it; `up_is`: good or bad).

### C18. Transcript — takes S10 (profile *transcript*) (owner, 2026-11-29)

An AI session's record as a conversation: the `claude.*` events of one `session` item (transcripts.py), threaded by
`causedby`. User and assistant messages as markdown; each tool call one line (the tool's name, then its command or
key argument in mono), opening to its input JSON; a result cut to `cut` lines with "Show all N lines"; thinking
folded to one line with its tokens; a right margin per turn of its number, tokens in and out, and cost; a live tail
while the session runs. Not C7 with options: a turn is several records, a call is paired with its result, the text is
markdown, and the cost is per turn.

- Options: `fold` (`tools`, `thinking`), `cut`, `margin`, `live`, `controls` (Expand all, Show its thinking, Raw
  JSON), `links`, `who`, `order`.
- Scope: `:session` from the address, or `$session` set by a click on a table of sessions beside it (B2).
- Uses: every AI block's sessions (drafter, model-reviewer, modeller, redesigner, improver), and a person's own
  `claude` sessions run as agents. The sheet: the component sheets' Transcript (2026-11-29).

### C13 is not a component: actions are not queries

A button that answers something (approve, deny, done, accept a change, overrule a verdict) writes; a query never
does. A configuration names an **action set** (`answer: inbox`), never a URL: the action sets are a fixed list in
the server, each one of the writes ergostat already has (POST `/api/inbox/ID/VERB`, `/api/action/...`,
`/api/verdict/...`, `/api/intent/...`, `/api/control/...`, `/api/proposals/ID/accept`). The row's `verbs` column says
which buttons it gets; the component posts `{set, id, verb, input}`; after it answers, the panel asks its query
again. A public reader is refused every action, as every write is today.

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
3. The data is not yet in either store (`promql` or `sql`): first ask whether it should be an object (a projection
   folded from events: CLAUDE.md, *The page*) or a model view (C.0).
4. Two existing uses would be drawn differently for the same data, or one page would draw the same thing twice.
5. The owner asked for something that sounds like a new kind of panel.

Then: is it a new **option** on an existing component (a column format, a style)? That is a small change, reviewed
as code. Is it a new **component** or **shape**? That is the process in 4.4, and you stop and ask.

### 4.3 A use case is a configuration

A panel is `{panel: COMPONENT, query: ..., draw: {...options}, title, note, size, fit, quiet}`, in YAML:

```yaml
- panel: table
  title: Its fields
  query: {preset: projection-schema, projection: $projection}
  draw: {columns: [field, type, values, filled, nulls, distinct, spread], emphasis: key}
```

- `query:` is one of: `{sql: TEXT}`, `{promql: TEXT}`, `{preset: NAME, ...its parameters}`, or a generator
  (`{items: {...}}`, `{series: ...}`, the shortcuts query/sources.py writes). Several queries are a list, each with
  an `id` (a graph's nodes and edges; a table's sparkline column; a caption's `head`).
- `draw:` holds the component's options, by the names section 3 gives.
- Parameters come from the page's address (`$system`, `$projection`, `$item`, `$agent`, `$goal`) and its window
  (section 5).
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
(VictoriaMetrics), `sql` (the item views of the projections' SQLite), `events` (the record: D3) and `model` (the model
query, a graph query over the model that answers S5, S6, S7, S8 or, for its parts' readings, S1 and S2: proposal
[model-query](bible/proposals/model-query.md)). A model query writes the PromQL, SQL and event queries its answer needs
and asks them; they are shown, never edited (the model query is). Model queries are the components' common interface;
hand-written PromQL and SQL are for the edge cases. A panel's `query:` is the text of one of the four, or something
that **writes** SQL or PromQL:

- a **generator** (the shortcuts: item fields, moves, states, series, item sets): it expands to one query of one
  source, and the answer already carries what it asked (`compiled: [{source, text}]`, query/engine.py);
- a **preset**: a named configuration whose query is SQL or PromQL text with parameters (appendix B gives each).

The editor shows the expansion and lets it be edited (5.3); an edited expansion is saved as plain `sql:` or
`promql:`. Nothing else is a data source; a sensor that reads an external system is a sensor.

### 5.2 Parameters and the window

- **SQL: bound, never written in.** The window is bound today (`:since`, `:until`, `:step`: datasources/sql.py).
  **[proposed]** The address's words are bound the same way: `:system`, `:projection`, `:item`, `:agent`, `:goal`
  (and the list's `:n`, `:offset`, `:q`, `:sort`), as SQLite parameters. No value can change what a query means,
  so SQL keeps refusing text interpolation (`_interpolate.py`: "fail closed"). A preset therefore reads the
  stable views filtered by `projection = :projection`, never a projection's own view by name (a view name cannot
  be a parameter; and `ergostat.*` projections have no own view, their names not being plain words).
- **PromQL: interpolated by position**, as today (`$name`, escaped for where it stands: a string, a regex after
  `=~`, a bare name). **[proposed]** derived words the page binds beside the address's: `$projection_metric` (the
  projection's PromQL name, promnames.py: `gap` for `gap`, `merging_gap` when prefixed), `$system_stocks`,
  `$system_flows`, `$system_blocks` (the names the system contains, as a list for `=~`), and `$window` (the page's window as a duration, for a range selector).
- **Scoping by system** in SQL: **[proposed]** `model_contains(system, kind, name)` (C.0), so `system: $system`
  is a join, not client-side filtering as `scopedBy` does now.

### 5.3 How the server runs it

One endpoint for both sources already exists: `GET /api/query?q=` (base64url JSON of `{queries, since, until,
points}`), each query `{source: promql | sql, text, vars}` or a generator (query/parse.py), every answer `{id, shape,
...}` (query/engine.py `answer`). Its guards stay as they are:

- **SQL:** one SELECT; the text is prepared first on an empty stand-in of the index under SQLite's authorizer (only
  SELECT, only the views and the text's own `WITH` names, only the functions in `FUNCTIONS`), then run on a
  read-only connection whose temp views are the only readable tables; 10 s, 5,000 rows, 8 MB, 16 MB a value
  (`_itemviews.check`, `opened`).
- **PromQL:** a range query to VictoriaMetrics only, held to the project's series by `extra_label=project=KEY`;
  4,000 characters, 50 series, 1,000 points, 10 s.
- A public reader (`open: read`) is refused both, as now.

**[proposed]** changes: a SQL query's `params` (the bound words of 5.2: names from a fixed list, values short
text or numbers); the long-form series and nested-cell columns of 2.S1/S2 in `_frame`; the model views and index
views of C.0. One endpoint stays one endpoint: splitting it would split the cache, the budget (`REQUEST_SECONDS`)
and the batching a dashboard's panels share.

### 5.4 What the editor becomes

1. **The query** decides what can draw it: the dropdown of renderings lists those its answer's shape allows (2.15),
   the rest greyed with the shape each needs and how to ask for it. Picking a rendering first works too: the editor
   then says what shape it needs.
2. **Preset** picker beside it: "start from" a preset (Time in each state, Projection schema, Goals, ...), filtered
   to those whose shape the component takes. Choosing one fills the query and the options; nothing stays linked
   (D5).
3. **The query** next: SQL or PromQL in the query editor (components/query/QueryEditor: completion of views,
   columns, metric names), or a generator's form with its **expansion shown beneath it, editable** ("Edit as SQL"
   turns it into plain SQL). The answer's shape and its first rows shown under it (LivePreview).
4. **How it is drawn** last: the component's options as a form (from its declared options), the columns of the
   answer offered by name.
5. The YAML, as the model will hold it, stays the advanced view, editable.

---

## Appendix A. Where configurations live

**Today (verified 2026-11-29):**

1. **The model's YAML, `dashboards:`** (spec/dashboards.py `take`), in each file; under a file whose `defaults:`
   sets a system, named `SYSTEM.NAME`. A dashboard named as one of ergostat's own pages (`overview`, `diagrams`,
   `goals`, `agents`, `events`, `inbox`: spec/routes.py `DEFAULTS`, spec/dashboards.py `BUILTIN`) replaces that page
   for that system; one with `page: agent | goal | item | projection` draws in place of that page; `nav:` puts it in
   the nav bar.
2. **Each projection's own:** `projections: P: dashboards: {list, show}`, drawn at `/P` and at each of its items.
3. **The built-in defaults are in the page's code**, not in Python: `ergostat/web/ui/src/lib/pages.ts` holds every
   page's panel list (`OVERVIEW_PANELS`, `GOALS_PANELS`, `ITEM_PANELS`, `PROJECTION_PANELS`, ... and `PAGES`).
   spec/routes.py `DEFAULTS` only names the pages (their addresses); `dashboard_api.default(spec)` makes the model's
   `default` dashboard in Python (each top system's measures and goals).
4. **The in-page editor's Save** (EditableDashboard → `POST /api/dashboards/save`, web/numbers_api.py `save` →
   numbers/display.py `save`) writes the dashboard into the YAML where it belongs (the system's file, or the
   projection's `dashboards:`), comments kept, as a display change that must pass `check` and change nothing but
   dashboards, accepted at once and so recorded as a model change (proposals). Reset (`/api/dashboards/reset`) takes
   it out again; Keep (`/api/propose?keep=dashboard`) makes the same change pending, for Accept.
5. **Nothing of a dashboard is kept anywhere else.** An edit under way is React state only, lost on reload. The
   browser keeps only: the projection workbench's draft (sessionStorage, lib/kept.ts) and each goal's status
   hysteresis (localStorage, lib/goals.ts), neither of them configuration. No JSON file holds dashboards.

**Where they should live:** all in YAML, in one format. The owner's stay where they are (1, 2, 4); a built-in
default is copied into the owner's YAML when they first edit it, and drifts from ergostat's after that (D5). The
built-in defaults move out of `lib/pages.ts` into YAML shipped in the package (`ergostat/web/pages.yaml`), read by
the server and served to the page, with the presets beside them (`ergostat/web/presets.yaml`), so a default page
and the owner's replacement of it are the same thing written in the same words, and a preset is configuration, not
code.

## Appendix B. The 62 kinds mapped **[proposed]**

> **As built (2026-11-29): 9 deleted.** The owner approved deleting the kinds that are redundant and unused, with no
> migration. `items`, `scope`, `items-graph`, `timeline`, `projection-definition`, `projection-events`,
> `projection-arrivals`, `projection-stays` and `projection-states-over-time` are not kinds of panel any more: each row
> below says **Deleted**. A dashboard that names one is a model error that says the component and query to write
> (spec/dashboards.py `DELETED`). `diagram` and `query` are kept by design. The other 51 are kept because their
> replacement draws less; what each lacks is in the inventory,
> [roadmap/panels-consolidation.md](roadmap/panels-consolidation.md). Two mappings below proved short of the kind they
> replace and keep it: `projection-fields` (the schema preset lacks each field's description, fold, `from:`, values not
> of its type, keys and lengths) and the `item-relations` and `item-state-timeline` presets (the waiting note and each
> relation's rule; the band from a `state` field's changes and the moving event's why).

Legend: **(a)** a preset: its query and its component; **(b)** custom, keep, with why. *Dup* marks kinds that are
the same use as another. *View* marks a query that reads a proposed view (C.0). *Snap* marks data that today lives
only in the engine's snapshot and enters SQL as a derived view (as the forecast's `forecast_*` tables already do:
made in Python when a text names them, `_itemviews._forecast_tables`). *Record* marks data from the event record, the third source (D3).

Abbreviations in SQL: `P = :projection`, a goal's object id `'ergostat.goal/' || :goal`.

| # | kind | today (endpoint) | shape → component | query (preset) |
|---|---|---|---|---|
| 1 | note | none | S11 → C8 | literal `text:` (markdown) |
| 2 | goals | /api/loops?perf=1 | S2 → C1 (chip, sparkline, link) | SQL: `ergostat.goal` items (`item_list` state) ⋈ `model_goals` (of, op, setpoint, unit) ⋈ `item_fields` (value, off_by); *Snap* `goal_now` (live word, time off, back in, performance); spark column: PromQL `{__name__=~"$system_stocks"}` joined on `of` |
| 3 | chart | /api/series | S1 → C3 (split: role) | PromQL `{__name__=~"$refs"}`, or with `system`: `{__name__=~"$system_stocks"}` and `...$system_flows` (generator `series`) |
| 4 | items | /api/items | S2 → C1 | generator `items` (item sets: state, where, moved, through, followed, search) → SQL over `item_list`, `item_labels`, `transitions`. *Dup of item-list*. **Deleted**: C1 with the model query `all \| projection P \| items \| where state = S \| as table` |
| 5 | states | /api/items-flow | S1 → C3 stacked | PromQL `sum by (state) (${projection_metric}_items)`. *Dup: states = projection-now = projection-states-over-time* |
| 6 | cycle-time | /api/items-flow | S1 → C3 points | SQL `select last as time, last - first as took from item_list where projection = :projection and state in (select state from model_states where projection = :projection and finished) and last >= :since and last < :until order by last` *View* |
| 7 | scope | /api/loop-scope (not drawn) | S1 → C3 band | as goal-error. *Dup of goal-error*. **Deleted** (never drawn): C3 `mode: response` with `all \| goal G \| show r, y, e, u \| as series` |
| 8 | items-graph | /api/items-graph (not drawn) | S5 → C6 | SQL nodes `item_list`, edges `item_links` *View*. **Deleted** (never drawn): C1 over `item_links` (C6 is not built) |
| 9 | timeline | /api/items-graph (not drawn) | S2 spans → C5 | SQL `select id as lane, state as label, entered as start, "left" as end from item_spans where projection in (...) and coalesce("left", :until) >= :since`. **Deleted** (never drawn): C5 over `item_spans` |
| 10 | query | /api/query | any | **goes away as a kind**: it is the general panel. Its forms map: line, area, stacked, step, bar → C3; stat → C2; table → C1 |
| 11 | diagram | /api/graph | S6/S7/S8 → C9/C10/C11 | **(b) custom, keep**: the three diagrams. Data from the model analysis (not a query); live values PromQL; the process map's counts SQL |
| 12 | ladder | /api/agents | S2 stat → C2 | SQL `select rung, count(*) from model_agents where name in (select name from model_contains where system = :system and kind = 'agent') group by rung` ⋈ `ergostat.agent` retired *View* |
| 13 | agents | /api/agents | S2 → C1 (rung, bar) | SQL `model_agents` ⋈ `ergostat.agent` fields (last_run, outcome); runs and cost per block: PromQL `sum by (block) (sum_over_time(ergostat_run_cost_usd[$window]))` joined on block. *Dup-ish of runs' table* |
| 14 | daemons | /api/daemons (snapshot) | S2 → C1 | SQL over `ergostat.daemon` (state; fields pid, restarts, serves, alarm, why) |
| 15 | agent-summary | /api/agents/A | S11 fields → C8 | SQL one row: `model_agents` (rung, machine, system, schedule, where defined) ⋈ `ergostat.agent` *View*. *Dup group: agent-summary, agent-what, agent-definition* |
| 16 | agent-what | /api/agents/A (+files) | S11 → C8 | SQL `select prompt, program, rule from model_agents where name = :agent`; its files' text: `file:` (D4) |
| 17 | agent-definition | /api/agents/A | S11 yaml → C8 | SQL `select source from model_agents where name = :agent` *View* |
| 18 | agent-place | /api/agents/A | S2 → C1 | SQL `select role, part, goal from model_loop_parts where agent = :agent` *View* |
| 19 | agent-runs | /api/agents/A | S2 + S1 → C2, C3, C1 | split in three presets: tally by outcome (SQL `ergostat.run` group by outcome where block = :agent), cost (PromQL `ergostat_run_cost_usd{block="$agent"}`), latest runs (SQL `item_list` ⋈ fields, newest 10) |
| 20 | agent-log | /api/agents/A | S11 log-tail → C8 | `file:` its log, the last 40 lines (D4) |
| 21 | projections | /api/items-overview | S3 → C1 (group: system; segments, sparkline) | SQL `select m.system, l.projection, l.state, count(*) from item_list l join model_projections m using (projection) group by 1, 2, 3`; trend PromQL `sum(${projection_metric}_items)`. Loses each card's state graph (a link to its page instead) |
| 22 | items-by-projection | /api/items | S3 → C1 (group) | SQL `select * from (select projection, id, state, last, row_number() over (partition by projection order by last desc) as k from item_list) where k <= :n` ⋈ `model_projections` (system) |
| 23 | projection-now | /api/items-flow | S1 → C3 stacked | as states, `states: groups` summing by `model_states.group`. *Dup of states* |
| 24 | projection-model | /api/projections/P | S2 → C1 | SQL `select kind, name, role from model_parts where reads = :projection` (sensors, stocks, flows, goals) *View* |
| 25 | projection-definition | /api/projections/P | S11 yaml → C8 (fold) | SQL `select source from model_projections where projection = :projection` *View*. **Deleted**: C8 with the preset `projection-definition` |
| 26 | projection-summary | /api/items | S11 fields → C8 (heading) | SQL one row: `model_projections` (id, description, system) ⋈ `count(*)` of `item_list` |
| 27 | projection-states | /api/items | S5 → C6 (chip) | SQL nodes: `model_states` ⋈ counts now from `item_list`; edges: `projection_steps` *View* |
| 28 | item-list | /api/items | S2 → C1 (page, sort, search) | SQL over `item_list` ⋈ `item_fields` pivoted to the `show:` fields, `limit :n offset :offset`, `count(*) over ()` as total; the Inbox's waiting items → C12 |
| 29 | item-summary | /api/items/I | S11 fields → C8 | SQL one row of `item_list where id = :item` |
| 30 | item-why | /api/why | S2 steps → C1 | *Snap* `item_why(id, waits_on, says, href)` made for `:item` alone (why/) |
| 31 | item-relations | /api/items/I | S2 → C1 (link) | SQL `select relation, target from item_links where id = :item` *View* |
| 32 | item-fields | /api/items/I | S11 fields → C8 | SQL `item_fields where id = :item` ⋈ `model_fields` (unit, declared) |
| 33 | item-refused | /api/items/I | S10 → C7 | *Record*: the refused changesets (not in the index's tables) |
| 34 | item-history | /api/items/I?log=25 | S10 → C7 (changes, page, live) | *Record*. The owner named it as maybe custom; it is C7 with `changes: true`: only its data is special |
| 35 | item-state-timeline | /api/items/I | S2 spans → C5 | SQL `select state as label, entered as start, "left" as end from item_spans where id = :item order by entered` |
| 36 | item-field-chart | /api/items/I?history= | S1 → C3 | SQL long form `select at as time, field, value from item_numbers where id = :item and (:field is null or field = :field) order by at` |
| 37 | item-events-histogram | /api/items/I?buckets=30 | S1 → C3 bars stacked | *Record* (an item's events by kind are not in the index). *Dup rendering of projection-events* |
| 38 | projection-fields | /api/projection-fields | S9 + S2 → C1 (histogram) | the projection schema preset (C.2). *Replaced by it* |
| 39 | projection-events | /api/projection-events | S1 → C3 bars stacked | SQL `select cast(at / :step as int) * :step as time, kind, sum(n) as n from projection_events where projection = :projection and at >= :since and at < :until group by 1, 2` *View*. **Deleted**: the preset `projection-events` |
| 40 | projection-states-over-time | /api/items-flow | S1 → C3 stacked | as states, unfinished states only. *Dup of states*. **Deleted**: C3 `style: stacked` with `all \| projection P \| states \| where not finished \| show items \| as series` |
| 41 | projection-arrivals | /api/items-flow | S1 → C3 (coarsen) | SQL `select cast(at / :step as int) * :step as time, sum(from_state is null) as arrived, sum(to_state in (select state from model_states where projection = :projection and finished)) as finished from transitions where projection = :projection and at >= :since and at < :until group by 1 order by 1`. **Deleted**: the preset `projection-arrivals` |
| 42 | projection-stays | /api/projection-stays | S2 ranges → C4 | worked example C.1. **Deleted**: C4 with the preset `projection-stays` |
| 43 | item-compare | /api/item-compare | S2 ranges → C4 (mark); S2 → C1 | split in two presets: its time in each state against the peers' p50 and p90 (C.1's query ⋈ its own `item_spans`), and its fields among its peers' (C.2's distribution, its value marked) |
| 44 | glance | /api/items-overview + /api/status | S2 stat → C2 (group, hide_zero) | SQL, one row a tile: work (each projection's unfinished, `item_list`), modelling (`ergostat.inbox` waiting, `ergostat.model-change`, `ergostat.unexplained`, `ergostat.finding`, ...), health (`ergostat.run` arrived, `ergostat.alarm`, `ergostat.fault` open, `ergostat.daemon` given-up), each `union all` with its `grp`, `label`, `href` |
| 45 | runs | /api/runs | S1 + S3 → C3, C1 | split: runs started per bucket by outcome (SQL over `item_list` ⋈ `item_fields` of `ergostat.run`, long form `time, outcome, n`), and each block's row (runs, failed, durations histogram, p50, p90, cost bar) |
| 46 | costs | /api/costs | S1 + S2 → C3, C4, C2 | split per resource: AI spend `sum(sum_over_time(ergostat_run_cost_usd{block=~"$system_blocks"}[1h]))`; CPU and memory from `ergostat_run_cpu`, `ergostat_run_memory` and the daemons' own; top consumers `topk(5, ...)` → C4; the day against its cap → C2 with `cap` from `model_budget` *View* |
| 47 | events | /api/events | S10 → C7 (filter) | *Record*: the event query (eventquery.py). D3 |
| 48 | goal-crossings | /api/loops/G | S2 → C1, or marks on C3 | SQL `select at, from_state, to_state from transitions where id = 'ergostat.goal/' \|\| :goal and at >= :since order by at desc` (how far off at each: needs the move's event data, D3) |
| 49 | goal-decisions | /api/loops/G | S10 → C7 | *Record*: its controller's decisions |
| 50 | attention | /api/status | S3 → C1 (group) | SQL `union all` of `ergostat.goal` stuck (with *Snap* `goal_now.stops_at`), `ergostat.fault` open, `ergostat.finding` open, housekeeping; grouped by `part`. CLAUDE.md keeps decisions (the Inbox) apart from this |
| 51 | legend | none (static) | → C9/C10/C11 option `legend` | **goes away as a kind**: an option of the diagram it explains |
| 52 | feedback-loops | /api/graph?view=dynamics | S2 → C1 | SQL `select loop, polarity, parts from model_loops where view = 'dynamics'` *View* (worked out once per model version). *Dup group: 52, 53, 54* |
| 53 | control-loops | /api/graph?view=blocks | S2 → C1 | SQL `model_loops where view = 'blocks'` ⋈ `model_loop_parts` (agents, rung) |
| 54 | diagram-projections | /api/graph?view=process | S2 → C1 | SQL `model_projections` ⋈ counts of `item_list`; since when: the record's first time (a `model_record` one-row view) |
| 55 | quiet-systems | /api/systems | S2 → C1 | *Snap* `system_now(system, quiet, sentence)` |
| 56 | goal-runbook | /api/loops/G | S11 markdown → C8 | SQL `select runbook, remedy from model_goals where goal = :goal` *View* |
| 57 | goal-parts | /api/loops/G | S2 → C1 | SQL `model_loop_parts where goal = :goal` (sensor, controller, valves, stock; agent and rung); each part's last reading PromQL. *Dup group: 57, 61, 62* |
| 58 | goal-control | /api/loop-control | S7 → C10 (`goal`); S2 → C1 | its loop drawn by the Blocks diagram scoped to the goal; the changes proposed: SQL over `ergostat.model-change` whose target is the goal; the identified model's numbers *Snap* `loop_analysis` |
| 59 | goal-stuck | /api/loops/G | S2 steps → C1; S2 → C4 funnel | *Snap* `goal_steps(goal, n, step, status, says, href)` (stuck.py), its changes funnel from `ergostat.model-change` |
| 60 | goal-error | /api/loops/G | S1 → C3 (band) | PromQL its stock's metric; band from SQL `select setpoint, tolerance from model_goals where goal = :goal`; off-stretches as C3 `marks` from `transitions` |
| 61 | goal-acting | /api/loops/G | S2 → C1 (rung) | SQL `model_loop_parts where goal = :goal and role in ('valve', 'block')` ⋈ runs of `ergostat.run` by block |
| 62 | goal-measure | /api/loops/G | S2 → C1 | SQL `model_loop_parts where goal = :goal and role = 'sensor'` ⋈ `model_parts` (measured from) |

**Counts:** of the 62, **59 become presets (a)** of the general components (some splitting into two or three presets:
agent-runs, item-compare, runs, costs); **1 is custom, kept (b)**: `diagram`, the three diagrams; **2 stop being kinds**:
`query` (it is the general panel) and `legend` (an option of the diagrams); and the Inbox's cards, today a branch
inside `item-list`, are **C12, Decisions**, repeated by entry (D2). **Duplicate groups (8, 19 kinds):** states = projection-now =
projection-states-over-time; scope = goal-error; items = item-list; projection-fields → projection schema;
projection-events and item-events-histogram (one preset, two scopes); feedback-loops, control-loops,
diagram-projections (one view, three filters); goal-parts, goal-acting, goal-measure (one view by role);
agent-summary, agent-what, agent-definition (one row of `model_agents`).

Three kinds are **not drawn today** (`scope`, `items-graph`, `timeline`: `NotDrawn` in panels/kinds/core.tsx): their
presets are the first time they draw.

**Where the data is not yet in a store** (the honest part of the mapping): *Snap* rows (goals' live word and
performance, item-why, quiet systems, the stuck steps, the loop analysis) need derived views; *Record* rows (events,
item history, refused, an item's events per bucket, goal decisions) read the event record, the third source (D3);
`file:` rows read a file (D4).

## Appendix C. Worked examples

### C.0 The proposed views

All read only, all inside today's guards (5.3). Two kinds:

- **Index views** over tables the item index already has (spec/itemindex.py), written as the existing views are
  (`_itemviews._definitions`): `item_links(id, projection, relation, target)` over `links`;
  `projection_steps(projection, from_state, to_state, n)` over `steps`; `projection_events(projection, kind, at, n)`
  over `kind_events`.
- **Model views** made from the model when a text names them, as temp tables (the precedent: `item_state_groups`,
  `item_stages` and `forecast_*`, made in Python in `_itemviews`): `model_projections(projection, id, system,
  description, grp, key, source)`, `model_states(projection, state, ord, finished, grp)`, `model_fields(projection,
  field, type, "values", fold, unit, description, is_key, computed, "from")`, `model_goals(goal, system, of, op,
  setpoint, tolerance, unit, description, runbook, remedy)`, `model_agents(name, rung, kind, system, machine,
  schedule, prompt, program, rule, source, file, line)`, `model_parts(kind, name, system, unit, reads)`,
  `model_loop_parts(goal, role, part, agent, rung)`, `model_loops(view, loop, polarity, parts)`,
  `model_contains(system, kind, name, ancillary)`, `model_budget(line, daily, by)`. Each is a function of the model's
  version, so it is made once per version and cached, never per row of the record (MEMORY: long-run slowdown).
- **Derived views** (*Snap*) are made the same way from the snapshot, with a `computed` column, as `forecast_*` is.

Both kinds are listed by `views()`, so the query editor completes their names and columns (`/api/query/fields`).

### C.1 "Time in each state" (projection-stays): SQL + bars

Today: `GET /api/projection-stays?projection=P` (spec/itemstats.py `stays`): over the moves of the newest 2,000
items, per state left, the count, p50, p90 (nearest rank), longest and mean, states in the projection's order;
drawn as a table of StayBars (median solid, 90th percentile lighter) with p50, p90 and the count.

The query:

```sql
with recent as (                                   -- the newest 2,000 items, as today
  select id from item_list where projection = :projection order by last desc limit 2000
), stays as (
  select s.state, s."left" - s.entered as took
  from item_spans s join recent r on r.id = s.id
  where s.projection = :projection and s."left" is not null      -- a stay counts once it has ended
)
select st.state,
       percentile(st.took, 50) as p50,
       percentile(st.took, 90) as p90,
       max(st.took) as longest,
       count(*) as stays
from stays st left join model_states m on m.projection = :projection and m.state = st.state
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
  query: {preset: projection-stays, projection: $projection}
  draw:
    category: state
    range: [p50, p90]          # the median solid, the 90th percentile lighter, to the scale's most
    format: duration
    columns: [p50, p90, stays] # said beside each bar
    hover: "{state}: median {p50}, 90th percentile {p90}, longest {longest}, over {stays} stays"
    empty: No item has left a state yet.
```

and the preset, in `presets.yaml`, is that `query.sql` and that `draw`, with `projection` its one parameter.

### C.2 The projection schema panel (new)

What the owner asked for: the projection's key, prominently; then each field with its type, its declared values,
how many distinct values it takes (arity), its share of nulls, and a mini histogram (categories when there are few
values, n buckets when it is numeric).

It is **C1, the table**, with a `histogram` column, over one SQL query on the item views plus the definition's
key and types, which the index does not hold.

**How the definition gets in: model views, not a generator. Recommended.** The two candidates:

- a *generator* that writes the definition as literal `values (...)` rows into the SQL: the expansion the editor
  shows is then a wall of literals, stale the moment the model changes, and every other query that wants a field's
  type or unit (item-fields, item-list's columns, the goals' units) needs the generator again;
- *model views* (`model_projections`, `model_fields`, `model_states`: C.0), made from the model when the text names
  them, as the forecast's tables are: the query stays plain SQL any panel can write, joins the definition to what the
  objects hold in one statement, and the editor completes the columns.

The views win: one place, any query, and a definition is data like any other (invariant 11: `computed` and
"declared or not" are columns, so declared and inferred stay distinguishable).

The rows (one a field, every declared field and every field an object holds):

```sql
with objs as (select count(*) as n from item_list where projection = :projection),
f as (select field, value, typeof(value) as t from item_fields where projection = :projection),
names as (select field from model_fields where projection = :projection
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
left join model_fields m on m.projection = :projection and m.field = st.field
order by is_key desc, m.field is null, st.field
```

Text columns come first and numbers after, as today's `_frame` requires; `spread` is the nested S4 cell (2.S2),
parsed because the panel declares it a `histogram` column.

A one-row `head` query for the caption, where the key is said first:

```sql
select m.id, m.key, m.description, (select count(*) from item_list
       where projection = :projection) as objects
from model_projections m where m.projection = :projection
```

Cost: bounded by the objects the projection holds now (`item_fields` is one row an object's field), not by the
record. Today's `projection-fields` samples the newest 2,000; the preset may do the same (`recent` as in C.1) if a
projection grows past what 10 s allows (the guard stops it with `limit` either way).

The configuration:

```yaml
- panel: table
  title: Its schema
  query:
    - {id: rows, preset: projection-schema, projection: $projection}
    - {id: head, preset: projection-schema-head, projection: $projection}
  draw:
    caption: "key {key} · id {id} · {objects} objects"     # from head, drawn above the table, large
    columns:
      - {name: field, format: text}
      - {name: type, format: chip}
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
- **D3. The event record is a data source.** The Events page's query box is a query engine already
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
