# Making sensible dashboards and panels

For people and agents building a dashboard in ergostat. Every page of ergostat's is a dashboard, a grid of panels, and
every one is edited where it is drawn (SPEC §4f, *Editing in place*): **Edit** in the page's heading, then drag
panels into place and to their widths (or use the arrow keys on a panel's handle), remove, add and set up panels, and **Save** writes it to the model's YAML where it belongs (a materialization's list and
show under the materialization, a declared dashboard where it is, Goals, Agents and Record by their names). A page drawn
from a default offers a second Save, for every such page in the project (*Save for every overview in this project*,
*Save for every item of every materialization*): written under `pages:` in the main ergostat.yaml and drawn wherever that
page is, over the chosen design's (SPEC §4f, *The project's own pages*); edit mode says what the page is drawn from,
**Revert to the design's** takes it out, and **Copy as a design** gives `pages:` as a design's JSON. An item's page
(an agent's and a goal's too) offers a third, first: *Save for this item only*, kept under its materialization by the item's
key (`dashboards: items: KEY:`) and drawn for that item alone, **Revert** taking it out (SPEC §4f, *One item's own
page*). The nav bar's
**+**, shown on hover, starts a new one, saved under a name and put in the nav bar. A panel is a query and a kind of
panel that draws it: `{panel: KIND, query: ..., draw: ...}`, the kind one of the Design Bible's components
(docs/DESIGN-BIBLE.md, section 3), its query the queries it asks of `GET /api/query` (SPEC §4e) and `draw:` how it is
drawn. Changing a panel's kind keeps its query and draws it again. Every panel below is a real one, written as the
model's `dashboards:` holds it (in JSON, one panel a block): a test puts each in a dashboard of the example model,
checks it as `ergostat check` does, and asks its queries of the query API (see *How this document is checked*, at the
end).

The diagrams come first in ergostat (CLAUDE.md, invariant 9): a dashboard is for the numbers a diagram does not
show at a glance, read by someone who has a decision to make.

**One level.** The `query` panel kind is gone (2026-11-30, D9, awaiting the owner's review): its chart families are
components (`line`: `time-chart`; `bar`: `bars` over categories, a `time-chart` with `style: bars` over time; `stat`,
`table`, `graph`: their own; `scatter`, `phase`: `xy`; `histogram`, `box`: `distribution`; `heatmap`; `candlestick`;
`bode`, `nyquist`, `pole-zero`: `frequency`, its family as `draw.form`). A component's `query:` is a list of entries,
each with an `id`: a PromQL, SQL or model query's text under its source's name (`{promql: TEXT}`, `{sql: TEXT}`,
`{model: TEXT}`), or a generator's query (`{source: moves | counts | items | series | events, ...}`, as written
below), its `name` the series' words. A dashboard that still says `panel: query` is refused by `ergostat check`, the error writing the component to use
instead. Every general component draws any table answer by defaults (the first text or time column its category or
X, the numbers its measures), so a query can be tried under each kind until it looks right. A dashboard may declare
`variables:` its panels read, and a panel says what a
click, a hover or a drag does (`on:`, `axis:`, `repeat:`, `live:`: the Bible's 5.5). ergostat's own pages are one
set of default dashboards (`current`; the alternative designs v1 to v5 were removed on 2026-12-05, the Bible's 5.6).

## 1. Start from the question and the decision

Before a panel, write two lines:

- **The question** it answers, in the words of the person who asks it: "is work flowing?", "are we spending more than
  we planned?".
- **The decision** its answer supports: "if completions fall below arrivals for a day, add an agent to *working*";
  "if today's cost passes the budget, pause the AI tier".

The question becomes the panel's `title`, the decision its `note`. **A panel with no decision is removed**: if no
answer it could give would change what anyone does, it is decoration, and it costs a query on every refresh and a
moment of every reader's attention. "Interesting" is not a decision. A panel kept only "in case" is a log search
waiting to be asked when the case comes.

## 2. Layout

- **The headline state first**: the top row answers "is everything all right?" in one look, as a few stat panels
  (size `s`, a quarter of the row each), each with its goal in its note.
- **Then rates**: what is flowing in and out, a row of time charts, lines or bars (size `m`, half the row).
- **Then detail**: where it is stuck, what it cost by group, the tables for looking things up (size `l` or `full`).
- **Few panels.** A dashboard holds at most 32; a good one has six to twelve. Past one screen, split it into a second
  dashboard for a second audience, not a longer page.
- **One time range.** Every panel reads the dashboard's one window and the same moment (the page asks for all of them
  together); never give a panel a window of its own to make it look better. A day is the usual window for running
  work, a week or four for trends.
- **Related panels aligned**: arrivals above completions, in the same columns and the same size, so their time axes
  line up and the cursor, shared across the page, reads both at one moment.
- **Refresh** no faster than the panels change: 1m or 5m for most work; 10s only while watching a change go out.
- **Rows** group panels under a title that folds (each viewer's fold remembered in their browser; `collapsed: true`
  folded until opened; `collapsed: $VARIABLE` folded while the address chooses that variable, as a materialization's list
  folds *About this kind of item* while filtered to a state). Rows don't nest; at most 12, and their panels count toward the dashboard's panels. A row's
  `repeat:` draws the whole row once per value of a variable (`$VARIABLE`) or row of a query (`{by: QUERY}`), each
  copy's panels reading `$row` (the first column) and, in SQL, the row's other columns by name (`:name`); its title is a template of
  them. Repeat a row when several panels are about one thing, so each thing's panels stay together:

  ```yaml
  panels:
    - row: "Desk: {name}"                 # its title: words, or a template ({column}, {column|FORMAT})
      repeat: {by: {sql: "select id, name from desks"}}   # or repeat: $desk, a variable with values:
      collapsed: false
      panels:
        - {panel: stat, title: Waiting, query: {sql: "select count(*) as n from ticket where desk = :row"}}
        - {panel: table, title: Oldest, query: {sql: "select id, opened from ticket where desk = :row order by opened limit 5"}}
  ```

  Edit, then **Add row**; drag a panel onto a row's heading to put it in that row, above or below everything to take
  it out; a row's handle moves it with its panels; Save writes it as above.

## 3. Choosing the measure

| What it is | Ask for | Not |
|---|---|---|
| A flow (things happening: arrivals, completions, events) | a **rate**: `transform: rate` with `rate_per`, or bars per fixed `bucket` | a count per automatic bucket, whose size changes with the window |
| A stock (a level: a backlog, items in a state) | a **count** or level: `counts`, or a `series` with `agg: last` | a sum over time, which adds up a level as if it flowed |
| A duration (time in a state, a run's length) | **percentiles**: `p50` for the usual case, `p90` or `p99` for the tail | `avg`, which one stuck item drags anywhere and which hides the tail people feel (Little's law, which needs the mean, is the exception: 7d) |
| Money | a rate (`usd/h`, `usd/day`), or the running total against a budget (`transform: cumulative`) | a per-bucket sum whose height depends on the bucket |

- **Arrivals beside completions.** A completion rate alone cannot say whether work is keeping up; put the rate in
  (entries to the first state) and the rate out (entries to the finished states) on one panel, in one unit.
- **Little's law as a check.** In a steady state, items in progress = throughput × time in the system (L = λW). Put
  the three side by side (section 7d); when they disagree by much, the record has holes (items that never finish,
  events not recorded) or the system is not steady, and the other panels are not to be trusted yet.
- **The RED method** for anything that serves requests: **R**ate (arrivals per hour), **E**rrors (entries to the
  failed state per hour), **D**uration (p90 time in *working*). Three panels, one row.
- **The USE method** for a resource (an agent pool, a machine): **U**tilisation (busy agents against the pool's
  limit), **S**aturation (the backlog waiting for it), **E**rrors (its failures). Use it where there is a resource
  with a limit; a flow of items with no shared resource is a RED question.

## 4. Choosing the component

Its options are the component's `draw:` (DESIGNING-PAGES.md, section 3, has every one).

| Component | For | Not for |
|---|---|---|
| `time-chart` | a measure over time; a few series to compare (`style`: line, smooth, step, points; `nulls`, `width`) | more than about five series; a discrete period's total (use `style: bars`) |
| `time-chart` with `style: area, stack: stacked` | **parts of a whole only**: one query split by `group_by`, whose parts add up to something real (items by state) | series that overlap or do not add (percentiles, arrivals and completions, two different materializations' durations) |
| `time-chart` with `style: bars` | discrete periods (per hour, per day, with a fixed `bucket`); several series side by side, or `stack: stacked` | a continuous level, whose bars imply a total per bar |
| `bars` | categories: a bar a row, its numbers beside it, `sort` by value | time (use a time chart's bars) |
| `stat` | a current value: its last, or over the window with `reduce` (avg, min, max, sum) | a value whose trend is the point (use a time chart) |
| `table` | looking things up: a value per group; of a series answer a row a series, its `columns` of series, last, avg, min, max | seeing a change over time |

Percent stacking (`stack: percent`) answers "what share", never "how many": say so in the title. Not ported from the
old chart families, by the textbook look (CLAUDE.md, invariant 13): a stat's colour by thresholds, a bar's vertical
orientation (bars are horizontal, their numbers beside them), a line's gradient fill (an area is flat grey). A stat's
sparkline is its `spark`, and a table sorts by its heading (`sortable`).

## 5. Units, scales, thresholds, legends

- **Units.** Leave the unit out: the answer carries its unit (a field's name ending `_usd` is money, a
  duration is seconds, a rate says `/h`), and the panel picks the readable scale. Set it (a query entry's `unit`, a stat's
  `draw.unit`) only when the answer cannot know it.
- **One unit per panel, and no dual axes.** A panel has one y axis. Two units on it (a backlog in items and a cost in
  dollars) draw one of them against the wrong scale, and the panel warns. Make two panels, aligned.
- **Scales** start at zero for rates and counts (the panel does this for bars and filled areas); a log scale
  only for a line spanning decades (not built on the time chart: `draw.y` takes `min`, `max` and `clip`), and say so in the note.
- **Thresholds tied to real goals.** A threshold is the time chart's `band` (`{value, label}`), the goal it stands
  for, at the goal's value, with the goal's name as its `label` ("goal: p90 under 2 h"). A threshold no goal or decision stands behind is a line people learn to
  ignore. The model's goals (SPEC §8) are the first place to look for them.
- **Legends under the plot** (the default with several series; `legend: end` names each at its line's end). Hide it only for
  a single series the title names. Nothing is drawn over a plot but the cursor.
- **Cardinality.** `group_by` a field with few values (`state`, `materialization`, a size or a team): at most 12 groups are drawn,
  the rest added up as `other` (the answer's `capped` says how many). A field with many values (a requester, an id) is
  a filter (`where`), or a table sorted by value; never a line per value. A group relation (a gap's `milestone`) is
  a category too, and `state_group` each item's stage in it (done, in progress, waiting, stopped): gaps by milestone,
  stacked, is a `bars` of four `counts` queries, each `x: {type: category, by: milestone}` and
  `where: {state_group: ...}` one stage.

## 6. What a panel costs, and when one is slow

ergostat has four data sources, each a query language written as text, and every panel asks one of them (NOTES.md,
*Four sources*, 2026-11-29, amending 2026-11-25's two; the Design Bible's 5.1):

- `promql`: every metric, recorded in VictoriaMetrics (section 6a).
- `sql`: all item data, materialized into SQLite: the item views over the **item index**, the fold of the record into
  items, one table for each materialization (not the model run forward from now, which the query API does not chart).
  SPEC §4e, *The SQL source*, lists the views.
- `events`: the record's query language (eventquery.py), answered as a log of the window's events, read through the
  record's index, never by scanning the record.
- `model`: the model query, a graph query over the model ([QUERYING.md](QUERYING.md), `ergostat help querying`: how to
  write one, with a cookbook; the design: [bible/proposals/model-query.md](bible/proposals/model-query.md)).
  It writes the PromQL, SQL and event queries its answer needs, shows them under the query box (Compiled), and never
  lets them be edited: to change what is asked, change the model query, or start a panel of your own from one with
  "Copy as a custom panel". The diagrams and many of the page designs' panels ask it.

The panel editor's Source lists these four; one that cannot be asked now (no VictoriaMetrics answering, say) is
shown disabled, with why and how to make it available. The shortcuts under Query (item fields, item moves, items per
state, events, a metric series) are not sources of their own: each writes one SQL or PromQL query and asks it, and the
answer carries what it asked (`compiled`), shown under the editor's preview. That text is a query like any other: ask
it of the source yourself, and change it, when the shortcut does not say what you want.

- `items`, `moves`, `counts` and `events` write SQL over the item views (`item_numbers`, `transitions`, `events`).
  Cheap: an indexed read per query. `events` counts every event recorded per minute as the index reads it, so it never reads the event log again.
- `series` writes PromQL (`avg_over_time({series="..."}[STEP])`, by its `agg`), bucketed by VictoriaMetrics. Cheap,
  and a long window reads no more rows.
- A request stops starting queries after 10 s; what is left answers *busy*, and the page asks again shortly.

Answers are kept by query and by the version of the data they read, so a refresh with nothing new costs nothing, and a
window ending now moves in 5 s steps so panels asked together share one answer.

When a panel is slow (it says it is late, or answers *busy*):

1. Ask the same thing more cheaply: entries to a state from `moves` rather than counting `events` by type.
2. Shorten the window, or set a coarser `bucket`; fewer `points` in the page.
3. Merge panels that ask the same query: an identical query on two panels is asked once, so reuse beats near copies.
4. Fewer queries per panel (at most 12) and fewer panels; drop the panel with no decision first (section 1).
5. Slow the refresh.

## 6a. ergostat's own series in PromQL: VictoriaMetrics

A panel can ask the data source `promql` in PromQL, as it would ask any Prometheus, for ergostat's own
series: sensors, valves, blocks' outputs and each run's cost, tokens, CPU, memory and seconds. Every reading ergostat
keeps is kept in VictoriaMetrics, its only metrics store (NOTES.md, 2026-11-25), so every project can be asked this way.

**Get it.** VictoriaMetrics is required: ergostat keeps no reading anywhere else. It is one binary with no
dependencies: `brew install victoriametrics` on a Mac, or the single-node `victoria-metrics` from the project's
releases (`victoria-metrics-<os>-<arch>-<version>.tar.gz`) on your `PATH`. ergostat looks for it at
`http://127.0.0.1:8428`, VictoriaMetrics' own default, and when none answers there, `ergostat run` starts one itself:
detached, so it outlives the run and every command and project on the machine shares it, with
`-storageDataPath ~/.ergostat/victoria-metrics-data -retentionPeriod 100y` and its log in
`~/.ergostat/victoria-metrics.log`. You may start it yourself instead (that command, or `brew services start
victoriametrics` after setting its `-retentionPeriod`). Another address is `storage: measurements: url:` in the model,
or `ERGOSTAT_METRICS_URL` for every project: one you name is yours to start, and ergostat never starts it. With no
binary installed, or one you named not answering, `ergostat run` refuses to start, and a command that reads the
readings fails, each saying how to start one: never a run whose readings go nowhere.

**Or let ergostat run it.** In the model's main file:

```yaml
storage:
  measurements:
    url: http://127.0.0.1:8428
    run: victoria-metrics -storageDataPath $HOME/.ergostat/victoria-metrics-data -httpListenAddr 127.0.0.1:8428 -retentionPeriod 100y
```

`run:` makes it a daemon ergostat supervises (SPEC §9.7): started with `ergostat run`, restarted if it exits, stopped
with ergostat, listed with the daemons on the Agents page. It runs through the shell, in the model's folder, so give
`-storageDataPath` an absolute path (or `$HOME/...`) to keep its data out of the repository. `-retentionPeriod` is how
long the server keeps a reading: one month unless set, and a reading older than that is dropped without a word, so set
it at least as long as the history you want. If you run VictoriaMetrics yourself, leave `run:` out, and check its
`-retentionPeriod` the same way. Several projects can share one server: each one's readings carry its own `project`
label (its state key; a project under another `ERGOSTAT_HOME` than `~/.ergostat`, as scripts, demos and tests use, has
a digest of where that home is added, so it never mixes with the install's), and `promql` only ever answers
with this project's. `ergostat reset --yes` deletes the project's series in the server too, so the record starts from
nothing; with the server away it refuses, and deletes nothing.

**A record from before** kept its readings in SQLite (`measurements.db`); ergostat no longer reads that file, and
`ergostat reset` removes it with the rest of the record.

**What to write.** What your model declares is a metric under its own name (SPEC §4b, *Names and labels in PromQL*),
dashes written as underscores; only ergostat's own internals start `ergostat_`:

- `backlog`: the backlog's sensor. A part with several sensors has each one's name as a label:
  `backlog{sensor="count"}`.
- `sum by (state) (gap_items)`: how many gaps in each state (a materialization named `gap`: `MATERIALIZATION_items`, your
  materialization's name in place of `gap`); `sum(increase(gap_transitions_total{to="merged"}[1d]))`: gaps merged in a
  day. A materialization's metrics are written once a minute by ergostat while it runs (`ergostat run`; a first run
  backfills the record's minutes): an instance that has never run, or whose first pass is not written yet, has none
  of them, and the query answers no series.
- `sum by (source) (increase(ergostat_events_total[1h]))`: the events each source (block) recorded in the hour.
- `time() - max(gap_last_transition_timestamp_seconds{to="merged"})`: seconds since the last merge.
- `histogram_quantile(0.85, sum by (le) (rate(gap_time_in_state_seconds_bucket{state="building"}[7d])))`:
  how long the 85th percentile of gaps stayed building. This counts only the gaps that have left `building`, so it
  cannot see one that is stuck there.
- ergostat's own: `sum by (block) (increase(ergostat_run_cost_usd[1d]))`, each block's runs' dollars in a day;
  `ergostat_valve_position{valve="intake"}`, `ergostat_block_output{block="hold"}`.

A part whose name a materialization's metric already takes (a stock `gap-items` beside the materialization `gap`) is written with its
system first (`landing_gap_items`); with no system to keep them apart, `ergostat check` refuses the model and says to
rename it or put it in a system. A record written under the old generic names (`ergostat_sensor{part="backlog"}`,
`ergostat_items{kind="gap"}`) is still read, and a saved panel still naming them asks both the new name and the old,
so it answers as before, with a warning to write the new.

The item metrics (SPEC §4b, *Item metrics*) are written once a minute from the item index, backfilled from it when
first turned on; an arrival is `from="(new)"` and an item forgotten after a prune `to="(gone)"`. So the items in a
state change by what moved in less what moved out, and a materialization's items by its arrivals less its forgotten items.
ergostat checks this on each pass, and says on its output where it does not hold. The exception is a window in which
`increase(ergostat_item_index_rebuilds_total[1h]) > 0`: there the index was made again (a materialization edited, say), the
counts were taken afresh, and the two need not agree, so read no leak into it. Add a gauge over `milestone` before
comparing it, as a move between milestones is not a transition.

`count by(__name__)({__name__=~".+"})` lists them all. VictoriaMetrics computes `rate()` and `increase()`
without Prometheus's extrapolation, so an integer counter's increase is a whole number (SPEC §4e, *The `promql`
source*).

## 7. Recipes

The panels below read the example model at the end of this document: requests that wait, are worked on, reviewed
and finish `done` or `failed`, with a `cost_usd` folded into each, a backlog stock and a pool of agents measured by
sensors. Put your own materializations, states, fields and series in their places (`GET /api/query/fields` lists what yours can
chart).

### 7a. Is work flowing?

Arrivals beside completions, as rates, on one panel:

<!-- panel: flowing -->
```json
{"id": "flowing", "panel": "time-chart", "title": "Is work flowing?", "note": "If completions stay under arrivals for a day, add an agent to working.", "size": "m", "query": [{"id": "in", "source": "moves", "materialization": "request", "measure": "entries", "state": "waiting", "transform": "rate", "rate_per": "hour", "name": "arrived"}, {"id": "out", "source": "moves", "materialization": "request", "measure": "entries", "state": ["done", "failed"], "transform": "rate", "rate_per": "hour", "name": "finished"}]}
```

### 7b. Where is it stuck?

Items in each state: a stock, split into parts of a whole, so a stacked area is right here:

<!-- panel: where-stuck -->
```json
{"id": "where-stuck", "panel": "time-chart", "title": "Where is the work?", "note": "The band that keeps growing is the stage to look at first.", "size": "m", "query": [{"id": "wip", "source": "counts", "materialization": "request", "group_by": "state", "state": ["waiting", "working", "review"]}], "draw": {"style": "area", "stack": "stacked"}}
```

And how long what is there now has been there, by state, as a table to look up:

<!-- panel: how-long-stuck -->
```json
{"id": "how-long-stuck", "panel": "table", "title": "How long has it been there? (p90)", "note": "A state whose p90 age passes a day holds something nobody is working on: open the Items tab on it.", "size": "m", "query": [{"id": "age", "source": "moves", "materialization": "request", "measure": "time_in_state", "state": ["waiting", "working", "review"], "group_by": "state", "agg": "p90", "include_open": true}], "draw": {"columns": ["series", "last", "max"]}}
```

### 7c. What does it cost?

The running total against the day's budget, as a stat:

<!-- panel: cost-today -->
```json
{"id": "cost-today", "panel": "stat", "title": "Spent in the window", "note": "Past the daily budget, pause the AI tier and ask the owner.", "size": "s", "query": [{"id": "spent", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "transform": "cumulative"}]}
```

And by the hour, as bars, since an hour is a discrete period:

<!-- panel: cost-by-hour -->
```json
{"id": "cost-by-hour", "panel": "time-chart", "title": "Cost per hour", "note": "An hour far above the rest names the runs to read in the Record.", "size": "m", "query": [{"id": "hourly", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "bucket": "1h"}], "draw": {"style": "bars"}}
```

### 7d. Are we keeping up?

The backlog now, its goal in its note (a stat draws no threshold: the goal as a band is the time chart's,
section 8's `bare-line`):

<!-- panel: backlog -->
```json
{"id": "backlog", "panel": "stat", "title": "Backlog", "note": "Over the goal for an hour: raise the pool's limit or stop taking new requests.", "size": "s", "query": [{"id": "level", "source": "series", "series": "sensor/backlog.count", "agg": "last"}]}
```

Little's law as a check on one state, three stats side by side: the items in *working* (L), the rate they leave it
(λ), and the time they spend in it (W). The law is about the mean time, so this is the one place an average of a
duration is right: read as a number beside the other two, never watched as a line.

<!-- panel: littles-l -->
```json
{"id": "littles-l", "panel": "stat", "title": "In working (L)", "note": "Should be near λ × W; far off, the record has holes (items never finished, events missing): fix them before trusting the rest.", "size": "s", "query": [{"id": "l", "source": "counts", "materialization": "request", "state": "working", "group_by": "materialization"}], "draw": {"reduce": "avg"}}
```

<!-- panel: littles-lambda -->
```json
{"id": "littles-lambda", "panel": "stat", "title": "Leaving working (λ)", "note": "Read with L and W: L ≈ λW.", "size": "s", "query": [{"id": "lambda", "source": "moves", "materialization": "request", "measure": "exits", "state": "working", "transform": "rate", "rate_per": "hour"}], "draw": {"reduce": "avg"}}
```

<!-- panel: littles-w -->
```json
{"id": "littles-w", "panel": "stat", "title": "Time in working (W, mean)", "note": "Read with L and λ: L ≈ λW, with W in hours.", "size": "s", "query": [{"id": "w", "source": "moves", "materialization": "request", "measure": "time_in_state", "state": "working", "agg": "avg"}], "draw": {"reduce": "avg"}}
```

The pool, by the USE method: utilisation as busy agents against the limit (saturation is the backlog above, errors
the failures in 7e):

<!-- panel: pool-use -->
```json
{"id": "pool-use", "panel": "time-chart", "title": "Agents busy", "note": "Busy at the limit while the backlog grows: the pool is the constraint; raise it or shed work.", "size": "m", "query": [{"id": "busy", "source": "series", "series": "sensor/agents.busy", "agg": "max"}], "draw": {"style": "step", "band": {"value": 4, "label": "pool limit"}}}
```

### 7e. What changed?

What happened, by type, per hour; a type that appears or vanishes is the change:

<!-- panel: what-changed -->
```json
{"id": "what-changed", "panel": "time-chart", "title": "What happened, per hour", "note": "A new type, or one that stopped, is where to read the Record from.", "size": "full", "query": [{"id": "types", "source": "events", "group_by": "type", "bucket": "1h"}], "draw": {"style": "bars", "stack": "stacked"}}
```

Errors by the RED method, as a rate beside the duration that matters:

<!-- panel: failures -->
```json
{"id": "failures", "panel": "time-chart", "title": "Failures per hour", "note": "Over the goal: read the latest failed request's Record before retrying any.", "size": "m", "query": [{"id": "failed", "source": "moves", "materialization": "request", "measure": "entries", "state": "failed", "transform": "rate", "rate_per": "hour"}], "draw": {"band": {"value": 1, "label": "goal: under one an hour"}}}
```

## 8. Bad panels and their fixes

Each bad panel below asks real queries that answer; it is bad as a panel, and breaks one rule of the sections above.

### An average of a duration

<!-- panel: avg-duration, bad: duration-averaged -->
```json
{"id": "avg-duration-bad", "panel": "time-chart", "title": "Time to work a request", "note": "If it rises, look at working.", "size": "m", "query": [{"id": "t", "source": "moves", "materialization": "request", "measure": "time_in_state", "state": "working", "agg": "avg"}]}
```

One request left in *working* over a weekend moves the average for everyone, and the average hides the tail. The
fix: the median and the tail, with the goal on the tail:

<!-- panel: avg-duration, fix -->
```json
{"id": "avg-duration", "panel": "time-chart", "title": "Time to work a request", "note": "p90 over the goal for half a day: split the work, or add an agent to working.", "size": "m", "query": [{"id": "p50", "source": "moves", "materialization": "request", "measure": "time_in_state", "state": "working", "agg": "p50"}, {"id": "p90", "source": "moves", "materialization": "request", "measure": "time_in_state", "state": "working", "agg": "p90"}], "draw": {"band": {"value": 7200, "label": "goal: p90 under 2 h"}}}
```

### Stacked series that are not parts of a whole

<!-- panel: stacked-flows, bad: stacked-not-a-whole -->
```json
{"id": "stacked-flows-bad", "panel": "time-chart", "title": "Requests", "note": "If it falls, look at intake.", "size": "m", "query": [{"id": "in", "source": "moves", "materialization": "request", "measure": "entries", "state": "waiting", "transform": "rate", "rate_per": "hour"}, {"id": "out", "source": "moves", "materialization": "request", "measure": "entries", "state": "done", "transform": "rate", "rate_per": "hour"}], "draw": {"style": "area", "stack": "stacked"}}
```

Arrivals and completions are the same requests counted twice; their stacked total is nothing, and the top band's
height cannot be read. The fix is section 7a's panel: two lines, unstacked:

<!-- panel: stacked-flows, fix -->
```json
{"id": "stacked-flows", "panel": "time-chart", "title": "Arrivals and completions", "note": "Completions under arrivals for a day: add an agent to working.", "size": "m", "query": [{"id": "in", "source": "moves", "materialization": "request", "measure": "entries", "state": "waiting", "transform": "rate", "rate_per": "hour", "name": "arrived"}, {"id": "out", "source": "moves", "materialization": "request", "measure": "entries", "state": "done", "transform": "rate", "rate_per": "hour", "name": "done"}]}
```

### Two units on one axis

<!-- panel: two-units, bad: units-apart -->
```json
{"id": "two-units-bad", "panel": "time-chart", "title": "Backlog and cost", "note": "If either rises, look into it.", "size": "m", "query": [{"id": "backlog", "source": "series", "series": "sensor/backlog.count", "agg": "last"}, {"id": "cost", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "transform": "rate", "rate_per": "hour"}]}
```

Requests and dollars per hour share one scale, so the smaller is a flat line along the bottom; a second axis would
only make the crossing points mean something they do not. The fix: two panels, aligned, each with its own decision:

<!-- panel: two-units, fix -->
```json
{"id": "two-units-backlog", "panel": "time-chart", "title": "Backlog", "note": "Over the goal for an hour: raise the pool's limit.", "size": "m", "query": [{"id": "backlog", "source": "series", "series": "sensor/backlog.count", "agg": "last"}], "draw": {"band": {"value": 12, "label": "goal: backlog under 12"}}}
```

<!-- panel: two-units, fix -->
```json
{"id": "two-units-cost", "panel": "time-chart", "title": "Cost per hour", "note": "Over plan for three hours: find the runs behind it before the day's budget goes.", "size": "m", "query": [{"id": "cost", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "transform": "rate", "rate_per": "hour"}], "draw": {"band": {"value": 2, "label": "planned: $2/h"}}}
```

### A line per requester

<!-- panel: per-requester, bad: too-many-groups -->
```json
{"id": "per-requester-bad", "panel": "time-chart", "title": "Cost by requester", "note": "Find who is spending the most.", "size": "m", "query": [{"id": "cost", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "group_by": "requester", "transform": "rate", "rate_per": "hour"}]}
```

Fifteen requesters: twelve tangled lines, the rest lumped into `other`, and the one asked about may be in it. The
question is a lookup, so the fix groups by a field with few values and leaves the lookup to the Items tab:

<!-- panel: per-requester, fix -->
```json
{"id": "per-requester", "panel": "table", "title": "Cost by size of request", "note": "If large requests cost most, size the work before it is taken.", "size": "m", "query": [{"id": "cost", "source": "items", "materialization": "request", "field": "cost_usd", "agg": "sum", "group_by": "size", "transform": "rate", "rate_per": "hour"}], "draw": {"columns": ["series", "last", "avg", "max"]}}
```

### A flow counted per automatic bucket

<!-- panel: done-count, bad: flow-as-a-count -->
```json
{"id": "done-count-bad", "panel": "time-chart", "title": "Requests done", "note": "If it drops, find out why.", "size": "m", "query": [{"id": "done", "source": "moves", "materialization": "request", "measure": "entries", "state": "done"}]}
```

The count in each bucket depends on the bucket, which depends on the window and the panel's width: the same flow
reads 2 on a day and 14 on a week. The fix asks for a rate, which reads the same at any window:

<!-- panel: done-count, fix -->
```json
{"id": "done-count", "panel": "time-chart", "title": "Requests done per hour", "note": "Under one an hour while the backlog is over its goal: look at review, the last stage before done.", "size": "m", "query": [{"id": "done", "source": "moves", "materialization": "request", "measure": "entries", "state": "done", "transform": "rate", "rate_per": "hour"}]}
```

### A threshold that is not a goal

<!-- panel: bare-line, bad: threshold-unnamed -->
```json
{"id": "bare-line-bad", "panel": "time-chart", "title": "Backlog", "note": "Act when it crosses the line.", "size": "m", "query": [{"id": "backlog", "source": "series", "series": "sensor/backlog.count", "agg": "last"}], "draw": {"band": {"value": 10}}}
```

Nobody remembers why the line is at 10, so nobody acts when it is crossed. The fix names the goal it stands for and
puts it at that goal's value (section 7d's `backlog` panel, drawn as a line).

<!-- panel: bare-line, fix -->
```json
{"id": "bare-line", "panel": "time-chart", "title": "Backlog", "note": "Over the goal for an hour: raise the pool's limit or stop taking new requests.", "size": "m", "query": [{"id": "backlog", "source": "series", "series": "sensor/backlog.count", "agg": "last"}], "draw": {"band": {"value": 12, "label": "goal: backlog under 12"}}}
```

### A panel with no decision

<!-- panel: no-decision, bad: no-decision -->
```json
{"id": "no-decision-bad", "panel": "time-chart", "title": "Events", "size": "m", "query": [{"id": "all", "source": "events", "transform": "rate", "rate_per": "hour"}]}
```

What would anyone do differently at any value of it? Nothing, so the fix is to remove it. If a real question was
behind it ("did something new start happening?"), section 7e's `what-changed` answers that one.

## The example model

What the panels above read:

<!-- example model -->
```yaml
name: requests
stocks:
  backlog:
    unit: requests
    sensors:
      count: {run: ./count-waiting.sh, every: 1m}
  agents:
    unit: agents
    limit: 4
    sensors:
      busy: {run: ./count-busy.sh, every: 1m}
materializations:
  request:
    query: key.startswith('request/')
    fields:
      state:
        values: [waiting, working, review, done, failed]
      cost_usd: {fold: add}
        # lock): a patch testing /main as read, so a newer break refuses it and its move
    events:
      request-started:
        when: type == 'request.started'
        '...': data
        state: set('working')
      request-reviewed:
        when: type == 'request.reviewed'
        '...': data
        state: set('review')
      request-done:
        when: type == 'request.done'
        '...': data
        state: set('done')
      request-failed:
        when: type == 'request.failed'
        '...': data
        state: set('failed')
      other:
        when: true
        '...': data
    show: [requester, size]
```

## How this document is checked

`tests/test_dashboards_doc.py` reads every panel above (each fenced `json` block after a `<!-- panel: ... -->` mark)
and the example model. It puts each panel in a dashboard of the example model and checks it as `ergostat check` does
(its kind, its options, its queries, the materializations they read: no error); then it asks the panel's queries of the
query API over a record of the example model, and every query must answer, without an error and with a value. It
also checks the rules this document can state as checks: no panel has no note; no time chart of a duration is an
average; no panel answers in two units; a stacked panel is one query split by a group; no answer folds groups into
`other`; a flow on a time chart is a rate, or bars of a fixed bucket; every band has a label. Every panel not marked
bad keeps all of them, and every bad panel breaks exactly the rule it is marked with. The rest of this document (the layout, the choice of question) is advice
no test can judge.
