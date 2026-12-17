# Querying: the model query, and the other three sources

This is a guide for the person at the **Query** page (Query in the nav, `/query`, or `/SYSTEM/query` for one system).
You know your model: its systems, stocks, goals, blocks and materializations. This guide is how to ask it things.

Every query here is real. Each one runs on the AWS simulators' example (`examples/aws-sim`), as it stands once
modelling has drafted its `task` materialization (one item an ECS task) and the chain of stocks it counts, with a few AI
sessions on the record: the test fixture `tests/fixtures/story1`. `tests/test_querying_doc.py` runs every one.

- [1. Start in five minutes](#1-start-in-five-minutes)
- [2. The model query in full](#2-the-model-query-in-full)
- [3. A cookbook](#3-a-cookbook)
- [4. The other three sources](#4-the-other-three-sources)
- [5. When it says no](#5-when-it-says-no)
- [6. Language changelog](#6-language-changelog)

The design behind the language, with its history, is `docs/bible/proposals/model-query.md`. Where the two differ, this
guide and the code (`ergostat/modelquery`) are right.

## 1. Start in five minutes

### What a query is

A model query reads your model as a graph, and answers with data a panel can draw. It is one line of steps joined
by `|`:

```
what to read | what to keep | as a shape
```

- **What to read** is where it starts: a system (`chirp`), `all`, or `$system` (the system the page is on).
- **What to keep** is any number of steps. Some choose parts of the model (`where kind = goal`). Some go from parts to
  rows of what the record holds (`items`, `runs`, `events`). Some shape the rows (`show`, `sort`, `first`).
- **`as` a shape** says what kind of data comes back: a `table`, a `series` over time, a `dynamics` diagram, a `log`
  of events. Each kind of panel draws some shapes and not others.

You never write SQL or PromQL in a model query. It writes them for you, and shows them under the box (Compiled).

### Eight first queries

Type each in the box and press Run (or ⌘↵).

**1. The whole system, drawn.** The system the page is on, as a stock-and-flow diagram.

```query
$system
```

With no `as`, parts are drawn as `dynamics`. Drawn by: Diagram.

**2. Its parts, as a table.** The same parts, one row each: id, kind, name, system.

```query
$system | as table
```

Drawn by: Table, Stat tiles, Bars, Document.

**3. Only the goals, and how each is doing.** `where` keeps the parts that pass. `show` names the readings you want.

```query
$system | where kind = goal | show state, keeps, value, how far | as table
```

Drawn by: Table, Stat tiles, Bars, Document, XY, Distribution, Heatmap.

**4. One goal's loop, as a block diagram.** `goal NAME` keeps that goal's control loop: its stock, sensor, controller,
valve, and the blocks filling them.

```query
$system | goal tasks-running-held | as control
```

Drawn by: Diagram.

**5. The stocks' levels over the window.** `as series` asks each part's main reading over time.

```query
$system | where kind = stock | as series
```

Drawn by: Time chart, Bars, Stat tiles, Table, Distribution.

**6. A materialization's states.** `materialization NAME` picks a materialization; `states` turns it into a row per state.

```query
$system | materialization task | states | show items now, median stay, p90 stay | as table
```

Drawn by: Table, Stat tiles, Bars, Document, XY, Distribution, Heatmap.

**7. Its items.** `items` gives a row per item, with any of its fields.

```query
$system | materialization task | items | where state = running | show cluster, launch_type, entered | sort entered | first 20 | as table
```

`where` keeps the running ones, `sort` orders them (the oldest in its state first), `first` cuts. Drawn by: Table, Stat
tiles, Bars, Document, XY, Heatmap.

**8. What a block has recorded.** `events` turns blocks into the events they recorded.

```query
all | keep block.ecs-feed | events | first 50 | as log
```

Drawn by: Log, Transcript.

### Reading the page

- **The box completes as you type.** After a `|` it offers only the steps that fit the rows you have, and the shapes
  that can draw them. After `keep` or `around` it offers the model's parts, each with a few words beside it. After
  `where` it offers what can be tested, and the values each takes. A shape that cannot work here is offered greyed,
  with the step that would fix it (for `as document` on many rows: narrow them first).
- **A mistake is underlined where it is**, with the reason under the box. Section 5 lists the common ones.
- **The answer line** says what came back: its shape, how many rows or events, and how many readings it read, split
  into *compiled* (a PromQL, SQL or event query it wrote) and *computed* (ergostat's own number, no query). Open
  **Compiled** to read the queries it wrote. They are read-only: to change one, change the model query.
- **"Drawn by: …"** lists every kind of panel that can draw this answer, by the shape it came back in: a query with
  no `as` that ends in rows (`all | where kind = goal | sort name`) is a table, and only parts are a Diagram's. The **Kind** select beside it greys the kinds
  that cannot, and says what each one needs. If the kind you chose cannot draw the answer, the page moves to the next
  that can. "No kind of panel draws this answer" means the query needs an `as` at its end.
- **Options** are the chosen kind's options (its `draw:`): columns, axes, style.
- **Rows** (folded under the answer) is the answer's first 50 rows as a plain table, whatever kind draws it. Use it to
  see the columns you can `show`, `sort` and test.
- **YAML of this panel** is the panel as a dashboard holds it: `{panel, query, draw}`. **Copy YAML** puts it on the
  clipboard, to paste into a dashboard in your model.
- **Add to a dashboard…** appends the panel to one of this system's dashboards, or to a new one, and saves it into the
  model.
- **Copy link** copies the address. The source, the query, the kind and its options are all in it.
- **Recent queries** are this browser's last twelve.
- **`# … !!make`**: write a comment line that says what you want and ends in `!!make`, then Run. An AI agent drafts the
  query for you, runs it, and puts it in the box with a kind that draws it. Section 2 has more.

## 2. The model query in full

### The graph it reads

Your model is one graph. Its **parts** are nodes, each named `kind.name`:

| kind | what it is |
|---|---|
| `stock` | something that accumulates (a backlog, a queue) |
| `flow` | a rate into or out of a stock |
| `auxiliary` | a value worked out from others (the age of the oldest item) |
| `parameter` | a constant the model declares or estimates |
| `sensor` | measures a stock or flow (never acts) |
| `controller` | decides, to hold a goal's setpoint |
| `valve` | acts: moves a flow |
| `block` | an agent: a person, an AI agent, a narrow AI agent, a decision, a program or a rule |
| `goal` | a setpoint held on a stock or auxiliary |
| `materialization` | the items folded from the record's events (a task, a session) |
| `budget` | a cap on spending, and the blocks it covers |
| `daemon` | a long-running process the model declares; read only for its readings |
| `system` | a system of the model; read only for its readings |

Its **edges** each have a kind:

| edge | from, to |
|---|---|
| `flow` | a stock to its outflow; an inflow to its stock |
| `information` | what drives a flow or an auxiliary (with its sign); a parameter its equation names |
| `signal` | a stock or flow to its sensor, the sensor to its controller, the controller to its valve, the valve to its flow, a goal to its controller |
| `fills` | a block to the role it fills |
| `counts` | a materialization to the stock or flow it counts |

Daemons and systems have no edges and are never drawn.

### The start

A query starts with one of:

| start | means | example |
|---|---|---|
| a system's name | that system and every system inside it | `chirp` |
| `all` | every one of your systems: the whole model but ergostat's own bookkeeping | `all` |
| `ergostat` | ergostat's own bookkeeping alone | `ergostat \| materialization ergostat.run` |
| a group | the union of its members | `(all; ergostat)` |
| a variable | its value, one of the above | `$system` |

`$system` is empty at the top level, and then means the top level's view of your systems.

**ergostat's own bookkeeping is a system of its own, named `ergostat`** (owner, 2026-12-16): its built-in
materializations (`ergostat.run`, `ergostat.goal`, `ergostat.inbox`, the leases, the clock, `session` ...), the systems
of a template marked internal (modelling, upkeep) and their blocks, goals and parts: what `drop internal` drops.
`all`, `$system` and your own systems leave it out; `ergostat | ...` asks of it alone, and `(all; ergostat)` is
everything. It is a scope of the same model, not removed from it: the steps that read runs as evidence about your items
(`runs`, `made`, `writers`, `lineage`, `causes`, `caused`, an item's work log) read them as before, and `all | events`
is still the whole record. `drop internal` still works, and after `all` changes nothing. A step that names one of
ergostat's own parts from `all` (`all | materialization ergostat.run`) answers empty with a note saying to start from
`ergostat`.

### The steps, in order

Steps run left to right, each on what the one before left. They come in four groups, and in this order:

1. **select** steps choose parts of the graph;
2. **expand** steps turn the parts into rows (items, runs, events...);
3. **shape** steps filter, choose columns, sort and cut rows (`where` also filters parts);
4. **`as`** says the shape of the answer. It comes last, and only once.

### Select steps

Each takes the parts the steps before left, and leaves fewer. A part is written `kind.name`, or a variable.

| step | keeps | example |
|---|---|---|
| `connecting A, B, ...` | the parts named and every part on a walk between two of them, along `flow` edges unless `along` says otherwise | `chirp \| connecting stock.tasks-provisioning, stock.tasks-running \| as dynamics` |
| `path A to B` | the shortest path from A to B, along `flow` and `information` unless said | `chirp \| path stock.tasks-provisioning to stock.tasks-running \| as table` |
| `around A within N` | the parts at most N stocks away from A (1 unless said), along every edge kind unless said | `chirp \| around stock.tasks-running within 1 \| as dynamics` |
| `goal NAME` | the goal's control loop and nothing else (as one row, `as document`: the goal itself): its stock, sensors, controller, valves, the stock's flows, the goal, and the blocks filling those roles; `as control` draws it as its row unless the panel says `layout: system` | `chirp \| goal tasks-running-held \| as control` |
| `loop NAME` | a feedback loop's parts, by its name or its label (R1, B2) | `chirp \| loop B1 \| as dynamics` |
| `scope NAME` | one part of one view, as the scope graph of the query's start cuts it (*Scopes: the model's parts, per view*): its id (`dynamics:NAME`, `control:NAME`, `process:NAME`, `model:NAME`, `loop:NAME`, `lifecycle:NAME`), or its name alone when one scope has it | `chirp \| scope loop:tasks-running-held \| as control` |
| `item ID` | what one item passed through (`as process`: its materialization's map, its answer's `path` the item's own states, moves and where it is now, drawn in ink) | `all \| item $item \| as process` |
| `materialization NAME` | what a materialization counts | `chirp \| materialization task \| as process` |
| `budget NAME` | that budget | `modelling \| budget ai-daily \| show spent, cap \| as table` |
| `about ENTRY` | the parts an Inbox entry is about, and the loops of the goals among them | `all \| about $item \| as control` |
| `keep A, B, ...` | only the parts named | `(all; ergostat) \| keep block.drafter, block.stopper \| as table` |
| `focus on (Q)` or `focus on A, B` | what Q names and what matters around it: its loops, the flows feeding and draining its stocks and the stocks at their other ends, the goals on those stocks with their loops; ranked, and `via` says why each is kept | `chirp \| focus on (chirp \| goals stuck) \| show via \| as table` |
| `drop where TEST` | everything but the parts that pass the test; each kept neighbour gets a stub | `chirp \| drop where kind = parameter \| as dynamics` |
| `drop edges KINDS` | every part, without the edges of those kinds | `chirp \| drop edges information \| as dynamics` |
| `fold SYSTEMS` or `fold all` | those systems drawn as one box each | `all \| fold tasks \| as dynamics` |
| `open SYSTEMS` or `open all` | those systems drawn opened | `all \| open all \| as dynamics` |

`along KINDS` takes edge kinds, joined by commas: `chirp | connecting stock.tasks-pending, stock.tasks-stopped along
flow, information | as dynamics`.

**`goal NAME` and one row.** `goal NAME` keeps the goal's loop wherever a loop is asked for: drawn (`as control`,
`as dynamics`), listed (`as table`, `as series`), or expanded (`steps`, `parts`, `items`). Where one row is asked
for, `as document`, it is the goal's own row: `chirp | goal tasks-running-held | as document`.

A cut is marked, never silent: a drawing shows a stub where a kept part lost a neighbour.

### Scopes: the model's parts, per view

The model falls into parts that are not linked, found by graph analysis and never declared (invariant 8), and each
view cuts it on its own links: the dynamics on `flow` and `information`, the control on `signal` (each goal's loop,
and the plant it measures and sets), the process on the relations between materializations. So the dynamics may be one
part where the control is three, and the process many. Each part is a **scope**, `VIEW:NAME`, named from its goal,
else its main stock, else its materialization:

| view | its parts | joined by |
|---|---|---|
| `dynamics` | stocks, flows, auxiliaries, parameters | `flow`, `information` |
| `control` | goals, controllers, valves, the sensors a controller reads, what they measure and set | `signal`, and the plant's `flow` |
| `loop` | one goal's loop (inside a control part; loops may share a valve or a stock) | |
| `process` | materializations, and what each counts | the relations between materializations |
| `lifecycle` | one materialization and what it counts | |
| `model` | everything: two `model` parts have no relationship in the model at all (*truly separable*) | every link kind but `fills` |

What touches everything is the **context**, in no part: budgets, daemons, a system's own node, a block that fills
roles in two parts or in none (a collector), ergostat's own upkeep (modelling) beside a slice with parts of its own.
A node wired to nothing in a view is loose there, not a part. The scopes of a slice are computed once, from the model
alone; they overlap where they share parts, and those overlaps are the **scope graph**.

```query
chirp | scopes | as table
```

`scopes` lists the scopes holding something the steps selected (a row each: `scope`, `view`, `name`, `elements`,
`stocks`, `flows`, `goals`, `materializations`, `blocks`, `parts` (the truly separable parts it falls in), `rest`,
`overlaps` (each scope it shares parts with, and the Jaccard index)); `scopes | as graph` draws the scope graph.
`scope NAME` keeps one, and any query can be scoped by it: `chirp | scope loop:tasks-running-held | stocks | as
series`. A drawing (`as dynamics`, `as control`, `as process`) also says its **segments**: the parts it draws apart,
each its drawn nodes, the model parts it draws, the scope of that view it is (`scope`) and every one it draws
something of (`scopes`: more than one where the drawing joins what the model's links keep apart), with the scope
graph of the query's start (`scope_graph`).

### Narrowing and widening

Most steps narrow: each takes what the steps before left and keeps some of it, so **a narrowing step never grows the
answer**, as in most query languages: never more parts, rows or loops drawn than the query without it. A step that
grows it says so: it is a widening step, the language's joins. No step widens without saying it.
(Proposed, not built: these rules as laws of a language about one type, in [the model algebra](proposals/model-algebra.md).)

| kind | steps | what it does |
|---|---|---|
| narrowing | `goal`, `keep`, `focus`, `where`, `drop`, `connecting`, `path`, `around`, `loop`, `item`, `materialization`, `budget`, `about`, `first` | keeps some of what is left (`around A within N` walks only the parts left: from `all`, the neighbourhood of A; after `goal X`, the part of X's loop near A) |
| widening | `loops` (before a drawing or a select step), `with`, `follow`, `neighbours` | adds what is joined to what is left: the loops through the parts, the items a relation names, an item's neighbours |
| a change of shape | `items`, `runs`, `events`, `steps`, `parts`, `states`, `sessions`, `loops` (before anything else) and the other expand steps; `show`, `sort`, `as` | turns parts into rows of another kind, or says how they are shown; it is compared with nothing before it |
| drawing only | `open`, `fold`, `drop edges` | changes how the parts are drawn, never which |

**`loops`: every loop through what is selected.** Before a drawing (`as control`, `as dynamics`, `as process`) or a
select step, `loops` widens the parts to every loop that passes through one of them, by loop membership: each goal's
control loop that holds a selected part (one loop for a goal; for a stock, a flow or a block that several loops share,
each of them), and each feedback loop (R1, B1) through one. It stays within what the query's start selects.

```query
all | keep stock.tasks-running | loops | as control
```

```query
all | goal tasks-running-held | loops | as control
```

The first draws every loop through `tasks-running`; the second the goal's loop and every loop sharing a part with it
(a block that acts for several goals brings their loops: the picture `goal X | as control` drew before 2026-12). Before
anything else (`as table`, `show`, `where` on rows), `loops` lists the feedback loops through the parts, a row each
(*Expand steps*, below). `around A within N` is distance (the parts at most N stocks from A, among those left);
`loops` is loop membership (whole loops, however far they reach).

**The control loops a query draws (`as control`).** The Blocks view draws whole loops for whole selections, and only
what is selected for narrowed ones:

- `all | as control`: every control loop of your systems, every system open; ergostat's own (modelling's) are left
  out, as `all` leaves them. `(all; ergostat) | as control` draws them too, and `ergostat | as control` alone.
- `$system | as control`, `SYSTEM | as control`: that system's view, as the Diagrams page draws it: its own loops, and
  a system inside it (modelling's too) one box with its goals in words. `open` opens one.
- `goal X | as control`: X's loop alone, drawn as its row (the Blocks diagram's `layout: row`) unless the panel says
  `layout: system`. A goal in a system inside the start is not in the start's view: `all | goal NAME`, or start from
  its system.
- after any other narrowing step (`keep`, `where`, `drop where`, `item`, `materialization`): the blocks of the parts left,
  a wire to a part left out ending at a port; a goal's loop drawn whole only when the goal is among them. `loops`
  draws the loops through them whole.

There is no union of two queries, and no step that joins two selections: `goal X | goal Y` is the parts the two loops
share. Two goals' loops are `where kind = goal and name in (X, Y) | loops`.

### `where`: testing parts

Before any expand step, `where` tests parts. After one, it tests rows (see below).

| test | passes when | example |
|---|---|---|
| `kind = K` | the part is of that kind | `where kind = block` |
| `name = N` | its name is N | `where name = stopper` |
| `id = I` | its id (`kind.name`) is I | `where id = goal.tasks-running-held` |
| `system = S` | it is defined in system S (`''`: the top level) | `where system = tasks` |
| `in S` | it is in S or a system inside S | `where in modelling` |
| `scope = S` | S contains it: defined there, or brought in by an edge | `where scope = tasks` |
| `internal` | it is ergostat's own (modelling's blocks, the built-in materializations): the `ergostat` system, which `all` leaves out | `drop where internal` |
| `rung = R` | a block's rung: `person`, `ai`, `narrow-ai`, `decision`, `program`, `rule` | `where rung = ai` |
| `daemon` | a block that has a daemon | `where kind = block and daemon` |
| `inferred` | a stock, flow, auxiliary or parameter inferred from data, not declared | `where kind = flow and inferred` |
| `state = S` | a goal's state: `met`, `correcting`, `stuck`, `unmeasured` | `where state = stuck` |
| `unwired` | it is wired to nothing in the model: no edge of any kind (flow, information, signal, fills, counts) joins it to another part, and, for a block, nothing it reads or commands (a block that reads or commands itself is wired); never a system, a daemon, a budget, or a collector or sampler block, which are never drawn wired | `where unwired` |
| `wired` | it is wired to another part (as `unwired` says; neither holds of a part never drawn wired) | `where kind = block and wired` |
| a reading | any reading the part carries (below) | `where failing` |

The operators:

| operator | means | example |
|---|---|---|
| `=` and `!=` | equal, not equal (as text) | `where state != met` |
| `~` | matches a pattern, `*` any text and `?` one character | `where name ~ 'tasks-*'` |
| `<`, `>`, `<=`, `>=` | compares a number or a duration: `5`, `1.5`, or `30s`, `5m`, `2h`, `1d`, `1w` (in seconds) | `where events > 5` |
| `in (A, B)` | one of these | `where kind in (goal, block)` |
| a bare word | true: not empty, not zero, not false | `where internal` |
| `and`, `or`, `not`, `( )` | combine tests | `where kind = goal and not (state = met)` |

`=`, `!=`, `~` and `in` compare text; `<`, `>`, `<=` and `>=` compare numbers, and a row with none passes no
comparison. A comparison of a reading that holds text is an error. Quote a value with spaces or odd characters:
`where name = 'a b'`.

### The readings a part carries

A reading is a value a part has. Name it in `show` to get it as a column, test it in `where`, order by it in `sort`.
Each says its class on the page: **literal** (from the model as written), **compiled** (a query it wrote and ran), or
**computed** (ergostat's own number).

| kind | readings |
|---|---|
| stock | `level`, `unit` |
| auxiliary | `value` |
| flow | `rate`, `how` (how it is measured), `disturbance` |
| parameter | `value` |
| sensor | `latest`, `measures`, `health`, `failing`, `failed in a row`, `last read` |
| valve | `position`, `openings`, `flow` |
| controller | `decisions`, `holds` |
| goal | `state`, `keeps`, `unit`, `value`, `r` (the setpoint), `y` (what it measures), `e` (the error), `u` (what its valve does, over time), `how far`, `acting`, `stuck at`, `root`, `who acts`, `how`, `holds`, `root evidence`, `why`, `time off`, `off since`, `back in`, `slowest back`, `times off`, `answers in`, `acted`, `open loop`, `urgency`, `allowed lo`, `allowed hi`, `behaviour`, `law`, `settling`, `saturation`, `trend`, `stock`, `sensors`, `last read`, `measured from`, `measured by`, `remedy`, `control loop`, `control says`, `process`, `fit`, `not proposed`, `from` (the system it is in, when a system's view has it from elsewhere: by an edge or the system's `needs:`; none from `all`), `description` |
| block | `rung`, `rung n`, `type`, `model`, `state`, `runs today`, `spend today`, `recorded` (events in the window), `a minute` (events in the last minute), `failing`, `fault`, `alarm`, `running since`, `running for`, `ran`, `failed in window`, `durations`, `took p50`, `took p90`, `machine`, `serves`, `engaged`, `mode`, `defined at`, `definition`, `about`, `commanded by`, `commands`, `working now`, `rung over versions`, `ladder` (its move down the ladder in a line), `moving to rung`, `ladder phase`, `agreement share` (with `as series`, over time), `agreement said` ("matched 47 of the 50 sampled", over the sampled N), `sampled`, `skipped`, `held`, `ladder outcomes`, `decision cost`, `moves`, `on blocks`, `what`, `what heading`, `rung hint`, `roles`, `hints`, `exception`, `exception why`, `not run`, `not run why`, `last run`, `runs when`, `runs in window`, `cost in window`, `cost known`, `tokens in window`, `cpu in window`, `peak memory`, `prompt`, `log`; where it is placed (MODELLING-WELL.md, *Placing agents*): `agent` (the agent it runs on: its `agent:`, else itself), `agent kind`, `agent blocks`, `shares its agent with`, `agent at once`, `agent busy` (the agent's utilisation over the window: its blocks' running time over its `at-once`), `agent waiting`, `agent cost`, `bottleneck` (`the bottleneck`, `near its capacity` or none), `agent says` (all of it in a line), and its own `busy` (the share of the window its runs ran) and `waiting` (the items waiting for it now) |
| budget | `cap`, `spent`, `covers` |
| daemon | `state`, `why`, `serves`, `restarts`, `restarts in all`, `last line`, `in flight`, `concurrency`, `cpu`, `memory`, `alarm`, `object`, `run` |
| system | `quiet`, `goals`, `goals inside`, `stuck`, `state`, `inside`, `shows`, `needs` (its `needs:`, the goals inside it its own working depends on: `goal.NAME` each), `description` |
| materialization | `items now`, `objects`, `open`, `not finished`, `title`, `description`, `by state`, `arrived`, `events taken`, `kinds of event`, `fields`, `arrivals`, `finished an hour`, `quiet`, `finished`, `finished states`, `median took`, `process map`, `drawn`, `read since`, `capped`, `query`, `key`, `key fields` (its key's fields as a list; none when each event's own item is its key), `id pattern`, `states` |

Four short names: `items` is `items now`, `spend` is `spend today`, `setpoint` is `r`, `error` is `e`.

Every part also has `id`, `kind`, `name` and `system`.

**A reading over time in a table cell.** `show R over the window` puts each part's series of R in its row, drawn as a
sparkline:

```query
$system | where kind = stock | show level over the window | as table
```

### Expand steps: from parts to rows

An expand step follows a link the model holds, and turns what you have into rows. Each writes its own query.

**From a materialization** (choose one with `materialization NAME`, or keep a stock a materialization counts):

| step | a row for each | columns | example |
|---|---|---|---|
| `states` | state | `state`, `step`, `stage`, `items now`, `median stay`, `p90 stay`, `arrivals` (an hour), `wip`, `stay`, `finished` | `chirp \| materialization task \| states \| as table` |
| `items` | item | `id`, `state`, `first`, `last`, and any field you `show`, `sort` or test (below); with no `show`, `as table` adds all the items' own fields (declared and held, then held but undeclared, by name; at most 40) | `chirp \| materialization task \| items \| first 10` |
| `moves` | move from one state to another | `from`, `to`, `count`, `median time` | `chirp \| materialization task \| moves \| as graph` |
| `moved` | move an item made in the window, newest first (at most 500, its total counted) | `time`, `item`, `from` (none: it arrived), `to`, `event` (the kind of event that moved it), `materialization`, `arrived`, `finished` (1 or 0), `title` | `ergostat \| materialization ergostat.model-change \| moved \| where to = accepted \| as table` |
| `fields` | field | `field`, `type`, `key`, `distinct`, `empty` | `chirp \| materialization task \| fields \| as table` |
| `kinds` | kind of event it takes | `kind`, `when`, `moves to`, `writes`, `events` | `chirp \| materialization task \| kinds \| as table` |
| `counted` | part of the model that counts it | `id` (the part's, first: a repeat's `$row`), `kind`, `name`, `why`, `system`, `state`, `link`, `stuck at` (a stuck goal's: where its loop stops) | `chirp \| materialization task \| counted \| as table` |
| `readers` | part of the model that reads its items: `counted`'s, and the owner's dashboards that ask of it | `counted`'s, with `now` and `when` | `chirp \| materialization task \| readers \| as table` |
| `writers` | block, collector or person whose events fold into its items: their moves in the window by source, and its newest 20 items' events | `writer`, `kind` (collector, block, ergostat, person, outside), `rung`, `types`, `events`, `moves`, `fields`, `runs`, `first`, `last`, `why`, `goal`, `declared`, `link` | `chirp \| materialization task \| writers \| as graph` |
| `writers` (of several: `all \| materializations`, `$system`) | writer and kind of thing it writes, and block and kind of thing it reads (the production chain: `as graph` draws program → kind → program) | `writer`, `way` (`writes`, `reads`: it takes its items, it is started by one of their types, or its runs took one), `materialization`, then as one's | `all \| materializations \| writers \| as graph` |
| `lineage` | field of its items and the writer that set it, summed (each kind's newest items) | `field`, `materialization`, `set by`, `kind`, `rung`, `event` (the type it set it by most), `as`, `items` (on how many it did), `of` (how many were read), `changes`, `runs`, `when` (the newest), `why`, `declared`, `declared by`, `seen` | `all \| materializations \| lineage \| as graph` |
| `associations` | association between the materializations kept (and one reaching outside them, its far end a stub), a kind of link: docs/stories/09 | `from`, `role`, `to`, `inverse`, `cardinality` (1:1, N:1, 1:N, N:M: as written, else counted), `from end`, `to end` (`1`, `0..1`, `1..*`, `0..*`: how many of that end one item of the other has), `source` (`field run.experiment`, `event run.predicted`), `declared` (declared or inferred), `links`, `from linked`, `to linked`, `most`, `relation`, `system`, `link` | `$system \| where kind = materialization \| associations \| as graph` |

**From items** (after `items`):

| step | a row for each | columns | example |
|---|---|---|---|
| `stays` | time an item spent in a state | `id`, `lane` (the state), `start`, `end` | `all \| item $item \| items \| stays \| as table` |
| `spans` | state an item was in, with what moved it, an item at a time (at most 24: a lane each) | `state`, `start`, `end`, `by`, `source`, `why`, `moved`, `event`, `item` (the lane), `via` (with's: itself or the relation), `bad` (in a `lost:` state, an alarm raised, a goal missed past its on-delay) | `all \| item $item \| items \| with relations \| spans` |
| `fields` | (one row) the item's own fields | its fields | `all \| item $item \| items \| fields \| as document` |
| `steps` | step the model declares for its materialization | `n`, `step`, `status`, `first`, `last`, `by`, `state` | `all \| item $item \| items \| steps` |
| `compare` | state, against the materialization's other items | `state`, `took`, `now`, `visits`, `p50`, `p90`, `stays`, `past` | `all \| item $item \| items \| compare` |
| `placed` | field whose value stands out among its peers' | `field`, `value`, `as`, `placed` | `all \| item $item \| items \| placed` |
| `relations` | related item, either way | `relation`, `rule`, `way`, `other`, `name`, `title`, `materialization`, `state`, ... | `all \| item $item \| items \| relations` |
| `refused` | change the materialization could not take | `time`, `type`, `form`, `why`, `event`, `link` | `all \| item $item \| items \| refused` |
| `numbers` | change of a numeric field | `time`, `field`, `value`, `unit` | `all \| item $item \| items \| numbers` |
| `moved` | move it made, its whole history, oldest first (at most 50 items) | as a materialization's `moved` | `all \| item $item \| items \| moved` |
| `buckets` | bucket of time, with its events by kind | `time`, `kind`, `events`, `size`, `total` | `all \| item $item \| items \| buckets` |
| `follow FIELD` | item a relation names (either way) | the target materialization's `items` columns | `ergostat \| materialization session \| items \| follow task` |
| `with REL, ...` | the item itself, and the items each relation names (`relations`: every relation of it, either way) | `id`, `materialization`, `via`, `from`, `state`, `first`, `last` | `all \| item $item \| items \| with runs, sessions` |
| `field PATH` | element of a list or map field | its keys, or `value` | `ergostat \| materialization ergostat.unexplained \| items \| where state = sent-back \| follow change \| field review.findings` |
| `sessions` | AI session of the item: those that name it (as `follow sessions` reaches them), and those its runs started | `id`, `started`, `took`, `turns`, `tokens`, `cost` | `all \| item $item \| sessions` |
| `events` | event about the items | (a log) | `all \| item $item \| items \| events \| as log` |
| `next` | state it is likely to move to next, from the state it is in (none once finished) | `state`, `share` (0 to 1), `moves`, `finished`, `from` | `all \| item $item \| items \| next` |
| `blocking` | block that could take it from its state, each with why it does not now (`why` is the first of these; this is every one) | `block`, `agent`, `rung`, `why not` (its where:, its pool, a gate, the budget, the engine, its runs failing, or what holds the item before any block looks: a lease, what it waits on; `would take it now` when nothing does), `kind`, `since` | `all \| item $item \| items \| blocking \| show block, agent, rung, why not \| as table` |
| `runs` | run that touched the items (the item index's `run_links`, kept past the cap on a block's runs), newest first; at most 50 items | as `runs` from blocks: `block` (a lane), `agent`, `rung`, `who` (block, rung and agent in words, a lane), `started`, `ended`, `outcome`, `item`, ... | `all \| item $item \| items \| runs \| as spans` |
| `lineage` | field of it (its state first), and each its materialization declares that it does not hold yet | `field`, `value`, `set by`, `kind`, `rung`, `event`, `as`, `run`, `when`, `changes`, `why`, `declared`, `declared by` (its kinds of event alone), `seen` | `all \| item $item \| items \| lineage` (`as graph`: its fields ← the runs that set them ← what those runs took and what started them) |
| `lineage` (of several items) | field and the writer that set it, summed over the items (at most 50) | as a materialization's `lineage` | `all \| materialization task \| items \| lineage \| as graph` |
| `writers` | block, collector or person whose events fold into it | as a materialization's `writers` | `all \| item $item \| items \| writers` |
| `writers` (of several items) | writer and kind of thing it writes, and block that took them | as `writers` of several materializations | `all \| materialization task \| items \| writers \| as graph` |
| `readers` | part of the model that reads it now: a stock counting its state, a flow that counted its move, a block that takes or took it, the goals on those, the loops, the dashboards | `id`, `kind`, `name`, `why`, `now`, `when`, `state`, `stuck at`, `system`, `link` | `all \| item $item \| items \| readers` |
| `causes` | item (a run is one), or event about no item, that caused its events, upstream | `item`, `materialization`, `name`, `state`, `what`, `source`, `type`, `caused`, `events`, `hops`, `first`, `last`, `way` | `all \| item $item \| items \| causes` |
| `caused` | item (or run) its events caused, downstream | as `causes` | `all \| item $item \| items \| caused` |
| `associations` | item it is linked to, grouped by association: those its relations name and those naming it (at most 10 an association, then a row of how many more, `link` to them all) | `association` (the group: role, the other kind, how many, cardinality, source), `role`, `materialization`, `way`, `count`, `cardinality`, `source`, `declared`, `item`, `said`, `state`, `facts` (the link's own: `predicted setosa`), `more`, `link` | `all \| item $item \| items \| associations \| as table` |
| `changes` | change it took, oldest first: each field an event changed and each move (also after `item ID` alone) | `time`, `event`, `type`, `kind` (its materialization's kind of event), `field` (`state` for a move), `from`, `to`, `op`, `by` (the writer), `rung`, `run`, `part` (the where: the role its writer fills, a valve first, else the block; for a move no block of the model made, the flow that counted it), `flow`, `into` (the stock it came to be counted in), `lane`, `start`, `end` | `all \| item $item \| changes \| as table` |
| `through` | contact it had with a part of the model, oldest first: a stay in a stock that counted it (`present in`, a span), a move a flow counted (`moved by`), a block that took it or wrote its events and the roles it fills (`acted on it`), a sensor that counted it (`read it`), a goal on a stock it was in (`counted toward`) (also after `item ID` alone) | `id` (the part), `kind`, `name`, `way`, `start`, `end` (none while still there), `state`, `times`, `now`, `goal`, `by` (a move's event type; a block's `took it` or `wrote it`), `lane`, `link` | `all \| item $item \| through \| as table` |
| `neighbours` | item it is related to, or that caused or was caused by it | `item`, `materialization`, `name`, `state`, `way` (related, upstream, downstream, both), `how`, `events`, `last` | `all \| item $item \| items \| neighbours \| as graph` |

`items` reads any field the materialization declares, and these besides, each only when you name it:

- `entered` (when it entered its state), `events` (how many events it took), `latest` (its latest event's type);
- `took`: how long it took, from its arrival to when it entered the finished state it is in, or to now while it is
  open (a duration, in seconds; kept by the item index as it folds, so asked of every item at once);
- `why`, `waiting`, `next`, `evidence`: why it is not done, as `ergostat why` says it (the first 20 rows);
- `expected done`, `expected by`, `expected why`: the forecast's p50, p90 and why;
- `materialization`, `notes`, `belongs to`, `on the diagrams`, `examples`: what is said beside an item on its page;
- `sessions n`, `runs n`, `cost`: its work through its relations;
- a key inside a JSON field, by its path: `review.round`, `edit.lines[0]` (`show`, `where`, `sort`, and `{review.round}`
  in `say`), read with its other fields in one query. A path no item's field holds, while some item holds the field, is
  an error saying what the field holds (a bare id is no map), never a column of nulls;
- a related item's field, through a to-one relation the materialization declares: `paper.published`, `parent.state`
  (`show`, `where`, `sort`; a relation wins over a map field's path of that name). To one: `cardinality: 1:1` or `N:1`,
  or none written and no item holding more than one link (as a computed field reads one, SPEC section 5a); to many is
  an error pointing to `with REL` (each beside its item) or `follow REL` (them as rows). Read through the links the
  item index keeps (`item_links`), in the same query;
- `its content`: what each item says: its fields declared `about: content`, its `show:` first, else (inferred, and
  said so) every field but its process (count and sum folds, leases, a field computed only from those), its state and
  what only feeds a relation; at most 14. After `follow REL`, the items reached are shown by the other items each names
  (an association's other ends, by their words: `of_paper.title`, each a link), in place of the ids and copies that
  name them; an end the same on every row is left out, and so is the id when it says nothing those links do not.
  `all | item dropout-llm | items | follow cells | show id, its content`: each cell's hypothesis, paper, rating and quote;
- `its numbers`: the fields it declares a number (or a duration), in its order; with none declared, those every item
  holding them holds a number in (inferred, and said so). A points panel's two axes with no field named:
  `items | show $x, its numbers | as points` (C13 draws its first number against the next).

**A column named by a variable.** `show $with` and `where $field = $value` name their column from the page's variable:
none chosen (or `all`, or empty) and the column, or the test, is left out, so "all or one" is one query
(docs/proposals/items-drill-down.md, G3).

`item ID | items` is that one item's row, in its materialization.

**The materializations as entities** (docs/stories/09-how-do-my-kinds-of-things-relate.md, docs/proposals/associations.md):
`associations` reads each materialization's `relations:` (with `role:`, `cardinality:`, `from:` and `inferred:`) and the
item index's counts of each association's links, kept as it folds (the SQL view `association_counts`): one read for
every association and one count of items a materialization, never the record. `as graph` draws a node a materialization (its
`name`, `objects`, `open`, `key`, `system`, `states`, and `says`, "150 items, no states") and an edge an association,
its columns as the edge's fields; a subsystem one level in is grouped (`group`), a deeper one folded to one node.

**An item as a node** (docs/stories/07-an-item-as-a-node.md). An item sits in four graphs, and a step reads each:
its lifecycle (`next`: the states its materialization's items are known to move to from where it is, each with its share
of those moves, all time, from the item index's count of each move), its makers (`writers`: who recorded its events;
`lineage`: for each field, the event that last set it, its writer and rung, its run, when, and why that writer acts,
beside the kinds of event that are declared to write it), its dependents (`readers`: what counts its materialization,
narrowed to what counts this item now, with each goal's state and where a stuck one stops) and its neighbours
(`causes`: what its events name as `causedby`, followed through a run's start and events about no item, four steps at
most; `caused`: the events that name its events, the same way down; `neighbours`: those and its `relations` as one
table, `as graph` drawing it in the middle). Each reads the item's own fold (its events by its key), the item index and
the record's indexes (an event by its id, the events that name one as `causedby`), bounded: 200 of its events
followed, 300 lookups by id and 2,000 of what an event caused at most, said in the answer's notes when cut. A
`writers` of a materialization reads its moves in the window by the source that made each, and the events of its newest 20
items. `writers` and `readers` after `item ID` alone (no `items`) are refused: say `items` for the item's, or `materialization
P` for its materialization's.

**Over a wider slice** (2026-12-16). `writers` and `lineage` never refuse more than one: over several kinds of thing
(`all | materializations | writers`) or several items (`materialization question | items | lineage`)
they sum. `writers` of several is the production chain: who writes each kind (`way` writes) and who reads it (`way`
reads: a block that takes its items or is started by one of their types, as the model declares, and the blocks whose
runs took one of them, from the item index), drawn `as graph` program → kind → program. `lineage` of several is a row
per kind, field and writer, with on how many of the items it set the field; `as graph` draws writer → field → kind.
One item's lineage `as graph` draws its fields, the runs (or events) that set them, and what each run took and what
started it. Each kind's newest items are read (20 for one kind, 60 shared among several, at least 5 a kind, while they
hold at most 20,000 events); the items given, at most 50 holding at most 60,000 events; each cut is said in the notes.

**One item explored** (docs/stories/20-exploring-one-item.md). `changes` is what happened to it, field by field:
each change from what to what, who made it (`by`, `rung`, `run`) and *where* in the model (`part`: the valve or other
role its writer fills, else the block; a move no block of the model made, the flow that counted it), with the flow that
counted a move and the stock it came to be counted in. `through` is where it was: its **presence** in each stock that
counted it, a span from when it came into a state the stock counts to when it left (one span while it stays counted,
whatever states it passes through there; leaving ends the span, it is never a negative row), each move a flow counted,
each block that took it or wrote its events with the valve it fills and that valve's flows, each sensor that counted it
while it was there, each goal on such a stock. Its **contributions**, what it counted in, are `through | where way in
('read it', 'counted toward')`. Both read the item's own fold (its events by its key) and the model, never the record;
at most 500 rows, its latest. `as spans` draws them on one time axis (`lane` a field, or a part's kind and name);
`through | as graph` draws the parts it touched with the model's edges between them.

```query
all | item $item | through | where way = 'present in' | show name, start, end, state | as table
```

**A time step narrows an item.** After `item ID`, or before it, `between`, `since` or `during` keeps only what the item
touched in that window: `item ID | between T1 and T2 | as control` (or `as dynamics`, `as table`) draws its path
narrowed to the parts it was in contact with then, and `changes` and `through` after a time step keep only the rows in
it. Without one they read its whole life. `between $from and $to` with no value chosen for either narrows nothing (as
`where PROP = $NAME`), and one end not chosen is the window's own, so one query serves the whole life and a range a
dashboard chooses.

```query
all | item $item | since 1h | changes | where field = state | show time, from, to, by, part | as table
```

**From blocks** (keep blocks first: `where kind = block`, or `keep block.NAME`):

| step | a row for each | columns | example |
|---|---|---|---|
| `runs` | run | `id`, `block`, `agent`, `started`, `ended`, `outcome`, `cost`, `session`, `rung`, `took`, `produced`, `error`, `tokens`, `item`, ... | `all \| where kind = block \| runs` |
| `episodes` | a continuous block's episode (a switch, a step, a daemon's start or restart), newest first | `id`, `block`, `started`, `ended`, `kind`, `why`, `woke`, `did`, `produced`, `rung` | `all \| where kind = block \| episodes` |
| `queue` | what waits for a resident's next turn, the owner's words first | `arrived`, `kind` (message, answer, event, item), `type`, `item`, `text`, `from`, `id`, `priority` (owner or work), `block` | `all \| where kind = block and name = integrator \| queue \| as table` |
| `sessions` | AI session | `id`, `started`, `took`, `turns`, `tokens`, `cost` | `ergostat \| keep block.drafter \| sessions` |
| `events` | event the block recorded | (a log) | `all \| keep block.ecs-feed \| events \| as log` |
| `made` | item its runs made: one an event of its runs landed on | `materialization`, `item`, `name`, `title`, `about`, `state`, `events`, `first`, `last`, `run`, `block`, `n` | `(all; ergostat) \| where kind = block and name = $agent \| made` |
| `compared` | comparison on its move down the ladder: the incumbent's run beside its candidate's (a candidate's: the role it shadows), newest first | `time`, `item`, `incumbent`, `candidate`, `agreed`, `differed`, `incumbent run`, `candidate run`, `role`, `by`, `phase` | `(all; ergostat) \| where kind = block and name = $agent \| compared \| where agreed = disagreed` |

`made` is what an agent produced, not what it did: a page drafter's questions, each with its state (asked, drafted,
kept, dropped), not its runs. It reads each block's newest 200 runs (as the item index keeps them) and follows what
each one caused (`causedby`, the record's index, never a scan), through events about no item (a block's own events) up
to four steps, as the Process map's caused edges do; a run's start and end are never followed, so a run it started
made its own. A row is an item, newest first: `events` how many of its runs' events landed on it, `first` and `last`
when, `run` the latest run that made it (a link), `state` and `title` the item's now (its `title`, else `name`,
`question` or `summary`; `name` its name, as its page says it: a question's words; `about` its other words, a named item's title, else its question, summary or description). `n` is 1, so `show materialization, n | as pivot` counts them by materialization. An AI block's
sessions are what its runs made too: `where materialization != session` leaves them out. Only events recorded since
2026-12-01 say which run made them everywhere; a draft from before then is not listed.

`all | sessions` is every session.

**From runs or sessions:** `events` is each one's events. A session's events draw as its transcript. After `made`,
`events` is the events of the items it made.

**From goals** (choose one with `goal NAME`, or keep goals): each gives rows only while the goal misses (stuck or
correcting).

| step | a row for each | columns | example |
|---|---|---|---|
| `steps` | step of the loop, up to where it stops | `step`, `says`, `stuck`, `first`, `stops`, `link`, `word` | `chirp \| goal tasks-running-held \| steps` |
| `parts` | role in the loop | `n`, `kind`, `name`, `mode`, `agent`, `rung`, `filled`, `last`, `reading`, `stops`, `stop` | `chirp \| goal tasks-running-held \| parts` |
| `funnel` | step of its maker of changes | `step`, `says`, `changes`, `stopped by`, `link` | `ergostat \| goal events-explained \| funnel` |
| `decisions` | kind of decision its controller made | `decision`, `count`, `link` | `chirp \| goal tasks-running-held \| decisions` |
| `crossings` | time it crossed its bound | `time`, `crossing`, `value`, `how far`, `link` | `chirp \| goal tasks-running-held \| crossings` |
| `alarms` | bad event about it: missed past its on-delay (`goal.delayed`), or an alarm block watching its part raised | `time`, `alarm` (in words), `by` (on-delay, or the alarm block), `cleared`, `link`, `bad` | `chirp \| goal tasks-running-held \| alarms` |
| `proposals` | proposal of the loop's analysis | `id`, `kind`, `title`, `reason`, `diff`, `actions` | `ergostat \| goal model-fits \| proposals` |

**From any parts:**

| step | a row for each | columns | example |
|---|---|---|---|
| `scopes` | scope of the query's start holding one of them (*Scopes: the model's parts, per view*) | `scope`, `view`, `name`, `elements`, `stocks`, `flows`, `goals`, `materializations`, `blocks`, `parts`, `rest`, `overlaps` | `chirp \| scopes \| where view = control` |
| `loops` | feedback loop through them (before a drawing or a select step it widens the parts instead: *Narrowing and widening*) | `loop`, `name`, `polarity`, `closes`, `drawn`, `parts`, `goals`, `systems`, `link` | `chirp \| loops` |
| `definition` | (one) the part as written in the model, as YAML; after `materialization NAME` or `goal NAME`, that one's own | `text` | `chirp \| materialization task \| definition` |
| `assumptions` | choice modelling made about a materialization or a block where the record could have read another way (docs/stories/21) | `about`, `of`, `part`, `says`, `reading`, `sure`, `by`, `state`, `value`, `link` | `chirp \| materialization task \| assumptions` |
| `attention` | thing that needs the owner's attention | `group`, `heading`, `level`, `word`, `what`, `about`, `link`, `says`, `stops at`, ... | `all \| attention` |
| `inbox` | Inbox entry about the parts selected (what it names, or a goal whose loop holds them); after `all`, the whole Inbox | `id`, `state`, `type`, `subject`, `from`, `age`, `fields`, `asked`, `title`, `verbs`, `root` | `chirp \| goal tasks-running-held \| inbox` |
| `assist` | (one, after `item` of an Inbox entry its person's role answers in `moving: {phase: assist}`) its AI candidate's help: its state, and once the person answered what it would have decided and whether they agreed; none for any other entry | `role`, `candidate`, `rung`, `phase`, `state`, `said`, `decision`, `why`, `agree`, `agreement` | `all \| item $item \| assist` |
| `questions` | (after `item` of such an entry) question its candidate proposes, shown at once, its link the Query page drafting it (a `# ... !!make` line) | `question`, `link`, `by` | `all \| item $item \| questions` |
| `costs` | block or daemon of the start system, with what it consumed | `name`, `kind`, `line`, `spend`, `cpu`, `memory`, `link` | `all \| costs` |

### Shape steps

| step | does | example |
|---|---|---|
| `where TEST` | keeps the rows that pass (before an expand step: the parts) | `where outcome = failed` |
| `show A, B, ...` | the columns (or readings) to keep, in this order | `show state, cluster` |
| `sort A, -B` | orders by A, then by B descending; empty values last; any reading or column the rows carry, shown or not | `sort -cost` |
| `first N` | the first N rows (at most 5000) | `first 20` |

After an expand step, `where` tests the rows' columns: `where outcome = failed`, `where state in (running, pending)`.
A column name may have spaces: `show items now, median stay`. A row's first column (its id, or its state) is always
kept. `sort` orders by any reading the rows carry, whether or not a `show` names it:
`chirp | where kind = stock | sort -level | show name | as table`.

### Aggregations: `count`, `sum`, ... `by`

An aggregation summarises the rows it is given (or a slice's parts): a row for each group of them, its columns the
groups, then the measures. It is a converting step, like `items`: it makes new rows.

| measure | is | its column |
|---|---|---|
| `count` | how many rows | `count` |
| `rate`, `rate per minute`, `rate per hour` | how many, over the bucket's length (the window's, with no `time`); per second unless it says | `rate` |
| `sum C`, `mean C`, `min C`, `max C`, `p50 C`, `p90 C` | of the column `C`'s numbers | `sum C`, `mean C` ... |

Several are joined by commas, then `by` and the groups: a column, or `time` (the rows' own time, in buckets of the
window's step, or `by time 5m`). Every bucket is there, a count of 0 where none fell.

```query
chirp | blocks | runs | count by time, outcome | as series
```

```query
all | blocks | runs | count, sum cost, p90 took by block | as table
```

```query
all | materialization task | events | rate per minute by time, kind | as series
```

```query
chirp | count by kind | as table
```

What it reads: after `items`, the item index itself (every item the `where` steps before it keep, never only the first
500); after `events` of a materialization, by `time` and `kind`, the materializations' count table (the events each kind of
event took); after `moved`, the transitions index. Otherwise the rows the step before read, each step bounded as it is;
when that step read fewer than it found, the answer says so ("counted over the 500 runs read of 1,204").

### `say`: a row of words

`say C = V, ...` makes one row from a slice (none when the slice holds no part), or re-says each row of rows. A value
is a word (a number when it reads as one), a quoted text, a variable, `count (Q)` (how many rows or parts Q answers),
or `(Q)` (the last column of Q's first row: `show` chooses it). In a quoted text, `{$system}` is a variable's value,
`{$system or every system}` with words for when it has none, and after rows `{title}` is a column of the row. Q begins
with a start (`all`, `$system`) or, with a step, reads the input slice: `count (stocks)` counts its stocks.

```query
all | say name = "{$system or every system}: its loops", level = 2 | as document
```

```query
chirp | say name = Diagrams, stocks = count (stocks), flows = count (flows) | as document
```

```query
ergostat | materialization ergostat.model-change | items | first 1 | say level = 4, what = "{title}", state = "{state}" | as document
```

### `has` and `lacks`: is a part there

`has P, Q` keeps the slice whole when it holds every part named, and nothing otherwise; `lacks P, Q` when it holds
none of them. `has (Q)` and `lacks (Q)` ask whether the query Q answers anything. A part the model does not have is
simply not there, never an error. With `say` after them, words said only when something is or is not in the model:

```query
(all; ergostat) | has block.fixer | lacks block.drafter | say says = "Modelling's drafting is off." | as document
```

### `as`: the shapes, and the panels that draw them

| `as` | what it is | a query | drawn by |
|---|---|---|---|
| `table` | rows and typed columns | `chirp \| where kind = goal \| show state \| as table` | Table, Stat tiles, Bars, Document; with a number: XY, Distribution, Heatmap; with a time: Time chart; with a lane, a start and an end: Spans; the Inbox's rows: Decisions |
| `series` | values over the window, a line each | `chirp \| where kind = stock \| as series` | Time chart, Bars, Stat tiles, Table, Distribution |
| `pivot` | a table grouped by its first columns | `all \| where kind = block \| show rung, name, runs in window \| as pivot` | Table, Stat tiles, Bars, Document, XY, Distribution, Heatmap |
| `distribution` | a histogram and a box of one number | `all \| where kind = block \| runs \| show took \| as distribution` | Distribution, Bars, Table, Stat tiles |
| `points` | pairs of numbers: X, Y | `chirp \| keep stock.tasks-running, stock.tasks-pending \| as points` | XY, Heatmap, Table, Stat tiles |
| `graph` | nodes and edges; `as graph nodes as schema` on materializations is the ERD, each box its kind's datasheet | `chirp \| materialization task \| moves \| as graph` | Graph, Table, Stat tiles, Heatmap |
| `dynamics` | the stock-and-flow diagram | `chirp \| as dynamics` | Diagram |
| `control` | the block diagram of control loops (`all`: every one; a goal: its row) | `chirp \| goal tasks-running-held \| as control` | Diagram |
| `process` | the process map of items moving through states | `chirp \| as process` | Diagram |
| `schema` | a materialization's definition: its states and fields | `chirp \| materialization task \| as schema` | Datasheet (its fields), Table, Document, Bars, Stat tiles |
| `datasheet` | one thing by its attributes, each by its type and size (`of fields`, `of readings`; `per item`: one per item) | `all \| item $item \| as datasheet` | Datasheet, Table |
| `log` | events, newest first | `all \| keep block.ecs-feed \| events \| as log` | Log, Transcript |
| `document` | one row's fields, or a definition's text | `all \| keep goal.tasks-running-held \| definition \| as document` | Document, Table, Stat tiles, Bars |
| `response` | a goal's frequency response | `chirp \| goal tasks-running-held \| as response` | Frequency |

**A kind of panel's name after `as`.** Where a kind of panel draws one shape plainly, `as` takes its name: the answer
is that shape, and the page chooses that kind to draw it.

| `as` | means | drawn by |
|---|---|---|
| `stat`, `bars`, `spans`, `decisions` | `as table` | Stat tiles, Bars, Spans, Decisions |
| `time-chart`, `candlestick` | `as series` | Time chart, Candlestick |
| `xy` | `as points` | XY |
| `frequency` | `as response` | Frequency |
| `transcript` | `as log` | Transcript |
| `datasheet` | `as table`, its columns' facts carried (S2's datasheet profile) | Datasheet |

```query
chirp | where kind = goal | show state | as stat
```

A kind that draws several shapes (`heatmap`, `diagram`) is not taken: write the shape, and choose the kind.

**`as datasheet`: one thing by its attributes** (2026-12-16, the Bible's C19). `as datasheet` draws the slice's focus
by its attributes, each laid out by its type and size: a head, its own words, a red "off" line only when a goal is off,
a grid of short values, maps with the same keys one table, long lists inline, its sections, its bookkeeping folded.
`of fields` (what it holds) or `of readings` (what is measured of it) says which attributes; `per item` draws one per
item. `of` and `per` follow only `as datasheet`.

```query
all | item $item | as datasheet
```

```query
$system | goal tasks-running-held | as datasheet
```

```query
$system | materialization task | as datasheet of fields
```

```query
$system | materialization task | items | first 5 | as datasheet per item fields 8
```

Readings of one field (mean uses, p90 uses, max uses) are one table of their statistics under that field's
description; a grouped reading (`count by rating`) is drawn as an aligned table.

**Words after `as`.** A rendering's choices are words after its shape, `as KIND WORD VALUE ...`: each a word and its
value, each said once, in any order. `as datasheet` takes `of fields` or `of readings` (what it lists), `per item` (one
a thing) and `fields N` (the fields drawn before "N more fields"); `as graph` takes `nodes as schema` (also `nodes as
datasheet`: each box its kind's datasheet). Any other shape takes none, and a word another shape takes is an error
naming it. What changes the data is a step before `as`, never a word after it: `| first 5 | as datasheet per item`,
`| show …`, `| sort …`. A panel's `draw:` sets the same options when the panel is saved; saying one in the query and in
`draw:` is a `check` error: "say it once, in the query or in draw:". The bracket after `as` (`as graph (nodes as
schema)`) is gone: it is an error that names the words (`ergostat check --migrate-queries` rewrites saved ones).

**`as schema`** answers a materialization's fields as rows (with `type word`, `held`, `fill` and `inferred` among their
columns) and is drawn by default as a datasheet of its fields: each field its name and its type's word ("inferred"
after it when not declared), its description, its values (the commonest, a range, or "each once"), and its fill ("192
of 794") only when not full; the key in the head ("12 items · key question"). A panel naming `kind: table` draws its
rows as a table.

**The ERD.** `as graph nodes as schema` on materializations (`all | materializations | associations | as graph nodes as schema`; it is also how `associations | as graph` is drawn by default) draws each box as its kind's datasheet, up
to 6 fields, "▸ N more fields" opening the rest over the graph; relation fields leave the box and become its edges,
each with its fan-out ("4 → 12", "3 each (2–4)"). The layers follow the relations' declared `precedence:`.

You may leave `as` out. Parts are drawn as `dynamics`, events as a `log`, a definition as a `document`, other rows as
a `table`.

Some shapes need certain rows:

- `dynamics`, `control`, `process` and `response` draw parts: they come before any expand step.
- `log` draws events: it needs an `events` step.
- `document` draws one row: narrow the rows to one first (`where name = ...`, `where id = ...`, `first 1`).
- `datasheet` draws one thing, the slice's focus (an item, a goal, a materialization, a part); more than one row is an
  error that suggests `per item`. `as datasheet per item` draws one per item, stacked (at most 20, then "and N more"),
  with no links between them.
- `distribution` spreads one number: `show` it.
- `points` pairs two numbers: two parts' readings, or two numbers of each row, `show`n X first.
- `series` of a materialization's `states` is a level a state over time (`show items`), or a stage (`show stage, items`).
- `series` of an aggregation by `time` is a line for each measure and each value of its other groups; of rows whose
  first shown column is a time, a line for each number column, at the rows' own times (`block $agent | sessions | show
  started, cost | as series`).

### Variables

A variable is `$` and a name. Its value comes from the page or the dashboard, never pasted into the text, so no value
can change what a query means.

| variable | its value | where it has one |
|---|---|---|
| `$system` | the system the page is on (empty at the top: the whole model) | every page |
| `$item` | an item's id (an Inbox entry's, on its page) | an item's page |
| `$agent` | a block | an agent's page |
| `$goal` | a goal's name | a goal's page |
| `$materialization` | a materialization's name | a materialization's page |
| `$session` | a session's id | a session's page |
| `$NAME` | a dashboard variable's value | a dashboard that declares `NAME` |

`$agent` holds a whole part, so write `keep $agent`, not `keep block.$agent`. When a dashboard variable is *all* (or
none is chosen), `where PROP = $NAME` filters nothing, so one query serves both.

### Following relations: `follow` and `with`

A materialization may declare **relations**: a field naming another item (a session's `task`). `follow` goes along one, from
each row to the item it names, and gives that item's rows; `with` keeps the rows and adds the related ones.

```query
ergostat | materialization session | items | where id = $session | follow task | show state, cluster | as table
```

A relation is followed from either side, by its name or its inverse's name: a session names its `task`, so a task
reaches its sessions by `sessions`.

```query
all | item $item | items | follow sessions | show state, model, turns, cost_usd | as table
```

`with` keeps the item and adds each relation's items, one hop each, with `via` (the relation they came by):

```query
all | item $item | items | with runs, sessions | as table
```

Then `events` merges their histories into one **work log**: a run is one row, a session one row.

```query
all | item $item | items | with runs, sessions | events | as log
```

`where via = runs` right after `events` keeps only what came by that relation.

### Events

`events` after blocks, items, runs or sessions gives their events. A `where` right after it is asked of the record
(`where type = aws.eventbridge`, `where unexplained`); `sort -time | first N` sets how many.

```query
all | keep block.ecs-feed | events | where type = aws.eventbridge | first 20 | as log
```

Events from blocks as a `series` are a count per step, one line a block:

```query
all | where kind = block and system = '' | events | as series
```

### `about`

`about ENTRY` keeps what an Inbox entry is about, and the loops of the goals among it. It is how the page answering
"why am I asked?" draws its loop. On an Inbox entry's page, `$item` is the entry.

```query
all | about $item | as control
```

### Perspectives: `since`, `happened`, `progress`, `forecast`, `focus on`

Four ways a person looks at a running system (the owner, 2026-12-05), each a step, asked on the Query page
(docs/stories/16 to 19). Their default dashboards in the nav bar (Since, Progress, Forecast, Focus) were removed by the
owner on 2026-12-06 ("i was asking to use these as guidance in developing the Query system"); their old addresses open
the Query page on the step's query (`/since`: `$system | since 1h | happened`). Every number they give is computed (ergostat's own),
from readings the language already reads: the levels `show level over the window` asks, the moment's goals, the item
index's moves.

**What happened since I last looked.** `since 15m` sets the window to the last fifteen minutes (`since` takes a
duration, or a moment: `since 2026-12-05T09:00`); `happened` makes a row a happening to the slice's parts: a goal that
went off or came back (`goal`), an alarm (`alarm`), items that `arrived`, `moved` and `finished` (a row each kind and
materialization, counted), a decision asked about a part (`decision`), runs that failed (`fault`, a row a block). Columns:
`part`, `about` (its words), `page` (its page), `time`, `kind`, `what`, `count`, `link`, `bad`. The rows come grouped
by part, each part's in time.

```query
chirp | since 15m | happened | as table
```

```query
chirp | since 15m | happened | sum count by time, kind | as series
```

**Progress.** `progress` makes a row a goal of the slice: `state`, `setpoint`, `now` and `then` (its value now and
at the window's start), `gap` and `gap then` (how far from its bound), `closed` and `share` (of the gap), `speed` (the
gap closing an hour: a straight line through it; negative, it opens), `in reach` (when it would close at that speed),
`toward` and `says` in words, and `finished` and `finished an hour`: the items of the materializations counting its stock
that finished in the window.

```query
chirp | progress | show goal, state, toward, speed, finished | as table
```

**Forecast.** `forecast` makes a row each stock and auxiliary of the slice (and what a goal kept holds): `level`,
`rate` (the net flow an hour: the slope of a straight line through the window's levels, least squares), `band` (two
standard errors of that slope), `ahead`, `ahead lo`, `ahead hi` (carried a window ahead), `goal`, `to goal` (when it
is back within its goal's bound at that rate), `to empty`, `says` in words, and `method`, the method said plainly. A
stock with fewer than three readings is not measurable yet, and says so.

```query
chirp | forecast | show level, rate, band, says | as table
```

**What matters.** `focus on (Q)` narrows to Q's parts and what matters around them (the table of select steps), the
parts ordered by why they are kept (`via`: `named`, `on its loops`, `feeds or drains it`, `a goal on it`), a goal that
is off first among its rank. It never adds a part the steps before left out. The other perspectives then read only
the focus:

```query
all | focus on (all | goals stuck, correcting) | as control
```

```query
chirp | focus on (chirp | materialization task) | forecast | show says | as table
```

### Comments and `!!make`

`#` starts a comment, to the end of the line. Line breaks are spaces, so a long query can take several lines:

```query
# the goals that are off, worst first
$system
  | where kind = goal and state != met
  | show urgency, state, how far, stuck at
  | sort -urgency
  | as table
```

A comment line that ends in `!!make` asks an AI agent to draft the query. Write what you want, end the line with
`!!make`, and Run:

```
# the AI blocks that cost most this week !!make
```

The drafter tries queries, keeps one only when it answers in a shape a kind draws, and puts it in the box under your
comment (without `!!make`), with that kind chosen. It needs AI on; with AI off it says so.

### Limits

A query is at most 4,000 characters and 40 steps. `first` is at most 5000, `within` at most 20. `items` reads at most
500 rows; a log at most 500 events a page.

## 3. A cookbook

Questions an owner asks of a system of items and the blocks that work them. Each names the kind of panel that draws
it. Swap `task` for your materialization and the names for yours.

**Which items are stuck, and why?**

```query
$system | materialization task | items | where state = running | show why, waiting, next | first 20 | as table
```

Table. `why` is `ergostat why`'s answer for each row (the first 20).

**Which goals are off, and where is each loop stuck?**

```query
all | where kind = goal and state != met | show state, how far, stuck at, root, who acts | as table
```

Table.

**Which parts are wired to nothing in the model?**

```query
all | where unwired | show name, kind, rung, state, last run | as table
```

Table, one row a part, its id a link to its page (a block's has its log and its chat). A part wired to nothing is
evidence about the model, what it does not explain (a program whose effects no stock, flow or loop captures): a
drawing of one alone says only that it is there unwired, so this list says it of them all at once (NOTES.md, *A lonely
block is not structure*). `blocks unwired` keeps the blocks alone; `blocks wired`, the others.

**What does one goal read, and how far off is it?**

```query
$system | goal tasks-running-held | show keeps, measured from, measured by, value, how far | as document
```

Document. `goal NAME` keeps its whole loop, and a document is one row: the goal's own.

**That goal's setpoint, measure and action over time.**

```query
$system | goal tasks-running-held | show r, y, u | as series
```

Time chart.

**A role's agreement over time, on its move down the ladder.** At the end of each step, the share of the last 50
compared where its candidate decided as it did (a move begins it afresh), read from the role's own `ladder.compared`;
none before anything was compared.

```query
all | where kind = block and name = triage | show agreement share | as series
```

Time chart.

**The open items of a materialization, by state, over time.**

```query
$system | materialization task | states | where not finished | show items | as series
```

Time chart (stacked: Options, style).

**The same by stage: waiting, working.**

```query
$system | materialization task | states | show stage, items | as series
```

Time chart.

**How long items stay in each state.**

```query
$system | materialization task | states | show items now, median stay, p90 stay, arrivals | as table
```

Bars, or Table.

**A histogram of how long items took.**

```query
$system | materialization task | items | where state = stopped | show took | as distribution
```

Distribution. `took` is from arrival to finishing; leave the `where` out to spread the open ones too (to now).

**The items that took longer than an hour.**

```query
$system | materialization task | items | where took > 1h | show state, took | sort -took | as table
```

Table.

**A histogram of how long runs took.**

```query
all | where kind = block | runs | show took | as distribution
```

Distribution.

**How many events items took, spread.**

```query
$system | materialization task | items | show events | as distribution
```

Distribution.

**Where items go: the moves between states.**

```query
$system | materialization task | moves | as graph
```

Graph.

**The process map: items moving through states.**

```query
$system | as process
```

Diagram.

**Which blocks failed in the window?**

```query
all | where kind = block | runs | where outcome = failed | show block, started, error, item | sort -started | as table
```

Table. Set the header's window to a day for "today".

**Which blocks stand out now, and why?**

```query
all | where kind = block | show exception, exception why | where exception | as table
```

Table.

**Who made this item what it is: a row per field, the block that set it, from which event and run, and why.**

```query
all | item $item | items | lineage | show field, value, set by, rung, event, run, when, why | as table
```

Table. `writers` instead: a row per block or collector, the fields each set.

**What depends on this item now, the stuck goals first.**

```query
all | item $item | items | readers | where now | show kind, name, why, state, stuck at | as table
```

Table, grouped by kind. `where kind = goal and state = stuck`: the stuck goals it is part of.

**What it touched: its relations, what caused it and what it caused, as a graph.**

```query
all | item $item | items | neighbours | as graph
```

Graph, the item in the middle. `as table` for the rows; `causes` or `caused` alone for one way.

**Where it is likely to go next, and how likely.**

```query
all | item $item | items | next | as table
```

Table; with `item $item | items | show expected done, expected by` for when it is expected done.

**What an agent made: the items its runs' events landed on, newest first, and how many of each materialization.**

```query
(all; ergostat) | where kind = block and name = $agent | made | where materialization != session | show title, materialization, state, events, last, run | as table
```

```query
(all; ergostat) | where kind = block and name = $agent | made | where materialization != session | show materialization, n | as pivot
```

Table; Bars for the count.

**The runs that touched one item.**

```query
all | item $item | items | follow runs | show state, first, last | as table
```

Table.

**An item's work log: its events, its runs and its sessions, merged.**

```query
all | item $item | items | with runs, sessions | events | as log
```

Log.

**An item's time in each state, against its peers.**

```query
all | item $item | items | compare | as table
```

Table, or Bars.

**An item's states as spans.**

```query
all | item $item | items | stays | as table
```

Spans over time.

**The sessions of a task.**

```query
all | item $item | items | follow sessions | show state, model, turns, cost_usd | as table
```

Table.

**A session's transcript.**

```query
all | sessions | where id = $session | events | as log
```

Transcript.

**Costs by block, in the window.**

```query
all | where kind = block | show cost in window, tokens in window, runs in window | sort -cost in window | as table
```

Table, or Bars.

**What a system's work consumed over time.**

```query
modelling | costs | as series
```

Time chart.

**The AI budget: spent against its cap.**

```query
modelling | budget ai-daily | show spent, cap | as table
```

Stat tiles.

**Events per source in the window.**

```query
all | where kind = block | show recorded | sort -recorded | as table
```

Bars. Over time: `all | where kind = block and system = '' | events | as series` (Time chart).

**What one source recorded, newest first.**

```query
all | keep block.ec2-feed | events | first 50 | as log
```

Log.

**The questions I asked, and which drafts I kept.**

```query
ergostat | materialization ergostat.question | items | show question, place, state, rung, drafts, regenerations, cost_usd, level | sort -last | as table
```

Table. Each question asked for a page (a Draft with AI question, an Investigate with AI click: modelling's
`pages: ask`) is an item of the built-in materialization `ergostat.question`: where it was asked (`place`: the page, or the
Inbox entry's kind), the rung that answered it last, its drafts and regenerations and what they cost, and whether you
kept the page (`state` kept, at `level`: item, one, every or new) or dropped it.

**Which rung's pages I keep, and which kinds of question need no AI any more.** In SQL (section 4), over the item
views (it answers no rows until a question has been asked):

```
SELECT p.value AS place, count(*) AS asked,
       sum(CASE WHEN r.value IN ('rule', 'program') THEN 1 ELSE 0 END) AS without_ai,
       sum(CASE WHEN l.state = 'kept' THEN 1 ELSE 0 END) AS kept,
       CASE WHEN sum(CASE WHEN r.value = 'rule' THEN 1 ELSE 0 END) = count(*) THEN 'retired: a rule answers it' ELSE '' END AS ladder
FROM item_fields p
JOIN item_fields r ON r.id = p.id AND r.field = 'rung'
JOIN item_list l ON l.id = p.id
WHERE p.materialization = 'ergostat.question' AND p.field = 'place'
GROUP BY p.value ORDER BY asked DESC
```

Table, a row a place a question was asked (a page, an Inbox entry's kind). A place where a rule answers every question
is retired: no AI, no program, nothing new to draft there (invariant 4: a success). With `pages: ask`, modelling's
readings say the same in one number each (`questions-without-ai`, `cost-per-question`, `regenerations-per-kept`,
`kept-share`), and its goal `pages-converge` keeps the regenerations a kept page took at 3 or fewer.

**Blocks by rung, and how much each ran.**

```query
all | where kind = block | show rung, name, runs in window | as pivot
```

Table.

**The decisions waiting for you.**

```query
all | inbox | where state = waiting | sort -age | as table
```

Decisions.

**The decisions about one goal's loop.**

```query
$system | goal tasks-running-held | inbox | as table
```

Decisions. `inbox` keeps the entries about what the steps before it selected: `$system | inbox` this system's,
`goal NAME | inbox` that goal's loop's (its goal, its stock, the blocks that fill its roles).

**What a materialization takes from the record.**

```query
$system | materialization task | kinds | as table
```

Table.

**A materialization's fields and what its items hold.**

```query
$system | materialization task | as schema
```

Datasheet (its fields); `kind: table` for its rows.

**Sensors that fail to read.**

```query
all | where kind = sensor | show health, failing, last read | where failing | as table
```

Table. No rows means every sensor reads.

**The feedback loops of a system.**

```query
$system | loops | as table
```

Table.

**A block as written in the model.**

```query
all | keep block.stopper | definition
```

Document.

**Runs started in each step, by how they ended.**

```query
$system | blocks | runs | count by time, outcome | as time-chart
```

Time chart, bars. Each block's newest runs, as the index keeps them.

**A materialization's events a minute, by the kind of event that took them.**

```query
$system | materialization task | events | rate per minute by time, kind | as series
```

Time chart, stacked bars. Read from the materialization's count table, never the events.

**Arrivals beside finishes, a step at a time.**

```query
$system | materialization task | moved | sum arrived, sum finished by time | as series
```

Time chart, bars.

**How many items are in each state now.**

```query
$system | materialization task | items | count by state | as bars
```

Bars. Every item counted, from the item index.

**The moments a change was written.**

```query
ergostat | materialization ergostat.model-change | moved | where to = accepted | show time, title | as table
```

Table; or a Time chart's marks (`marks: {query: ..., label: title}`).

**A page's head: its name and a count.**

```query
all | say name = Inbox, decisions waiting = count (ergostat | materialization ergostat.inbox | items | where state = waiting) | as document
```

Datasheet (`kind: datasheet`, `crumbs: address`).

## 4. The other three sources

The model query is the first choice: it knows your model's words and writes the other queries for you. Reach for
another source when the model query cannot say it, and say why in the panel's note.

### SQL

SQL over the items, read-only, in SQLite. Reach for it to join, group or count in a way no expand step does: a
count by a field, an exact median of anything.

`:system`, `:since` and `:until` are the page's (Unix seconds; `:step` too). Its views:

| view | columns |
|---|---|
| `item_list` | `id, materialization, state, first, last, entered, events, latest, arrived` |
| `item_fields` | `id, materialization, field, value` |
| `item_spans` | `id, materialization, state, entered, left, entry, reason` (write `"left"` quoted) |
| `transitions` | `id, materialization, at, from_state, to_state, event, type` |
| `item_numbers` | `id, materialization, field, at, value, delta` |
| `item_labels` | `id, materialization, label, value` |
| `item_state_groups` | `id, materialization, state_group` |
| `events` | `type, source, at, n` (events per type and source, a minute) |
| one per materialization, named for it (`-` as `_`) | `id, state, first, last, entered, events, arrived`, and its `show:` fields |

And the stages and forecast views (`item_stages`, `forecast_items`, ...), listed in docs/SPEC.md, *The SQL source*.
`median(x)` and `percentile(x, p)` are exact.

How many tasks each cluster holds, a count by a field, which no expand step makes:

```sql
select value as cluster, count(*) as n from item_fields
where materialization = 'task' and field = 'cluster' group by value order by n desc
```

Events per source in the window:

```sql
select source, sum(n) as n from events where at > :since group by source order by n desc
```

### PromQL

PromQL over the metrics ergostat keeps in VictoriaMetrics. Reach for it for a metric's own arithmetic: a rate, an
increase, a quantile of a histogram. `$window` is the header's window.

- Each sensor is a metric under its part's name, dashes as underscores: `tasks_running`.
- Each materialization has `MATERIALIZATION_items` (by `state`) and `MATERIALIZATION_transitions_total` (by `from` and `to`):
  `sum by (state) (task_items)`.
- ergostat's own: `ergostat_events_total` (by `source`), `ergostat_run_cost_usd` (by `block`),
  `ergostat_valve_position` (by `valve`), `ergostat_block_output` (by `block`).

```promql
sum by (source) (increase(ergostat_events_total[$window]))
```

```promql
sum by (block) (increase(ergostat_run_cost_usd[$window]))
```

`count by (__name__) ({__name__=~".+"})` lists every metric. docs/DASHBOARDS.md, section 6a, has more.

### The events language

An expression of each event on the record, newest first. Reach for it to find events by what they hold: a source, a
type, a value deep in their data, a word anywhere.

- Fields: `type`, `source`, `key` (the item it is about), `time`, `data` (`data.detail.eventName`).
- Operators: `==`, `!=`, `<`, `<=`, `>`, `>=`, `and`, `or`, `not`, `in`, `.startswith(TEXT)`,
  `glob(PATH, 'pattern*')`, `has(TEXT)` (text anywhere in the event), `unexplained()` (events no materialization takes).
  The index answers `==`, `!=`, `.startswith`, `glob`, `has` and `unexplained()` without reading the record; anything
  else is tested on the newest events.
- Plain words, with no operator, search for them as one phrase: `RDS DB Instance Event`. Words in double quotes are a
  phrase each: `aws "disk full"`.

```events
source == 'ecs-feed' and data.detail.eventName == 'StopTask'
```

```events
source in ['ec2-feed', 'ebs-feed'] and has('stopped')
```

Drawn as a log, the events source is what the Events page was. In a model query, the same is
`all | keep block.ecs-feed | events | where type = aws.eventbridge | as log`.

## 5. When it says no

Each message is said under the box, at the place it is about.

```query-fails
(all | inbox; all | blocks | runs) | as table
```

**"a group's members give one kind of thing: all slices, or rows of one kind"**. A group at the start is a union: of
slices, or of rows of one kind. To see different rows together, write `as (…)` on the Query page, or a dashboard.

```query-fails
chirp | where kind = stock | as document
```

**"as document draws one row (a part's fields, a definition); these are 8: narrow them first (| where name = '…')".**
A document is one row. Narrow to one: `| where name = tasks-running`, `| where id = ...`, or `| first 1`.

```query-fails
chirp | where kind = stock | as log
```

**"as log draws the record's events: expand to them first (| events)".** A log is events. Keep blocks, items or
sessions, then `| events`.

```query-fails
chirp | materialization task | items | as dynamics
```

**"as dynamics draws parts: it comes before the rows are expanded".** The diagrams (`dynamics`, `control`, `process`)
draw parts, not rows. Take the expand step out. The same answer only the Diagram draws: choose the Diagram kind.

```query-fails
chirp | materialization task | stays
```

**"stays follows items: materialization NAME | items | stays".** Each expand step follows certain rows. The message says
which; the box offers only the steps that fit.

```query-fails
chirp | where kind = stock | show nope | as table
```

**"nope is not a reading of these parts (level, unit)".** It lists what these parts carry. After `items`: "is not a
field of task's items (...)", with the fields.

```query-fails
chirp | where color = red | as table
```

**"color is not a property of a part (kind, name, in, ...)".** `where` on parts tests the properties in section 2, or
a reading.

```query-fails
chirp | keep stock.nope | as table
```

**"stock.nope is not a part of the model".** A part is `kind.name`; the box completes the names.

```query-fails
chirp | keep where kind = stock
```

**"keep names parts; a filter is its own step, where".** Write `chirp | where kind = stock`.

```query-fails
chirp | as blocks
```

**"as blocks is as control now: as names a data shape".** `as` names a shape, not a component or a view.

```query-fails
chirp | where kind = goal | show state | as heatmap
```

**"heatmap is a kind of panel that draws several shapes ...".** It names them: `as table`, `as points` or `as graph`,
then choose Heatmap. `as` takes a kind of panel's name only where it means one shape (`as stat` is
`as table`). Write the shape, then choose the kind.

```query-fails
chirp | materialization task | items | where events > soon
```

**"< > <= >= compare a number or a duration (5, 1.5, 30s, 5m, 2h, 1d), not 'soon'".** Write a number, or a number and
its unit: `where events > 5`, `where took > 1h`.

```query-fails
chirp | where kind = stock | where name > 3 | as table
```

**"name is not a number or a duration ...".** `<` and `>` compare numbers; text is compared with `=`, `!=`, `~`.

```query-fails
$nope | as table
```

**"$nope has no value here: the page has no word nope and the dashboard no variable nope".** The page gives
`$system` everywhere, and `$item`, `$agent`, `$goal`, `$materialization`, `$session` only on their own pages. On the
Query page, write the value itself.

```query-fails
all | keep block.$agent | as table
```

**"a part goes here, its kind and its name".** A variable is a whole value: `keep $agent`.

```query-fails
all | where kind = block | events | where type = aws.eventbridge | as series
```

**"as series counts each block's events whole: a where on them is not counted yet".** Count all of a block's events,
or draw the filtered ones as a `log`, or count them in SQL (`events` view) or PromQL.

```query-fails
chirp | materialization task | items | show cluster | as distribution
```

**"as distribution spreads a number, and these rows hold none".** `show` a number: `events`, a numeric field.

```query-fails
chirp | where kind = stock | as points
```

**"as points pairs two ...".** Points need exactly two: `keep` two parts, or `show` two numbers of each row.

**An answer with no rows** is not an error. The panel says why in its empty words: a goal that is met has no `steps`;
an item with no sessions has none.

**"No kind of panel draws this answer"** under the answer line: end the query with `| as` and a shape.

## 6. Language changelog

### Words after `as`, not a bracket (owner, 2026-12-16)

One way to choose a rendering in a query's text: `as KIND WORD VALUE ...` (`as graph nodes as schema`, `as datasheet
per item fields 8`). What changes the data is a step before `as`: `as datasheet (first 5)` is `| first 5 | as
datasheet`. The bracket after `as` is an error naming the words; `ergostat check --migrate-queries` rewrites saved
queries. A panel's `draw:` stays, for what a panel saves.

### The datasheet (docs/bible/proposals/record-shape.md; 2026-12-16, by the coordinator on the owner's instruction)

`as datasheet`, `as datasheet of fields`, `as datasheet of readings`, `as datasheet per item`; a shape's declared
options as words after it (`as datasheet fields 8`, `as graph nodes as schema`), an error after a shape that has none,
and a `check` error when `draw:` says the same option. `as schema` is drawn as a datasheet; `as graph nodes as schema`
is the ERD. `items | as table` with no `show` has the items' own fields as its columns (at most 40).

### ergostat's own, a system of its own (owner, 2026-12-16)

`all` and `$system` are your systems only: ergostat's own bookkeeping (its built-in materializations, modelling's and
upkeep's systems, their parts) is the system `ergostat`, asked alone with `ergostat | ...` and with yours by
`(all; ergostat)`. `drop internal` is kept, and changes nothing after `all`. A step naming one of ergostat's own parts
from `all` answers empty with a note. The steps that read runs as evidence (`runs`, `made`, `writers`, `lineage`,
`causes`, `caused`, the work log) and `all | events` read the record as before.

### Scopes (docs/proposals/model-shaped-pages.md; 2026-12-06)

`scopes` and `scope NAME`: the parts of each view (dynamics, control, process), each goal's loop, each materialization's
lifecycle and the truly separable parts, found by graph analysis and overlapping as the scope graph; a drawing's
answer says its `segments` and carries the `scope_graph`. A prototype ahead of the owner's approval of its words.

### One item explored (docs/stories/20; 2026-12-05)

`changes` and `through`, after one item (`item ID`, or its row): its changes field by field with where in the model
each was made, and the parts it passed through, its presence in each stock a span. A time step (`between`, `since`,
`during`) after or before `item ID` narrows the item's path, and these rows, to what it touched in the window;
`between $from and $to` with neither chosen narrows nothing. `through | as graph` draws the parts it touched.

### Perspectives (docs/stories/16 to 19; 2026-12-05)

- **`focus on (Q)`**, **`focus on A, B`**: a select step, narrowing: Q's parts and what matters around them, ranked,
  `via` saying why.
- **`happened`**, **`progress`**, **`forecast`**: converting steps from a slice (the perspectives above).
- **`since D`** takes a duration back from the window's end (`since 15m`) as well as a moment.

### Aggregates and the remaining gaps (docs/proposals/model-algebra.md, section 21; 2026-12-04)

- **Aggregations**: `count`, `rate`, `sum C`, `mean C`, `min C`, `max C`, `p50 C`, `p90 C`, joined by commas, then
  `by` columns and `time [D]`. Read from the item index after `items`, the materializations' count table after `events`,
  the transitions index after `moved`; otherwise over the rows read, a cut said.
- **`say`**: a row of words from a slice (none when it is empty), or each row re-said; values a word, a text with
  `{$var}`, `{$var or words}` and `{column}`, a variable, `count (Q)`, `(Q)`.
- **`has` and `lacks`**: the slice whole, or nothing, by whether parts are in it (or a query answers anything).
- **`moved`**: each move as a row, a materialization's in the window or items' whole history. `moves` is unchanged.
- **`as series`** draws an aggregation by `time`, and rows whose first shown column is a time.
- **A key inside a field** is a column after `items`: `show review.round`.
- **`id pattern`** is the id as routes write it, for a materialization keyed by its fields too (`task/*`); **`key fields`**
  is its key's fields as a list (none when each event's own item is its key), as a caption's key draws them.
- **Changed**: a union's `via` is a column only when the query names it (`show …, via`); a group at the start may be
  a union of rows of one kind (`(all | inbox ⏎ $slice | inbox)`); `$slice` has its value inside sub-queries and
  groups' members.

### The model algebra (docs/proposals/model-algebra.md, revision 4)

The model query becomes an algebra over one type, the **slice**: a set of the model's parts and the data they cover.
Every step before `as` narrows a slice (one exception, `with`, widens and says so), so steps can be reordered and
combined. The new words arrive with the engine that reads them; until it is installed, everything in sections 1 to 5
is the language, unchanged. `ergostat check` says when they have arrived: it starts naming the old spellings in notes.

**What changed.**

- **Plural nouns and words after them select parts.** `goals`, `blocks`, `stocks`, `flows`, `sensors`, `valves`,
  `controllers`, `auxiliaries`, `parameters`, `materializations`, `systems`, `budgets`, `daemons`; several joined by a
  comma (`stocks, flows`). Words after the noun test it, all of which must hold: a goal's state (`goals stuck`;
  `goals stuck, correcting` for either), a block's rung (`blocks ai failing`), `internal`, `inferred`, any yes-or-no
  reading (`failing`, `daemon`, `alarm`, `quiet`, `ran`, `drawn`), `unwired` and `wired` (`blocks unwired`: wired to
  nothing in the model), `not` before a word, and `in S` for "inside system S".
- **A singular and a name select a submodel and make it the focus.** `goal X` is X's control loop; `materialization P` is
  P and what counts or takes its items; `block B` (new) is B and the roles it fills; `system S` (new) is everything in
  S at any depth (today's `where in S`). Readings and one-row answers after a singular are its focus's:
  `goal $goal | show state | as document` reads the goal, not its loop's other parts.
- **`feedback` lists feedback loops**, and `loops through X` keeps the loops through X. Before a drawing, today's
  `loops` widened to every loop through what was kept; `loops through` narrows instead.
- **Steps that change their answer** (section 5.4 of the proposal): `first` and `sort` on parts keep a slice, so a
  drawing can follow them; `keep A` when A was narrowed away answers empty with a note, not an error; `costs` reads
  the blocks and daemons the slice covers; `events` on a slice reads its cover, so a goal's events include the events
  folded into its stock's items; `readers` takes up to 50 items; `as process` draws the materializations the slice covers.
- **New steps**, each in the proposal: groups of queries in brackets (a union), `in (…)` and `drop (…)` (sub-queries
  that narrow), time steps (`during`, `since`, `between`, `as of`), `unexplained`, `overlap` and `shared` (how
  coupled two systems are, from counts kept as events are folded), and the whole slice drawn when a query on the Query
  page ends with no `as`.

**What is deprecated.** Each old spelling is still read and answered the same; `ergostat check` names it in a note
(`deprecated-query`) with its rewrite, never an error.

| written today | written now | how long the old form is read |
|---|---|---|
| `where kind = goal` on parts | `goals` | for good (an alias) |
| `where kind in (stock, flow)` | `stocks, flows` | for good |
| `where kind = goal and state = stuck` | `goals stuck` | for good |
| `where kind = block and rung = ai and failing` | `blocks ai failing` | for good |
| `where kind = block and scope = $system` | `blocks in $system` | for good |
| `where kind = block and exception ~ 'behind*'` | `blocks` then `where exception ~ 'behind*'` | for good |
| `where kind = block and name = $agent` | `block $agent` | for good |
| `where kind = stock and name = tasks-pending` | `keep stock.tasks-pending` | for good |
| `goal $goal` then `where kind = goal` (before `show … as document`) | `goal $goal` (its focus) | for good |
| `where id = $row` | `keep $row` | for good |
| `where in tasks` | `system tasks` | for good |
| `drop where internal` | `drop internal` | for good |
| `drop where kind = flow` | `drop flows` | for good |
| `loops` (a listing, before `show` or `as table`) | `feedback` | one release; then `loops` is only `loops through` |
| `loops` before a drawing | `loops through …` | one release (no saved query does this) |

A `where` on rows (after `items`, `runs`, `events` and the other converting steps) is not deprecated: comparisons and
patterns stay a `where` (`where took > 1h`, `where name ~ 'tasks-*'`).

**The upgrade path for saved pages.** Nothing is rewritten unasked.

1. Run `ergostat check`. Each saved model query in an old spelling is a note with its new words; a query that no
   longer reads is an error at its line, as it always was.
2. Run `ergostat check --migrate-queries` to see every rewrite in your model's files (its dashboards), with the file,
   the line and the rules, as a dry run. `--json` gives the same for a script.
3. Run `ergostat check --migrate-queries --write` to write them. Each file is read back before it is kept; a value
   written over several lines, or one with a `#` comment, is listed for you to rewrite by hand. Nothing is written
   until the installed engine speaks the new words.
4. Some queries are left as written on purpose, and listed with why. The commonest: a singular before `as table` or a
   drawing, with nothing it hands its focus to (`where kind = goal and name = X`, then `as table`): written as
   `goal X`, it would answer X's whole control loop, nine parts, not the one row. Its `where kind = …` is read for good.

ergostat's own page designs and presets are switched to the new words in the release that installs the engine
(`ergostat check --migrate-queries --shipped` shows them: 159 queries, 162 panels).
