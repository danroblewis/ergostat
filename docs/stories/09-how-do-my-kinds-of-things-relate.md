# Story 9: how do my kinds of things relate

Status: **mockup** (2026-12-02), waiting for the owner's approval. Its questions for the owner are at the end. The
direction behind it is docs/proposals/associations.md.

Tests: none yet

**Who:** the owner, at work, with a model of several materializations (their own, drafted by modelling2, or both), wanting
to see the kinds of things ergostat knows about and how they are linked, before reading any one item.
**When:** they have added a feed, or modelling2 has drafted materializations, or they are about to set a goal or design a
page, and ask: what are my kinds of things, which names which, how many of each, and is that what I expected?
**In their words (2026-12-02):** "we should probably have a way to visualize our entity relationship model, with a
model query, and a UI".

**Done when:** a system's materializations are drawn as an entity-relationship diagram (a box per materialization: its name,
how many items, how many open, its key; a line per association: its role, its cardinality marked at each end, its
source, how many links; inferred ones dashed), with the same answer as a table under it; a box's click opens the
materialization's page, a line's click the items it links; scoped to the chosen system, its subsystems' materializations drawn
inside it; one model query answers both, reading the model and the item index, never the event record.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open the Diagrams page of a system | a box per kind of thing, each with how many there are and how many are open, and its key | What kinds of things does ergostat know about here? |
| 2 | look at the lines | which kinds name which, with the role in words and how many at each end (one, many, optional) | How do they relate? |
| 3 | read a line's words | where the link comes from (a field, events naming both, causation), whether it was declared or inferred, and how many links there are | Can I trust this link, and is it what I expected? |
| 4 | click a box, or a line | that materialization's page; the items that association links | Where do I go to look closer? |
| 5 | read the table under it | the same associations a row each, sortable | Which link is biggest, or empty, or not what it says? |

## What this asks of a model

For modelling agents (`ergostat help stories 9`). What the diagram reads, so a structural change keeps it possible
(docs/MODELLING-WELL.md section 3, *Declare the states* and *What caused what*; docs/proposals/associations.md):

- **A materialization per thing with its own identity and lifecycle**, and no other: a state is a field, a fact with an id
  and no life an event. A box on this diagram is an entity.
- **References as links, never copies.** A field naming another thing holds that thing's key as its materialization keys
  it (`thread: T-881`, not a URL), and is declared a relation (`relations: {incident: thread}`), so it is a line here.
  Never fold another thing's attributes into an item.
- **A role in words**: a relation's name is what the link means from its side (`incident`, `flowers`, `part_of`), and
  its `inverse:` the other side's, so the line reads both ways.
- **An event about several things names each by its own field** (`run.predicted {run, flower}`), not one combined
  string, so its links are found by their keys.
- **Each materialization says its key** (`key:`), drawn in its box.

## The model query

One step, after the materializations a select step leaves, and the two shapes it is drawn as:

```query
$system | where kind = materialization | associations | as graph
$system | where kind = materialization | associations | as table
```

**`associations`** (gap G1): a row per association among the materializations kept, either way once. An association
reaching a materialization outside them is kept, its far end a stub (as `connecting` marks a cut).

| column | says | from |
|---|---|---|
| `from`, `to` | the two materializations, `from` the one that declares it (or whose events name both first) | the model |
| `role`, `inverse` | its words from each end (`evaluates`, `evaluated by`) | the relation's name and `inverse:`, its `role:` |
| `cardinality` | `1:1`, `N:1`, `1:N` or `N:M` | `declared` if written, else counted |
| `from end`, `to end` | the multiplicity at each end: `1`, `0..1`, `1..*`, `0..*` (how many of that end one item of the other has) | counted from the links |
| `source` | `field run.experiment`, `event run.predicted`, `caused` | the relation's field, its `from:`, or causation |
| `declared` | `declared` or `inferred` (invariant 11) | the model, `# inferred` on a drafted one |
| `links` | how many links now | the item index |
| `from linked`, `to linked` | items at each end with at least one link, of all (`12 of 12`) | the item index |
| `most` | the most links one item has, at each end (`150 · 12`) | the item index |
| `system` | the system the declaring materialization is in | the model |
| `link` | the address of the items it links | written by ergostat |

**`as graph`** draws the materializations a node each (their readings: `name`, `objects`, `open`, `key`, `system`, and
`states`, empty for one with none) and each row an edge with its columns.

**What it reads:** the model (materializations, their keys, `relations:` with `inverse:`, `role:`, `cardinality:`,
`from:`); the item index's `links` (read as `item_links`), per relation one indexed count of links, of distinct items
at each end and of the most at each end, and, once kept as the fold goes (the proposal's step 3), those counts read
directly; links from events naming several items once the fold writes them (the proposal's step 4). Never the event
record. Until step 4, an event-to-object association is drawn only once modelling2 has drafted it, its links not yet counted.

## The mockup (1280 wide): the Iris experiment

`/iris/diagrams`, the Diagrams page of a system `iris`: `flower` (measured once, no states), `run` (started,
evaluating, finished) and `experiment` (planned, running, done). `run.predicted {run, flower, predicted}` names both a
run and a flower; `run.experiment` is a declared relation. The panels are under the page's *Materializations* table.

```
ergostat  System iris v   Overview  Diagrams  Query  Inbox  Goals  Agents                         [last 6h v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 MATERIALIZATIONS  (today's table)

 HOW THEY RELATE                                                                                              (A)
 3 kinds of thing, 2 associations, 1 inferred
 ┌─ iris ──────────────────────────────────────────────────────────────────────────────────────────┐
 │                                                                                                 │
 │   ┌──────────────────────┐            evaluates ▸                ┌──────────────────────┐       │
 │   │ run                  │ 0..*                             1..* │ flower               │       │
 │   │ 12 items, 1 open     │┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄│ 150 items, no states │      │
 │   │ key run              │  N:M · event run.predicted · 1,800    │ key flower           │       │
 │   └──────────┬───────────┘                                       └──────────────────────┘       │
 │         0..* │  part of ▸                                                                       │
 │              │  N:1 · field run.experiment · 12                                                 │
 │            1 │                                                                                  │
 │   ┌──────────┴───────────┐                                                                      │
 │   │ experiment           │                                                                      │
 │   │ 2 items, 1 open      │                                                                      │
 │   │ key experiment       │                                                                      │
 │   └──────────────────────┘                                                                      │
 └─────────────────────────────────────────────────────────────────────────────────────────────────┘

 from        role ▸      to           cardinality  ends          source                 links  linked     declared (B)
 run         evaluates   flower       N:M          0..* · 1..*   event run.predicted    1,800  12 · 150   inferred
 run         part of     experiment   N:1          0..* · 1      field run.experiment      12  12 · 2     declared
```

A multiplicity is written at the end it counts: a run evaluates `1..*` flowers (beside flower), a flower is evaluated
by `0..*` runs (beside run: some flowers no run has evaluated yet). A dashed line is inferred; a solid one declared.
`no states` says a materialization has no lifecycle (the proposal's section 2): an entity, never chained.

## The same, a team, its incidents and their chat threads

`/chat/diagrams`, story 8's model, with `incident` in a subsystem `chat/incidents` (drawn inside, as the
hierarchical views draw a subsystem). The team's `incident` field names the thread that put it in an incident;
`incident.opened` names a team and an incident; classify-team's runs are caused by messages and move teams.

```
 HOW THEY RELATE
 4 kinds of thing, 5 associations, 2 inferred
 ┌─ chat ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 │                                                                                       ┌─ incidents ────────────┐
 │ ┌───────────────────┐   0..* thread ▸ 1    ┌───────────────────┐ 0..* incident ▸ 0..1 │ ┌───────────────────┐ │
 │ │ message           │──────────────────────│ thread            │──────────────────────│ │ incident          │ │
 │ │ 48,210, no states │     N:1 · field      │ 1,904, 37 open    │     N:1 · field      │ │ 61, 2 open        │ │
 │ │ key id            │    message.thread    │ key thread        │   thread.incident    │ │ key incident      │ │
 │ └───────────────────┘        48,210        └───────────────────┘         212          │ └───────────────────┘ │
 │           ┆ 0..*                                     │ 0..1                           └───────────┆───────────┘
 │           ┆ caused ▸                                 │ ◂ incident                                 ┆ 0..*
 │           ┆ N:M · caused · 3,880                     │ N:1 · field                                ┆ named with ▸
 │           ┆                                          │ team.incident · 4                          ┆ N:M · event
 │           ┆                                          │ 0..*                                       ┆ incident.opened · 61
 │           ┆                                ┌───────────────────┐                                  ┆
 │           └┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄0..* │ team              │ 1..* ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┘
 │                                            │ 14, 1 in incident │
 │                                            │ key team          │
 │                                            └───────────────────┘
 └─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
```

Its table:

```
 from      role ▸        to         cardinality  ends          source                    links   linked          declared
 message   thread        thread     N:1          0..* · 1      field message.thread     48,210   48,210 · 1,904  declared
 thread    incident      incident   N:1          0..* · 0..1   field thread.incident       212   212 · 58        declared
 team      incident      thread     N:1          0..* · 0..1   field team.incident           4   4 · 4           declared
 incident  named with    team       N:M          0..* · 1..*   event incident.opened        61   61 · 9          inferred
 message   caused        team       N:M          0..* · 0..*   caused                    3,880   3,412 · 14      inferred
```

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| A title | panel `says:` | `["{#rows} associations"]` with the kinds' count from the graph's nodes | as written | `says` yes; a node count in `says`: **G4** |
| A diagram | C6 Graph | `$system \| where kind = materialization \| associations \| as graph` | `layout: right`; `node: {label: name, lines: ["{objects} items, {open} open", "key {key}"]}`; `edge: {text: ["{role} ▸", "{cardinality} · {source} · {links}"], ends: {from: from end, to: to end}, dashed: declared}`; `group: system`; `select`: none (a node its materialization's page, an edge its `link`) | **G1**; C6 options **G2**; an edge's click **G3** |
| B table | C1 Table, `sortable` | `$system \| where kind = materialization \| associations \| as table` | columns `from` (`link to materialization`), `role`, `to` (`link to materialization`), `cardinality`, `ends` (`text: "{from end} · {to end}"`), `source`, `links` (`number`), `linked` (`text: "{from linked} · {to linked}"`), `declared`; a row's click its `link` | G1; the rest yes |

No box needs SQL, PromQL or the events language. No new component or shape: the answer is S5 Graph drawn by C6,
and S2 rows drawn by C1. A new component is not proposed; the C6 options below are ordinary reviewed code.

## The gaps

**G1, `associations`** (after materializations), as the table above, and `as graph` of its rows. Read from the model and
the item index (per relation: `select count(*), count(distinct id), count(distinct target), max(n)` over `item_links`
by its indexes, a statement each), bounded by the links, never the record; said in the answer's notes when the links
of one association pass 1,000,000 and its counts are read from the kept counts instead (the proposal's step 3).

**G2, C6 options** (each a small change to components/StateGraph.tsx's drawing, declared for the editor in
spec/dashboards.py, with a browser smoke test):

- `node.lines`: a few lines of words under a node's label, each a `says:` template over the node's fields (today a
  node shows its label and one `value`);
- `edge.text`: an edge's words as templates over its fields, a line each (today `edge.label` is one field);
- `edge.ends`: `{from: FIELD, to: FIELD}`, words drawn at each end of an edge, beside the node they count (the
  multiplicities);
- `edge.dashed`: a field; an edge whose value is true, or the word `inferred`, drawn dashed (as discovery's findings);
- `group`: a field; nodes of the same value boxed together under its name, a subsystem's box inside its parent's;
- `edge.link`: a field holding an address an edge's click follows (today only a node is clicked).

**G3, an edge's address:** the items an association links: the `from` materialization's list with a column of each item's
links (`/iris/run?with=flowers`), or the Query page with `all | materialization run | items | with flowers | as table`
(question 4).

**G4, a node count in `says:`**: a graph answer's `says:` reads its nodes as rows (`{#nodes}`), or the caption's
count comes from a second query (`$system | where kind = materialization | as table`, `from`).

## Where it is placed

The Diagrams page of every system (`current`'s `diagrams`, so every design draws it), under its *Materializations* table:
the materializations of `$system` and of each system inside it, each subsystem a box (`group: system`). At the top level,
`all`, every system a box. The built-in materializations (`ergostat.run`, sessions) are left out (`drop where internal`):
every item a block takes is linked to a run, which would tie every box to one.

## What is reused

- The Diagrams page's *Materializations* table and its readings (`objects`, `open`, `key`, `states`, `system`).
- `relations:` with `inverse:`, the item index's `links` both ways (`item_links`), `follow` and `with` (story 4).
- C6 and its built options (`layout`, `node.label`, `edge.label`, `select`); C1 with `sortable`, `link`, `text`.
- modelling2's step 4 (`projinfer/joins.py`): its references, parents and overlap, drafted as associations.

## Questions for the owner

1. **How cardinality is drawn.** Numbers at the ends, as above (`0..*` beside run, `1..*` beside flower, UML's
   multiplicities), or crow's feet (a three-pronged foot for many, a bar for one, a ring for optional, as an ER
   diagram in Martin's notation)? Recommended: the numbers; they read in words and in a table alike.
2. **The query's spelling.** `$system | where kind = materialization | associations`, as written above, or a short select
   step, `$system | materializations | associations`? Recommended: no new step; `where kind = materialization` already says it.
3. **Where it lives.** Under the *Materializations* table on the Diagrams page (as above), or a fourth diagram view beside
   Dynamics, Blocks and Process (an *Entities* view in the same switch), or on the Overview? And a materialization's own
   page: its associations alone (`materialization $materialization | associations | as table`) under *In the model*?
   Recommended: the Diagrams page, and the materialization page's table.
4. **A line's click.** The `from` materialization's list with each item's links counted (a run, its 150 flowers), or the
   Query page with the query written (`all | materialization run | items | with flowers | as table`)? Recommended: the
   list, which already has a page.
5. **What a box says.** Items and open, as above, or the items in each state group (`12 · 1 running · 11 finished`), or
   a small bar of them? Recommended: items and open, in words; the states are on the materialization's page.
6. **Causation.** Draw `caused` lines (a message caused a team's state) here, or only links from fields and events
   naming both, leaving causation to story 8's panel? They are many and dense. Recommended: drawn only once inferred
   and written, dashed until then.
7. **Subsystems.** Each opened as a box inside its parent (as above), or folded to one box with its count, opened on
   a click, as `fold` does in Dynamics? Recommended: one level open, deeper ones folded.
