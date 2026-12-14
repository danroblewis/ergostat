# Kusto and the model query

Research for the owner, written 2026-12-03, while the model algebra
([docs/proposals/model-algebra.md](../proposals/model-algebra.md), revision 3) is about to be built. No code was
changed. Kusto's side is from Microsoft's public documentation, read on this date; each claim links its page, and the
full list is under *Sources*. Ergostat's side is from the proposal, [docs/QUERYING.md](../QUERYING.md) and
[control-queries.md](../proposals/control-queries.md). A query marked `# runs today` runs on today's model query; one
marked `# proposed` is revision 3's syntax; one marked `# beyond revision 3` is a form the proposal does not yet spell
out, and this page says where it comes from.

The owner's question: *"I have heard of Kusto before, and people seem to like it very much. It says 'structured
data' on its webpage, but I'm not sure if it does what we do, where we carry the structure down the query until it
gets resolved at the end."*

## Summary

1. **No, Kusto does not do what the slice does.** A Kusto query passes a table from operator to operator. The only
   structure it carries is the table's schema: column names and types. Nothing in a Kusto query knows that a row
   belongs to a part of a model, what a part covers, or that a narrower query must give a smaller answer. Its
   "structured data" means *typed tables*, as opposed to free text and JSON (section 1.3).
2. **What Kusto does carry to the end is a plan, not a model.** A Kusto query is declarative and optimised as a whole,
   so it is "resolved at the end" in the sense that nothing runs until the engine has the whole pipe. That is
   lazy evaluation, which the slice also has (proposal 14.1). The difference is *what* is being carried: rows-to-be
   in Kusto, a description of a submodel (parts, items, window, lens) in ergostat.
3. **Kusto has a near equivalent for several of the proposal's pieces**: `facet` is close to the bare slice view
   (one input, several bounded summaries), `fork` to `as (…)`, `render` to `as KIND`, `union withsource=` to
   provenance on a row, materialized views to the incremental readers of section 14.4, and graph models with
   snapshots to `as of` over the model's own structure. Each is worth learning from (section 4).
4. **Where ergostat is genuinely different**: the value passed along is the model's structure, data is reached
   through that structure (coverage), narrowing steps obey laws (never grows, idempotent, commute), groups are unions
   of submodels and not of rows, and the complement (`unexplained`) is defined by the model rather than written by
   hand. Kusto has none of these, and could have them only by a user writing them, query by query.
5. **Where ergostat is just a pipeline language**: from the first converting step on (`items`, `events`, `runs`),
   the model query is a pipe of typed rows with `where`, `show`, `sort`, `first`. That part is KQL with fewer
   operators, and it should borrow KQL's names and habits freely.

## 1. What Kusto is

### 1.1 One language, several products

KQL, the Kusto Query Language, was built for Azure Data Explorer and is also the query language of Azure Monitor's
Log Analytics, Microsoft Sentinel, Microsoft Fabric's Real-Time Intelligence (Eventhouse, KQL querysets), Defender's
advanced hunting, Azure Resource Graph and others ([KQL overview][overview]). The engine started inside Microsoft
under the codename "Kusto", with an initial team of four developers ([Technology 101][tech101]).

Microsoft describes it this way: "KQL is a simple yet powerful language to query structured, semi-structured, and
unstructured data ... optimal for querying telemetry, metrics, and logs with deep support for text search and
parsing, time-series operators and functions, analytics and aggregation" ([overview][overview]).

### 1.2 The data model, in short

| level | what it is | source |
|---|---|---|
| cluster (Eventhouse in Fabric) | a set of machines holding databases | [overview][overview], [best practices][bp] |
| database | a set of tables, functions, materialized views, graph models | [overview][overview] |
| table | rows of **typed columns**; created by a management command such as `.create table Logs (Level:string, Text:string)` | [overview][overview] |
| extent (data shard) | a horizontal, immutable, columnar slice of a table, with its own indexes and its creation time; "the union of all these extents contains the entire dataset of the table" | [extents][extents] |
| stored function | a named query; with `view`, a parameterless function that wildcard unions include | [let][let] |
| materialized view | an aggregation over a table, kept as "a *materialized* part" plus "a *delta*" of new rows, so a read is "always fresh" | [materialized views][mv] |
| update policy | a query run on each ingestion into a source table, writing its result to a target table: ETL inside the database | [update policy][up] |
| graph model and snapshot | a labelled property graph defined by queries over tables (`AddNodes`, `AddEdges`), materialised as snapshots at points in time | [graph models][gm] |

Queries are read-only: "A Kusto query doesn't write any data" ([overview][overview]). Changes to schema and data go
through *management commands*, which start with a dot (`.create`, `.show`, `.alter`), so a query can never smuggle
one in ([overview][overview]).

### 1.3 What "structured data" means there

It means **tables whose columns have declared types**: `string`, `long`, `real`, `datetime`, `timespan`, `bool`,
`guid`, and `dynamic` ([overview][overview]). "Semi-structured" is the `dynamic` type: one column can hold "an array
of `dynamic` values", "a property bag that maps unique `string` values to `dynamic` values", or a primitive
([dynamic][dynamic]). A JSON event lands in a `dynamic` column, and the query reaches into it (`Data.detail.state`),
casting each value it takes out: "After subscripting a dynamic object, you must cast the value to a simple type"
([dynamic][dynamic]). "Unstructured" is free text, searched with `has` and its term index.

So "structured" is about the **shape of a row**, not about how rows relate to a model of anything. There is no
notion of an entity, a relation between tables, or what a table *explains*, except in the graph models (1.2, 2.3).

### 1.4 What a query looks like

A query is one or more statements separated by `;`. The common one is a tabular expression: "both its input and
output consist of tables ... Operators are sequenced by a `|` (pipe). Data flows, or is piped, from one operator to
the next" ([overview][overview]):

```kusto
StormEvents
| where StartTime between (datetime(2007-11-01) .. datetime(2007-12-01))
| where State == "FLORIDA"
| count
```

Microsoft's own words for it: "It's like a funnel, where you start out with an entire data table ... Because the
piping of information from one operator to another is sequential, the query operator order is important, and can
affect both results and performance" ([overview][overview]). Note the last sentence; section 2.4 comes back to it.

### 1.5 Why people like it

From the documentation and from how the language is built, five reasons stand out. The first is a judgement from
reading many examples, not a measured survey.

- **The pipe reads like the thought.** Start from a table, narrow it, shape it, count it. Each line is one idea, and
  a query is built by adding a line and running again. Microsoft states the design goal: "expressive, easy to read
  and understand the query intent, and optimized for authoring experiences" ([overview][overview]).
- **The editor knows the schema.** The language service is a parser and a semantic analyser that takes the cluster's
  schema (clusters, databases, tables, columns, functions) as a symbol table and "determines what each name refers
  to"; the same library produces diagnostics ([Kusto.Language readme][kl]). Every Kusto editor completes table and
  column names as you type, and the graph operators work "with full IntelliSense support"
  ([graph semantics][graphsem]).
- **It is fast on logs.** Columnar extents, a term index on every string and dynamic column ("all string and dynamic
  (JSON-like) columns are indexed"), and min/max times per extent, so a time filter skips whole shards. Microsoft's
  own figure: a count over about 200 billion records "took about 1.2 seconds" ([Technology 101][tech101]).
- **Time series are first class.** `make-series` turns events into arrays on a regular time axis with gaps filled,
  and a family of `series_*` functions (filters, line fits, outliers, periods, anomaly decomposition) works on them
  ([make-series][makeseries]). `render anomalychart` draws the result.
- **`render` at the end.** One word turns a table into a chart, and the chart is a hint to whatever client shows it
  ([render][render]).

## 2. Does Kusto carry structure down the query?

### 2.1 What a Kusto pipe carries

A table, and with it its schema. "Each [operator] starts with a tabular input and returns a tabular output"
([overview][overview]). Operators change the schema as they go: `project` keeps columns, `extend` adds them,
`summarize` replaces rows with groups, `join` and `union` combine tables, `make-series` turns rows into arrays. The
type of a step's output is always "a table with these columns".

What a Kusto pipe **does not** carry:

- **Which part of anything a row belongs to.** A row has columns. If a column says `Source = "ecs-feed"`, the query
  can filter on it, but nothing in KQL knows that `ecs-feed` is a block, fills a sensor's role, or sits in a loop.
- **Provenance.** Once two tables are joined or unioned, a row does not remember where it came from, unless the user
  asks for a column that says so (`union withsource=`, section 2.3).
- **Coverage.** There is no "the data this structure covers". A user who wants a goal's events writes the list of
  sources by hand, or a function that computes it.
- **A promise about size.** `where`, `take`, `project-away` shrink a table; `extend`, `join`, `mv-expand`, `union`
  grow it. Nothing marks the difference, and nothing checks that a longer query answers less.

### 2.2 What an ergostat pipe carries

The proposal's slice (section 3.1): **structure** (a set of the model's parts), **restriction** (the items), **time**
(a window and an *as of*), and **lens** (folded or opened). Its data is not in it: `data(slice) = cover(structure) ∩
restriction ∩ time`, where `cover` is the union of what each part covers (section 4). Narrowing steps take a slice to
a smaller slice; a converting step (`items`, `events`, `runs`) turns it into rows of one kind, reading only the data
the slice covers; `as` turns it into one of the Bible's shapes or a drawing. A query that ends on a slice with no
`as` renders every section it has data for, each bounded (section 12).

So the "structure carried down the query" is **the model itself, cut down**. It is resolved twice at the end: into
data through the cover rule, and into a shape through `as`.

### 2.3 The closest Kusto features, one by one

| Kusto feature | what it is | how close to the slice | where it stops |
|---|---|---|---|
| `let` | binds a name to a scalar, a tabular expression or a function. "The `let` statement binds a name to a calculation, not to the evaluated value of that calculation" ([let][let]) | the nearest thing to a **named slice that is not yet resolved**: a `let` is a description, evaluated where it is used | it describes rows, not structure; each use may evaluate again |
| `materialize()` | evaluates a tabular expression once per query and caches it; "a cache size limit of 5 GB" per node, shared by all queries ([materialize][mat]) | the **shared prefix**: several legs read one evaluated input, as several sections of the bare slice read one slice | it caches data, so its cost grows with the data; a slice is the model's size |
| stored functions, `view` | a named query in the database, callable like a table ([let][let]) | a **saved slice**, like `$slice` for a page (proposal 12.6) | no laws: a function may grow or change its input as it likes |
| `fork` | "Runs multiple consumer operators in parallel" on one input; "Multiple result tables, one for each of the subquery arguments"; legs may hold only `where`, `project`, `summarize`, `top`, `sort`, `take`, `extend` and a few more, not `join`, `union` or `render` ([fork][fork]) | **one input, several outputs**: the shape of `as (…)` | its legs give tables; each table is then drawn as a table by the client. It cannot fork into two *renderings* |
| `facet by` | "Returns a set of tables, one for each column specified", each the values of that column with counts, plus one table from a `with (…)` pipe; "Facet result tables can't be renamed or referenced by any additional operators" ([facet][facet]) | strikingly close to the **bare slice view**: show the reader what is in this set, in several bounded summaries, before they choose | its sections are columns of one table, not renderings of a model |
| `as` (the operator) | binds a name to a table in mid-pipe; the name appears in `union withsource=` and in `fork`'s result tabs ([as][as]) | a label for a leg | nothing more |
| `union withsource=Col` | adds a column "whose value indicates which source table has contributed each row" ([union][union]) | the one place Kusto keeps **provenance on a row**: which input it came from | provenance of one hop, by table, by request. Ergostat's cover gives it for every datum, by part |
| `render` | "instructs the user agent to visualize query results. It must be the last operator ... The operator doesn't modify data"; it adds a "Visualization" annotation that clients interpret, and "User agents are free to 'guess' the value of properties that are not specified" ([render][render]) | **`as KIND`** (`as bars`, `as stat`): a final word that picks the chart | it never changes the type; it is a hint, and clients may differ. Ergostat's `as SHAPE` changes the type and the server computes the shape |
| materialized views | an aggregation over a table kept up to date in the background; reading it "combines the materialized part ... with the delta" ([materialized views][mv]) | an `arg_max` view per key is **a materialization's current state** (items as folds of events), and the always-fresh read is section 14.4's incremental reader | an aggregation only; no states, no transitions, no link to stocks or goals |
| update policies | a query run at ingestion that writes a typed target table ([update policy][up]) | **a materialization folding events as they arrive** | the target is just another table: nothing knows it explains the source |
| `make-graph`, `graph-match` | build a graph from tables in the query, then match ASCII-art patterns over it: `(a)-[e*1..5]->(b)` with `where` and `project` ([graph-match][gmatch]) | the nearest thing to **walking the model**: `path`, `connecting`, `around`, `loops through` | the output is a table of matches; the graph does not flow on down the pipe |
| graph models and snapshots | a persistent labelled property graph defined by queries, with snapshots at points in time, queried with `graph("Name") \| graph-match ...` ([graph models][gm]) | **the model as a database object, with history**: what `as of` needs and does not have (proposal 11) | the graph is built from data; it carries no coverage back to the rows it was built from |

The graph features are the newest part of the language. Graph semantics entered public preview in September 2023
and became generally available in May 2024; `graph-shortest-paths` and `graph-mark-components` came in a preview in
November 2024; persistent graphs (graph models and snapshots) entered public preview in June 2025
([graph GA][graphga], [AZ470309][az470309], [AZ495985][az495985]). The current graph-model page carries no preview
note ([graph models][gm]). Kusto now also accepts ISO GQL over a graph, with a list of unsupported clauses
([GQL][gql]): a recent addition, and its status should be checked before relying on it.

### 2.4 Where ergostat's idea is genuinely different

1. **The value is structure, and data is reached through it.** In Kusto you start from data (a table) and the
   structure is whatever columns it has. In ergostat you start from structure (`all`, a system, a goal) and the data
   is what that structure covers. `all | goal tasks-running-held | events` is "the events of everything in that
   loop": the query names no source, no event type and no table. In KQL the same question needs the user to know,
   and write, which sources and which items belong to the loop (section 3, task 2).

2. **Narrowing has laws, and order does not matter.** Kusto says operator order "can affect both results and
   performance" ([overview][overview]). The proposal makes the narrowing steps an algebra: never grows (L1),
   idempotent (L2), commute (L3), a step distributes over a group (L7), and only two listed steps may widen, held by a
   guard test (section 6, 8). Kusto's optimiser does reorder filters (it relies on `where` commuting with `where`),
   but that is an engine property, not a promise to the reader. Nothing in Kusto says "a longer query has less
   content", which is the owner's rule.

3. **A union is a union of submodels, not of rows.** `union` in Kusto stacks rows of tables, filling missing columns
   with nulls and splitting a column of two types into `x_long` and `x_int` ([union][union]). A group in ergostat is
   the union of two slices' parts, items and lenses (proposal 9): drawn as one system, with one diagram, its data the
   union of the members' covers. Kusto has no way to say "these two systems, as one system".

4. **The complement is defined by the model.** `all | unexplained` is "the data no part explains" (proposal 10.2):
   events no materialization takes, series no part reads. In Kusto the residual is whatever the user remembered to
   subtract, written as a `!in` list or an anti-join. Invariant 7 (a residual is evidence, never silently ignored)
   needs the residual to be a word of the language; in Kusto it is a query someone has to keep up to date.

5. **Coverage is an algebra.** `overlap` and `shared` (proposal 10.3) measure how coupled two systems are by the data
   both cover. Kusto can compute an overlap between two tables, but only after the user has said what each system's
   data is, which is the hard part.

6. **The answer's type is checked against the shapes before it runs.** `as control` on rows, or `as document` on many
   rows, is an error at parse time with the step that would fix it (QUERYING.md, *Reading the page*). In Kusto,
   `render timechart` on a table with no datetime column runs, and the client decides what to draw.

7. **A bare query renders the whole slice.** Kusto shows a table when there is no `render` ("`table` | Default"
   ([render][render])). Revision 3 shows *every* rendering the slice has data for, each bounded. Kusto's `facet` is
   the nearest idea, and it is a deliberate operator, not the default.

### 2.5 Where Kusto already has the equivalent

| ergostat idea | Kusto's equivalent | verdict |
|---|---|---|
| lazy evaluation of the whole query | the whole query is planned before it runs | the same idea |
| a time window narrows before anything is read | "Apply predicates that act upon `datetime` table columns first. Kusto includes an efficient index on such columns, often completely eliminating whole data shards" ([best practices][bp]) | the same idea; ergostat's cover reads are keyed by time for the same reason (proposal 14.3) |
| the query's own time replaces the page's | Log Analytics: a query that filters on the time column switches the picker to "Set in query" and disables it ([Log Analytics scope][lascope]) | the same rule as proposal section 11 ("the first time step a query writes replaces the page's window"): a useful confirmation |
| `with` adds related items with `via` on each row | `union withsource=` | the same idea, one hop |
| a materialization: items as folds of events | an update policy into a typed table, plus a materialized view with `arg_max(Time, *) by Key` | close enough to borrow the read path (always-fresh = stored part + delta) |
| incremental readers for the YAML (14.4) | materialized views, and `materialized_view('V')` to read only the stored part at a stated staleness ([materialized views][mv]) | the same design, already proven at scale |
| `as of` for structure | graph snapshots: "Snapshots enable querying the graph as it existed at a specific point in time" ([graph models][gm]) | the shape of what ergostat lacks today: the model's structure kept per moment |
| `path`, `around`, `connecting`, `loops through` | `graph-match` with variable-length edges, `graph-shortest-paths` | Kusto's is general; ergostat's are fixed walks with laws |
| funnels, a materialization's state machine | `scan` (a state machine over ordered rows) and the funnel plugins ([scan][scan]) | the same need; ergostat declares it in the materialization, Kusto writes it in the query |
| `as bars`, `as stat` | `render columnchart`, `render card` | the same idea |

## 3. Side by side

### 3.1 The schema assumed for Kusto

To compare fairly, imagine ergostat's record and model loaded into Kusto as five tables. This is the best case for
Kusto: someone has already flattened the model into tables.

```kusto
Events   (Time:datetime, Source:string, Type:string, Key:string, Data:dynamic)   // the record
Readings (Time:datetime, Name:string, Labels:dynamic, Value:real)                  // the metrics
Parts    (Id:string, Kind:string, Name:string, System:string, State:string)        // the model's parts
Edges    (From:string, To:string, Kind:string)                                     // the model's edges
Covers   (Part:string, Source:string)                                              // which part covers which source
```

`Covers` does not exist in ergostat; it is what Kusto would need to answer anything "by part", and someone would
have to keep it right as the model changes. Ergostat computes it from the model (proposal 4.2).

### 3.2 Eight tasks

**1. Errors in the last hour, by service.** A "service" here is a block, the source of events.

```query
all | where kind = block | events | where type ~ '*error*' | as series                 # runs today (page window 1 h)
all | blocks | during 1h | events | where type ~ '*error*' | as series                  # proposed
```

```kusto
Events
| where Time > ago(1h)
| where Type has "error"
| summarize errors = count() by Source, bin(Time, 5m)
| render timechart
```

The closest of the eight. Kusto is better here: `bin(Time, 5m)` names the step, `has` uses the term index, and the
time filter is in the text. Ergostat's `events | as series` counts per step with the page's points; the proposal
adds `during`. The difference is the start: `all | blocks` means "the sources the model knows as blocks", so an event
from an unknown source is not counted, and `all | unexplained` is where it shows up instead.

**2. The control loop of one goal.**

```query
all | goal tasks-running-held | as control                                             # runs today
```

```kusto
Edges
| make-graph From --> To with Parts on Id
| graph-match (g)-[e*1..6]-(p)
    where g.Kind == "goal" and g.Name == "tasks-running-held"
    project Id = p.Id, Kind = p.Kind, Name = p.Name
| distinct Id, Kind, Name
```

Kusto has no notion of a control loop. The nearest is "everything within six hops of the goal", which is not the
loop: it brings in other loops through a shared stock or block, exactly the implicit widening this week's fix removed
([control-queries.md](../proposals/control-queries.md)). The loop (stock, sensors, controller, valves, the long way
round, the blocks filling the roles) is ergostat's own rule, `goal_loop`, and only a model knows it. Kusto also has
nothing to draw it with: the answer is a table of parts.

**3. The items of a materialization still open.**

```query
all | materialization task | items | where state != stopped | show cluster, state, entered | as table    # runs today
```

```kusto
Events
| where Source == "ecs-feed"
| summarize arg_max(Time, Data) by Key
| extend State = tostring(Data.detail.lastStatus)
| where State != "STOPPED"
| project Key, Cluster = tostring(Data.detail.clusterArn), State, Entered = Time
```

Kusto can do this well, and a materialized view (`summarize arg_max(Time, *) by Key`) would keep it cheap. But the
fold, the field paths and the casts are written in every query (or in a stored function), and nothing connects the
result to the stocks that count it. In ergostat, `materialization task` already knows its key, its states and its
fields; `items` is a fold the model declared once.

**4. The union of two systems.**

```query
(tasks; modelling) | as control                                                        # proposed
(tasks; modelling) | events | as log                                                   # proposed
```

```kusto
let TasksSources = Parts | where Kind == "block" and System == "tasks" | project Name;
let ModellingSources = Parts | where Kind == "block" and System == "modelling" | project Name;
union withsource=Member
    (Events | where Source in (TasksSources) | as tasks),
    (Events | where Source in (ModellingSources) | as modelling)
| where Time > ago(1h)
| order by Time desc
```

Kusto unions the *events* and labels each row with its member. It cannot union the *systems*: there is no one
diagram of the two, no cover beyond block sources (a materialization's events, a stock's items), and the `in (…)` lists
are the user's own idea of what each system covers. The `withsource=` label is worth having (section 4.1).

**5. OR filters.** Goals that are stuck or correcting; and, across kinds, stuck goals or failing blocks.

```query
all | where kind = goal and state in (stuck, correcting) | as table                    # runs today
all | goals stuck, correcting | as table                                               # proposed
(all | goals stuck; all | blocks failing) | as table                                   # proposed: a group as the start
all | (goals stuck; blocks failing) | as table                                         # beyond revision 3
```

```kusto
Parts
| where (Kind == "goal" and State in ("stuck", "correcting"))
     or (Kind == "block" and State == "failing")
```

Kusto's `or` is simple and general. The last ergostat form, a group after a pipe meaning "either of these
narrowings", is the owner's brief; revision 3 allows a group only as a start or an argument (9.6). It is sound to
allow it, because L7 says a narrowing distributes over a group: `A | (n; m)` is `(A | n; A | m)`. The commas inside a
step (`goals stuck, correcting`) are already the OR of values of one property.

**6. A fork to two renderings.** One goal's loop drawn, and its reference and measurement over the window.

```query
all | goal tasks-running-held                                                          # proposed: no as, every section
all | goal tasks-running-held | as (control; series)                                   # beyond revision 3
```

```kusto
Readings
| where Time > ago(6h) and Name in ("tasks_running", "tasks_running_held_r")
| fork
    level  = (summarize avg(Value) by Name, bin(Time, 5m))
    latest = (summarize arg_max(Time, Value) by Name)
```

`fork` gives two tables; `render` "works only with queries that produce a single tabular data stream" and is not
allowed inside a leg ([render][render], [fork][fork]). So Kusto cannot fork into a diagram and a chart; a dashboard
does that with two queries. Revision 3 already covers the common case with the bare slice (every section) and `as X`
(one). `as (control; series)` is the brief's form for "these sections and no others"; it is a lens on which sections
are computed, so it selects nothing and keeps L4.

**7. A comparison with yesterday.** Events per five minutes in the last hour, against the same hour yesterday.

```query
all | blocks | during 1h | events | as series | against 1d                             # not in the proposal: a suggestion
```

```kusto
let today = Events | where Time > ago(1h)
    | summarize n = count() by bin(Time, 5m) | extend day = "today";
let yesterday = Events | where Time between (ago(25h) .. ago(24h))
    | summarize n = count() by Time = bin(Time + 1d, 5m) | extend day = "yesterday";
union today, yesterday
| render timechart with (series = day)
```

Ergostat has no form for this today, and the proposal has none either: `as of` moves the whole query, and a group's
members may not carry their own time (9.6). Kusto's answer is two `let`s, a shift and a `union`, which works but is
the kind of query people copy and get subtly wrong (the shift has to be applied before `bin`). A step such as
`against 1d` (the same query, shifted by a day, as a second series named by its offset) would be a viewing step: it
reads the same cover over a second window and selects nothing. It is a gap to decide, not a decided syntax.

**8. Unexplained events.**

```query
all | events | where unexplained | as log                                              # runs today (block sources only)
all | unexplained | events | as log                                                    # proposed: the complement of the cover
```

```kusto
let Explained = dynamic(["ecs-feed", "ec2-feed", "ebs-feed", "rds-feed"]);   // kept by hand
Events
| where Time > ago(1h)
| where Source !in (Explained)
| order by Time desc
```

The KQL version is only as right as its list. It also gets the meaning wrong: "explained" in ergostat is "a
materialization takes it", not "its source is known" (proposal 10.1), and that needs each materialization's `query:` evaluated
against each event. Ergostat answers it from the record's `unexplained()` index, kept as events fold. Kusto does have
something ergostat lacks here: `evaluate diffpatterns(...)` "finds patterns of discrete attributes (dimensions) that
characterize differences between the two datasets" ([diffpatterns][diffpatterns]), which would say *what* the
unexplained events have in common (section 4.9).

### 3.3 What the eight show

| task | Kusto | ergostat |
|---|---|---|
| 1 errors by service | better today: binning, term index, time in text | close; `during` closes the gap |
| 2 one goal's loop | cannot say it | one step |
| 3 open items | can, with the fold written by hand | the model's fold, one step |
| 4 two systems as one | rows only | a group (proposed) |
| 5 OR filters | general `or` | values by comma; across kinds by a group |
| 6 two renderings | two tables, no rendering in a leg | the bare slice; `as (…)` beyond revision 3 |
| 7 against yesterday | possible, error-prone | missing |
| 8 unexplained | a hand-kept list, wrong meaning | the model's complement (proposed) |

Kusto wins where the question is about rows over time. Ergostat wins wherever the question names the model.

## 4. What to borrow

### 4.1 Operator names and the pipe

- **One idea a line, a verb first.** KQL's operators are short verbs that say what happens to the rows: `where`,
  `project`, `extend`, `summarize`, `top`, `take`, `count`. Ergostat already follows this for its shaping steps.
  For the row steps it lacks, borrow the meaning with ergostat's plain words: a `count` and its kin (`sum C`, `p90
  C`, already proposed in 15) and a `by` for grouping, rather than inventing new names.
- **Keep the pipe meaning "then".** Kusto never uses `|` for anything else. The proposal's group rule (a group only
  as a start or an argument) keeps that; allowing a group after a pipe as an OR (task 5) keeps it too, since it is
  still "then narrow by either".
- **Label a member's rows.** Borrow `withsource=`: a group's rows carry the member that covered them, as `with` rows
  carry `via`. One column name for both (`via`) is plainer than two.

### 4.2 `fork` and `facet`: one input, several outputs

- `facet` confirms revision 3's bare slice: show several bounded summaries of one input, plus a sample of rows. Its
  one weakness, that "facet result tables can't be renamed or referenced by any additional operators", is the
  opposite of the proposal's best idea, that each section's heading appends its own `| as X` and narrows from there
  (12.3). Keep that.
- `fork` shows the limit of forking inside a pipe: its legs allow only a short list of operators, and no `render`.
  If `as (…)` is built, keep it **last**, allow only shapes and kinds inside it, and treat it as a lens on which
  sections are computed, never as a branching pipeline with its own steps. That keeps every law intact.

### 4.3 `render` as a final hint, and `as` as a type

Kusto has one final word, `render`, and it changes nothing; clients "are free to guess". Ergostat already has two
meanings under `as`: a shape (`as series`: a type change, computed by the server) and a kind (`as bars`: a hint for
the page). Keep that split, and say it in the guide in one sentence. Do not move the shape decision to the client:
Kusto's "guessing" is exactly the behaviour ergostat's inferred-kind rule (13.1) avoids by being deterministic.

### 4.4 `let` and `materialize`: shared prefixes

- **`let` binds a description, not a value.** That is what `$slice` already is (12.6: "parsed on its own and
  evaluated first ... never spliced into the panel's text"). If a named query is ever added to a dashboard's YAML
  (several panels sharing one prefix), make it a `let` in this sense: a named slice, never pasted text.
- **Cache by the description, not by the data.** `materialize` caches rows and has to cap them (5 GB per node). A
  slice is the model's size, and the proposal caches sub-queries by their text and window (9.4). That is the right
  choice; Kusto's cap is the warning for anyone tempted to cache resolved data instead.

### 4.5 `make-series`: series from events

Borrow its options, not its arrays:

- an explicit **step** (`step 5m`) where the page's points are not wanted;
- **`default=`**, the value for an empty bin, with the distinction it makes between "zero events" and "no reading"
  ([make-series][makeseries]). For ergostat this matters: a gap in a sensor's series is "not measurable", which the
  page must never show as zero or as failing;
- **`from`/`to`** aligned to the window, so two series line up (task 7).

A series built from events is computed, not stored, so it stays on the record's side of invariant 10; the answer
line already says *computed*.

### 4.6 `graph-match`: paths in the model graph

The fixed walks (`path`, `connecting`, `around`, `loops through`) cover most needs. When a general one is wanted,
borrow Kusto's ASCII-art patterns, which read well and are now also ISO GQL's:

```query
all | match (g:goal)-->(s:stock)<-[:counts]-(p:materialization)                            # a suggestion, not proposed
```

It must be a **narrowing**: it keeps the parts of the slice that some match uses, and walks only the parts left, as
`around` does today. Then it obeys L1 and L2 like the other walking steps. Kusto's `cycles=` option (match cycles,
or not, or only with unique edges) is worth copying as is, since feedback loops are cycles.

Kusto's **graph snapshots** are the other lesson: they keep the graph "as it existed at a specific point in time"
([graph models][gm]). Ergostat's `as of` answers "today's model over the data as it was" because the model's past
structure is not kept (proposal 11). Snapshotting the model's graph on each change, keyed by time, is the way to
lift that limit.

### 4.7 IntelliSense and schema discovery

The Kusto language service is one library: a parser plus a semantic analyser that takes a symbol table of the
schema and resolves every name, and the same library produces the diagnostics ([Kusto.Language readme][kl]).
Ergostat's `complete.py` and `parse.py` should end up the same way, as the proposal begins to (13.2: the kind is
inferred "from the text alone ... never from a store"):

- **One analyser for `check`, the editor and the server.** The model is the symbol table: parts, their kinds, the
  property words per kind (7.3), the materializations' fields and states.
- **Completion follows the type.** After `goals`, offer goal words; after `items`, the materialization's fields. The proposal
  already plans this for nouns.
- **Hover says what a name is**: a part's kind, system, and what it covers ("covers 3 sources, 1 materialization").
  That makes coverage visible before a query is run.

### 4.8 Error messages

Kusto's most common error, "Failed to resolve scalar expression named ...", names the symbol but not the cause, and
Microsoft's own advice for it is to use the editor's completion ([Defender errors][defendererr]). Ergostat's errors
already say where and why ("readers follows one item", "as control draws parts: it comes before the rows are
expanded"). Keep two habits Kusto lacks:

- **Name the fix**, as `check` does ("end with as and a shape or a kind").
- **Say when the answer is empty and why**, as a note, not an error (5.4 items 3 and 10). Kusto returns an empty
  table in silence.

One habit to borrow: **severity**. Kusto's diagnostics carry a severity, and "not all diagnostics are errors"
([Kusto.Language readme][kl]). Ergostat's "widened by with" and "today's model over past data" are warnings and
should be marked as such, beside the answer.

### 4.9 Performance practice

- **Time first.** Kusto's first rule after "reduce the data" is datetime predicates first, because extents carry
  their time range and whole shards are skipped ([best practices][bp]). The proposal's two passes (structure, then
  data) already put time in the slice before any read; keep every cover read keyed by `(key, time)`.
- **Immutable chunks with their own index.** Kusto's extents are immutable and indexed one by one, and merge in the
  background ([extents][extents]). Ergostat's record is append-only; per-chunk time bounds and indexes are the
  known way to keep reads from growing with a long record, the slowdown the owner has seen after ten hours.
- **Bound new queries.** "New queries: Use `limit [small number]` or `count` at the end" ([best practices][bp]). The
  bare slice's per-section limits (12.3) build that into the language instead of leaving it to the reader.
- **Store the stored part, compute the delta.** Materialized views read "materialized part + delta" for freshness,
  or the stored part alone for speed (`materialized_view()`). Section 14.4's incremental readers should offer both,
  and say which an answer used.
- **Discover structure from the residual.** `evaluate diffpatterns` and `autocluster` find the attribute patterns
  that separate two sets. Run on `all | unexplained | events` against the explained ones, that is a cheap first
  draft of a missing materialization, which is what modelling drafts (not a step of the language: a tool modelling can
  use).

## 5. What not to borrow

| Kusto feature | why not |
|---|---|
| `dynamic` bags in the query's main path | each value must be cast after it is read, and a typo in a path gives null, not an error. The slice is typed: parts have kinds, rows have kinds and typed columns. Keep `data.…` paths to the events language, where reaching into an event is the point |
| `join` as a general step | joins widen, and the default flavour, `innerunique`, deduplicates the left side's keys, which surprises people ([join][join]). Ergostat's `follow` (a declared relation) and `in (…)` (a semi-join) cover the needs without letting a query grow by accident |
| `union` semantics for groups | KQL's `union` is SQL's `UNION ALL` with outer columns: missing columns become nulls, and one column of two types becomes `x_long` and `x_int` ([union][union]). A group must stay a union of submodels, drawn as one system (invariant 8) |
| wildcard sources (`union E*`), `isfuzzy=true` | a query that silently picks up new tables, or silently drops missing ones, breaks "narrowing never grows" and hides mistakes. A name the model does not have stays an error (5.4 item 3) |
| order-sensitive semantics | Kusto accepts that order "can affect both results"; ergostat's narrowing steps commute, and a test says so (L3). Keep the laws even where Kusto's users never needed them |
| `render` guessing columns | ergostat infers the kind from the shape deterministically (13.1). A client that guesses draws different charts in different places |
| case sensitivity everywhere, `let` statements ending in `;` with no blank lines between them ([let][let]) | small costs that new users trip on; the model query's words are lowercase and its lines free |
| a second language for changes | Kusto keeps management commands apart from queries, which is right for it. Ergostat's model is changed in YAML and by the owner; the query language stays read-only and needs no command syntax |

## 6. The verdict

**In one sense, the model query is a different kind of language.** KQL is a language over tables; its "structure"
is a schema. The model query, as the proposal makes it, is a language over **a model plus its record**: the value it
passes along is a piece of the model (which parts, which items, which window), and the data comes from what those
parts cover. That gives it things a table language cannot have without a model behind it: a control loop as a word,
a union of systems drawn as one system, a residual defined by the model, coverage and overlap as set operations, and
laws that say a longer query answers less. Kusto's graph models are the nearest thing, and they point the other way:
a graph built *from* the data, with no road back from a node to the rows it covers.

**In another sense, it is a pipeline language like KQL with a different schema.** After `items`, `events` or `runs`,
the model query is a pipe of typed rows, filtered, shaped and drawn. Every lesson KQL has learned there applies:
short verbs, time first, explicit binning, bounded by default, completion from the schema, a final word for the
chart. That half should look as much like KQL as ergostat's words allow.

**The answer to the owner's question.** Kusto does not carry the structure down the query and resolve it at the end.
It carries a table, and the table's schema is all the structure there is. What it does resolve at the end is the
plan, which is a property of its engine, not of its language. The slice is a genuinely different idea, and the
nearest things in Kusto (`facet`, `fork`, `withsource=`, materialized views, graph snapshots) are the parts of it
Kusto's users already found they needed, built one at a time, without the model that ties them together.

## Sources

Microsoft documentation, read 2026-12-03. The `?view=microsoft-fabric` pages show the same text for Azure Data
Explorer, Azure Monitor and Sentinel unless a page says otherwise.

[overview]: https://learn.microsoft.com/en-us/kusto/query/?view=microsoft-fabric
[tech101]: https://azure.microsoft.com/en-us/blog/azure-data-explorer-technology-101/
[bp]: https://learn.microsoft.com/en-us/kusto/query/best-practices?view=microsoft-fabric
[extents]: https://learn.microsoft.com/en-us/kusto/management/extents-overview?view=microsoft-fabric
[let]: https://learn.microsoft.com/en-us/kusto/query/let-statement?view=microsoft-fabric
[mv]: https://learn.microsoft.com/en-us/kusto/management/materialized-views/materialized-view-overview?view=microsoft-fabric
[up]: https://learn.microsoft.com/en-us/kusto/management/update-policy?view=microsoft-fabric
[gm]: https://learn.microsoft.com/en-us/kusto/management/graph/graph-model-overview?view=microsoft-fabric
[dynamic]: https://learn.microsoft.com/en-us/kusto/query/scalar-data-types/dynamic?view=microsoft-fabric
[kl]: https://github.com/microsoft/Kusto-Query-Language/blob/master/src/Kusto.Language/readme.md
[graphsem]: https://learn.microsoft.com/en-us/kusto/query/graph-semantics-overview?view=microsoft-fabric
[makeseries]: https://learn.microsoft.com/en-us/kusto/query/make-series-operator?view=microsoft-fabric
[render]: https://learn.microsoft.com/en-us/kusto/query/render-operator?view=microsoft-fabric
[mat]: https://learn.microsoft.com/en-us/kusto/query/materialize-function?view=microsoft-fabric
[fork]: https://learn.microsoft.com/en-us/kusto/query/fork-operator?view=microsoft-fabric
[facet]: https://learn.microsoft.com/en-us/kusto/query/facet-operator?view=microsoft-fabric
[as]: https://learn.microsoft.com/en-us/kusto/query/as-operator?view=microsoft-fabric
[union]: https://learn.microsoft.com/en-us/kusto/query/union-operator?view=microsoft-fabric
[join]: https://learn.microsoft.com/en-us/kusto/query/join-operator?view=microsoft-fabric
[gmatch]: https://learn.microsoft.com/en-us/kusto/query/graph-match-operator?view=microsoft-fabric
[scan]: https://learn.microsoft.com/en-us/kusto/query/scan-operator?view=microsoft-fabric
[diffpatterns]: https://learn.microsoft.com/en-us/kusto/query/diffpatterns-plugin?view=microsoft-fabric
[gql]: https://learn.microsoft.com/en-us/kusto/query/graph-query-language?view=microsoft-fabric
[lascope]: https://learn.microsoft.com/azure/azure-monitor/logs/scope
[defendererr]: https://learn.microsoft.com/defender-xdr/advanced-hunting-errors
[graphga]: https://azure.microsoft.com/id-id/updates/kusto-graph-ga/
[az470309]: https://mc.merill.net/message/AZ470309
[az495985]: https://mc.merill.net/message/AZ495985

- KQL overview: https://learn.microsoft.com/en-us/kusto/query/?view=microsoft-fabric
- Azure Data Explorer Technology 101 (blog): https://azure.microsoft.com/en-us/blog/azure-data-explorer-technology-101/
- Query best practices: https://learn.microsoft.com/en-us/kusto/query/best-practices?view=microsoft-fabric
- Extents (data shards): https://learn.microsoft.com/en-us/kusto/management/extents-overview?view=microsoft-fabric
- `let` statement: https://learn.microsoft.com/en-us/kusto/query/let-statement?view=microsoft-fabric
- Materialized views: https://learn.microsoft.com/en-us/kusto/management/materialized-views/materialized-view-overview?view=microsoft-fabric
- Update policies: https://learn.microsoft.com/en-us/kusto/management/update-policy?view=microsoft-fabric
- Graph models: https://learn.microsoft.com/en-us/kusto/management/graph/graph-model-overview?view=microsoft-fabric
- Graph semantics overview: https://learn.microsoft.com/en-us/kusto/query/graph-semantics-overview?view=microsoft-fabric
- `graph-match`: https://learn.microsoft.com/en-us/kusto/query/graph-match-operator?view=microsoft-fabric
- GQL in Kusto: https://learn.microsoft.com/en-us/kusto/query/graph-query-language?view=microsoft-fabric
- Graph semantics GA (Azure Updates): https://azure.microsoft.com/id-id/updates/kusto-graph-ga/
- AZ470309, new graph operators preview (Message Center mirror): https://mc.merill.net/message/AZ470309
- AZ495985, persistent graphs preview (Message Center mirror): https://mc.merill.net/message/AZ495985
- `dynamic` type: https://learn.microsoft.com/en-us/kusto/query/scalar-data-types/dynamic?view=microsoft-fabric
- `make-series`: https://learn.microsoft.com/en-us/kusto/query/make-series-operator?view=microsoft-fabric
- `render`: https://learn.microsoft.com/en-us/kusto/query/render-operator?view=microsoft-fabric
- `materialize()`: https://learn.microsoft.com/en-us/kusto/query/materialize-function?view=microsoft-fabric
- `fork`: https://learn.microsoft.com/en-us/kusto/query/fork-operator?view=microsoft-fabric
- `facet`: https://learn.microsoft.com/en-us/kusto/query/facet-operator?view=microsoft-fabric
- `as` operator: https://learn.microsoft.com/en-us/kusto/query/as-operator?view=microsoft-fabric
- `union`: https://learn.microsoft.com/en-us/kusto/query/union-operator?view=microsoft-fabric
- `join`: https://learn.microsoft.com/en-us/kusto/query/join-operator?view=microsoft-fabric
- `scan`: https://learn.microsoft.com/en-us/kusto/query/scan-operator?view=microsoft-fabric
- `diffpatterns`: https://learn.microsoft.com/en-us/kusto/query/diffpatterns-plugin?view=microsoft-fabric
- Kusto.Language (parser, analyser, diagnostics): https://github.com/microsoft/Kusto-Query-Language/blob/master/src/Kusto.Language/readme.md
- Log Analytics query scope and time range: https://learn.microsoft.com/azure/azure-monitor/logs/scope
- Advanced hunting errors (Defender): https://learn.microsoft.com/defender-xdr/advanced-hunting-errors

Not verified this session: whether GQL in Kusto is still marked preview (its page lists limitations but carries no
preview note), and the preview dates, which come from Azure Updates notices and a mirror of them, not from the
Learn pages.
