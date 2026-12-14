# Story 7: an item as a node

Status: **built** (2026-12-01). The direction (the four graphs, the page's seven parts in order, story 6's questions
answered as recommended) was proposed to the owner and accepted in one answer ("yes, and do those things"); the
mockup's six gaps are built (*What was built*, below) and the page is configuration: `current`'s `item` page (every
design's item page), seen on a copy of examples/aws-sim with AI off.

Tests: tests/test_item_as_node.py, tests/test_react_item_as_node.py

**Who:** the owner, at work, looking at one item of their own (a ticket, a task, a fault) rather than at the system as a
whole.
**When:** they open an item's page, from a list, a goal, the Inbox or another item, to learn what it is, where it has
been and is going, who made it what it is, who depends on it, and what it touched.
**In their words (2026-12-01):** "A lot of the UI is based on looking at the system as a whole ... Some things are
projection items and tracked as work items. For these items, I probably want to know what their intended lifecycle is,
where it currently is, where it has been, and where it is going. I would like to know where it participated in our
system, what things affected it, and I want to know this in more ways than reading an event history. If it's related
to other projections, I want to see the things it's related to. If it had an impact on other projections, I want to
see that too. I also want to know what it is, what's special about it, why it exists as a separate item, what it
represents, why I care about it, and part of why I care about it is why other blocks and agents care about it. If it's
read by any other agents or blocks, that's a good sign they care about it. If other agents or blocks emit events for
this item, which are they? They contribute to the definition of this item, they define the item, what are they? Why do
they do it? What do they contribute to? What fields are created or modified by which blocks? This is good information
for me, and it can be used in a lot of places. It should probably be part of the model query system."

**Done when:** an item's page reads top to bottom as what it is, its life (where it has been, is and is likely to go,
with when it is expected done), who shapes it (a row per field: which block set it, from which event, when, why), who
depends on it (what counts it now, the goals on those and their state, the loops), its neighbours (related items, what
caused it, what it caused), its timeline and its work log; each a panel of the Design Bible over a model query that
reads the item index and the record's indexes, never the record whole. The same steps answer anywhere a query is
written (`ergostat help stories 7`, the Query page).

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open an item | its name, its representative fields, what its kind of thing is for, and what is unusual about it among its peers | What is it, and why does it exist? |
| 2 | read on | its materialization's lifecycle with its own path in ink, where it is now ringed, and the likely next states with their chances and when it is expected done | Where has it been, and where is it going? |
| 3 | read on | a row per field: its value, the block (and rung) that set it, from which event and run, when, and why that block does it; a line per writer | Who made it what it is, and why? |
| 4 | read on | what counts it now (stocks, flows, blocks that take it), the goals on those with their state and where a stuck one stops, the loops, the dashboards that ask of it | Who depends on it, and why do I care? |
| 5 | read on | its neighbours: the items it is related to, what caused its events (upstream) and what its events caused (downstream), each a link with its state | What did it touch, and what touched it? |
| 6 | read on | its timeline: its states, its related items' states, its writers when each acted, the goals with bad events marked | When did each thing happen, side by side? |
| 7 | read on | its work log (story 4) | What was done on it, event by event? |

## The four graphs

An item is a node in four graphs, and each is a model query step (*What this asks of a model*, below, and
docs/QUERYING.md):

1. **Its lifecycle**: its materialization's declared states and every move its items are known to make (all time, the item
   index's `steps`), its own path through them (story 5's G1), and the forecast from where it is: the likely next
   states, each with its share of the moves out of its state (`next`), and when it is expected done (the forecast's p50
   and p90, built).
2. **Its makers**: the blocks and collectors whose events fold into it (`writers`), and, per field, which of them set it
   last, from which event type and run, when and why: that block's description and the goal it serves (`lineage`),
   beside the materialization's declared lineage (the kinds of event that write the field, as written).
3. **Its dependents**: the parts of the model that count it now, narrowed from its materialization's (`counted`) to this
   item by its state and fields: the stocks and auxiliaries whose sensor counts it in its state now, the flows that
   counted its moves, the blocks that take it now or took it, the goals on those with their state (and where a stuck
   one stops), the loops through them, and the owner's dashboards that ask of its materialization (`readers`).
4. **Its neighbours**: its `relations:` both ways (built: `relations`), what caused its events upstream (`causes`: the
   events its events name as `causedby`, through runs and events about no item, four steps at most) and what its
   events caused downstream on other items (`caused`), and the three together as one small graph (`neighbours`).

"What it is, why it exists, why I care" falls out of them: what it is from its materialization's key and its representative
fields (story 6: its `show:`, inferred when none), what is special about it from `placed` and `compare` (built), why
you care from 3, and who defines it from 2.

**Prior art.** Object-centric process mining (W. M. P. van der Aalst, *Object-Centric Process Mining: Dealing with
Divergence and Convergence in Event Data*, 2019; the OCEL 2.0 standard, 2023): an event relates to several objects,
and an object's lifecycle, its object-to-object relations and the events that touched it are read together, not one
case's trace alone; graphs 1 and 4 are its lifecycle and object graph. Data lineage (the W3C PROV model, 2013, *entity*,
*activity*, *agent*, `wasGeneratedBy`, `wasAttributedTo`, `wasDerivedFrom`; OpenLineage's column-level lineage): which
activity, by which agent, produced each attribute; graph 2 is PROV's attribution read per field, and `causes` /
`caused` are `wasInformedBy` both ways through the record's `causedby`.

## What this asks of a model

For modelling agents (`ergostat help stories 7`). What the four graphs read, so a structural change keeps them
possible:

- **Each event says who recorded it** (`source`: the block or collector), **and a block's run's events name the run**
  (`causedby` its run's start; an event line from the run, or `$ERGOSTAT_CMD event --add` during it), so `writers` and
  `lineage` name the block, its rung and its run (docs/MODELLING-WELL.md section 3, *What caused what*).
- **Every block says why it acts**: a `description:` in one line, and the goal it serves (`goal:`), so a writer's and
  a field's *why* is the block's own words (docs/MODELLING-WELL.md section 2).
- **The materialization's states declared in order, every move handled** (docs/MODELLING-WELL.md section 3, *Declare the
  states*), so the lifecycle and the likely next states are read from its own moves.
- **The sensors that count it say its states and fields** (`sensor: {materialization: P, state: S, where: {...}}`), so
  `readers` can tell which count this item now.
- **Its related items related** (`relations:`), as stories 4 and 5 ask; its representative fields `show:` (story 6).

## The mockup (1280 wide): a ticket's page

`/item/ticket/10204` on a copy of examples/aws-sim with a `ticket` materialization folding the helpdesk's webhooks and the
router's decision (route-ticket). One page, configuration only: `current`'s `item` page (every design's item page: v1 to
v5 draw it). Story 4's work log and story 5's timeline and stuck goals are kept, moved into the order below.

```
ergostat  System chirp v   Overview  Diagrams  Query  Inbox  Goals  Agents                       [last 6h v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 chirp / ticket / 10204                                                                              Up to ticket
 ticket  Question about inviting teammates                                                                     (1a)
 state open, entered 2h ago · first 2h ago · latest ticket.routed, 2h ago · runs 1
 subject  Question about inviting teammates · priority normal · queue support · requester user/70070          (1b)
 a helpdesk ticket, from its webhooks and the router's decision (its materialization's description)                (1c)
 stands out: priority high (top 5% of its peers) · open 2h 10m (p90 1h 40m)                                   (1d)

 ITS LIFE                                                                                                       (2)
 ┌──────────────────────────────────────────────────────────────────────┐ ┌──────────────────────────────────────┐
 │ new ━━▶ (open) ┄┄▶ pending ┄┄▶ solved ┄┄▶ closed                     │ │ Likely next                    (2b)  │
 │ its path in ink, where it is ringed, the rest faint                  │ │ pending   62%   41 moves             │
 └──────────────────────────────────────────────────────────────────────┘ │ solved    30%   20 moves   finished  │
                                                                          │ closed     8%    5 moves   finished  │
                                                                          │ expected done 16:40 (90% by 19:10)   │
                                                                          └──────────────────────────────────────┘
 WHO SHAPES IT                                                                                                  (3)
 field      value                      set by                    from event       run          when    why
 subject    Question about inviting…   helpdesk-feed  program    helpdesk.webhook  —           2h ago  a simulated helpdesk …
 priority   normal                     helpdesk-feed  program    helpdesk.webhook  —           2h ago  …
 queue      support                    route-ticket   ai         ticket.routed    run 6d33cd   2h ago  routes each new …
 status     open                       helpdesk-feed  program    helpdesk.webhook  —           1h ago  …
 (declared beside each: the kinds of event that write it, as written: routed: queue ← data.queue)
 Its writers: helpdesk-feed (program) 3 events, 4 fields · route-ticket (ai) 1 event, queue                    (3b)

 WHO DEPENDS ON IT                                                                                              (4)
 kind   part                 why it is there                                         now
 stock  unsolved-tickets     counts its items in new, open or pending: counts it now
 block  answer-tickets       takes every ticket in open: takes it now
 flow   tickets-routed       counted its move into routed, 2h ago
 goal   unsolved-held        keeps unsolved-tickets ≤ 20, on stock unsolved-tickets   stuck · stuck at answer-tickets: never ran
 loop   B1                   a balancing feedback loop through unsolved-tickets, answer-tickets
 page   support-desk         a dashboard that asks of ticket
 [Goal: unsolved-held  (story 5's chart, a copy per goal above, its value against its setpoint over the item's life)]

 ITS NEIGHBOURS                                                                                                 (5)
 ┌─────────────────────────────────────────────┐  way         how                        item                 state
 │   user/70070 ── requester ──┐               │  related     requester                  user/70070  Ada L.   active
 │   run 6d33cd ── caused ──▶ [ticket/10204]   │  upstream    caused ticket.routed       run of route-ticket  ran
 │   helpdesk-feed's webhook ──▶ run 6d33cd    │  upstream    helpdesk.webhook (no item) helpdesk-feed        —
 │                    └── caused ──▶ user/…    │  downstream  its status caused …        …
 └─────────────────────────────────────────────┘
 ITS TIMELINE  (story 5's: its states and its related items', a lane each; its writers' acts below on the same axis) (6)
 ITS WORK LOG  (story 4's, unchanged)                                                                           (7)
 ▸ More about it   (how it compares · its fields among its peers' · its numbers · its other fields)
```

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| 1a head | C8 Document | today's (`item $item \| items \| show id, materialization, name, state, ...`) | as today | yes |
| 1b its representative fields | C8 Document, `format: fields`, `layout: row`, `quiet` | `all \| item $item \| items \| show its fields \| as document` | | `its fields` yes; inferred when no `show:`: story 6's **G1** |
| 1c what its kind is for | C8 Document, `quiet` | `all \| where kind = materialization and name = $kind \| show description \| as document` (`$kind`: the address's) | `format: fields`, the field untitled | yes |
| 1d stands out | C1 Table, `quiet`, `size: s` | `all \| item $item \| items \| placed \| first 3 \| as table` | columns field, placed | yes (`placed`) |
| 2 its life | C11 Process map | `all \| item $item \| as process` | as today (story 5) | yes |
| 2b likely next | C1 Table, `says:` | `all \| item $item \| items \| next \| as table`; says from `item $item \| items \| show expected done, expected by` | columns state, share (`format: percent`), moves, finished | **gap 1**: `next` |
| 3 who shapes it | C1 Table | `all \| item $item \| items \| lineage \| as table` | columns field, value, set by (`link to agent`), rung, event, run (`link to item`), when (`ago`), why; `declared` as the cell's aside | **gap 2**: `lineage` |
| 3b its writers | C1 Table, `quiet` | `all \| item $item \| items \| writers \| as table` | columns writer (`link to agent`), rung, types, events, fields, last (`ago`), why | **gap 3**: `writers` |
| 4 who depends on it | C1 Table, grouped by kind | `all \| item $item \| items \| readers \| as table` | as the materialization page's *In the model* (`group: [kind]`), with `now` and `stuck at` | **gap 4**: `readers` |
| 4, part of a stuck goal | C8 Document, `quiet`, `repeat: row` | `all \| item $item \| items \| readers \| where kind = goal and state = stuck \| show name, stuck at \| as table` | as today's | gap 4 (narrows story 5's) |
| 4, goal charts | C3 Time chart, repeated | as today, repeated by `all \| item $item \| items \| readers \| where kind = goal \| show name, state` | as today | gap 4 |
| 5 neighbours graph | C6 Graph | `all \| item $item \| items \| neighbours \| as graph` | `layout: right` | **gap 5**: `neighbours`, and `as graph` of its rows |
| 5 neighbours table | C1 Table | `all \| item $item \| items \| neighbours \| as table` | columns way, how, item (`link to item`, `{name}`), state | gap 5 (`causes`, `caused`: **gap 6**) |
| 6 timeline | C5 Spans (today's) and a second C5 Spans, `axis: share` | today's `with relations \| spans`; `all \| item $item \| items \| writers \| as table` (lane writer, start first, end last) | `lane: {column: writer}` | gap 3 |
| 7 work log | C7 Log | as today | as today | yes |
| ▸ More about it | row, `collapsed` | compare, placed, numbers, relations, its other fields | story 6's **G5** for the other fields | G5 |

No box needs SQL, PromQL or the events language; no new component or shape. `as graph` of item rows (gap 5) is an
answer of the existing graph shape (S5) from rows, an ordinary change of the model query.

## The gaps

Each is a model query step, documented in docs/QUERYING.md and the model-query proposal, tested, read from the item
index and the record's indexes (by an item's key, an event's id, `causedby`), bounded, and never a scan.

1. **`next`** (after one item): a row per state its items are known to move to from the state it is in, all time (the
   item index's `steps`: one row per move kind, kept as moves fold), its share of those moves, how many, whether that
   state finishes; none for an item in a finished state. One indexed read of its materialization's steps.
2. **`lineage`** (after one item): a row per field it holds (and per declared field it does not yet): its value now;
   the event that last set it, its type, its materialization's kind of event, its `source` as the writer (a block or
   collector, its rung), its run (the event's `causedby` when that is a run's start, as `made` reads it), when, how many
   times it changed; why (the writer's description and goal); and `declared`, the kinds of event of its materialization that
   write it as written. From the item's own fold with its history (as its work log reads it: its events by its key,
   kept until something new of it is recorded), never the record.
3. **`writers`** (after one item, or a materialization): a row per block or collector whose events fold into it: its rung,
   its kind (collector, block, ergostat, a person), the event types, how many events, the fields it set, first and
   last, why. After an item, from its fold (as 2); after a materialization, from the item index's moves in the window by the
   source that made each (one indexed count per state, as a flow's rate by source is read), beside the blocks the model
   declares to take or emit into it.
4. **`readers`** (after one item; after a materialization it is today's `counted`): its materialization's `counted`, narrowed to
   this item: a stock's or auxiliary's sensor counting its state now with its fields holding the sensor's `where`; a
   flow that counted a move it made (when); a block that takes it now (its `at` state, its `where`), or took it (its
   runs, the item index's `run_links`); the goals on those, each with its state and where a stuck one stops; the
   loops through them; the owner's dashboards whose queries name its materialization. `now` says which count it now. From
   the model and the item's own row (its state and fields), never the record.
5. **`neighbours`** and **`as graph` of its rows** (after one item): its relations both ways (`relations`, built),
   `causes` and `caused` as one table (`way`: related, upstream, downstream), at most 50 rows; `as graph` draws the
   item in the middle and each neighbour a node with its state, an edge its relation or `caused`.
6. **`causes`** and **`caused`** (after one item): upstream, for each of its newest 200 events, the event it names as
   `causedby` (the record's id index), and on through a run's start and events about no item, up to four steps (as
   `made` follows); a row per item reached (a run is an item: `ergostat.run/BLOCK/ID`) and per event about no item at
   the end of the chain (a collector's webhook: its source and type), with how many of its events it caused.
   Downstream, the events each of its events caused (`causedby`, the record's index), through runs and events about no
   item, four steps, on other items; 2,000 lookups at most, said when cut.

The two rough edges of the item page found while writing this are fixed with it: a goal chart whose axis read
another series than its words (*now 19* against an axis to 122), and an open loop's stuck goal with no *stuck at*.

## Story 6, built with it

Story 6's list page and its gaps G1 to G5 are built here, since the item's head (1b) is shared. Its three questions
are answered as recommended (the owner, 2026-12-01): a materialization's representative fields are its `show:` (no new
key), inferred when it has none; a list filtered to an unfinished state is the oldest still open first, else the newest
first; the *About* row is folded only when the address chooses a state.

## What is reused

- Story 5's process map with the item's path (`item I | as process`), its timeline (`with relations | spans`), its goal
  charts and the stuck goals line (narrowed by `readers`).
- Story 4's work log, `with`, `follow`, `run_links`; `made`'s walk of `causedby` (four steps, bounded lookups).
- `counted` and the model's footprint of a materialization (spec/footprint.py), `relations`, `placed`, `compare`.
- The forecast's `expected done` and `expected by` (built).

## What was built

- Gaps 1 to 6: the model query's `next`, `lineage`, `writers`, `readers`, `causes`, `caused` and `neighbours`, and `as
  graph` of an item's neighbours (ergostat/modelquery/node.py; docs/QUERYING.md, *An item as a node*). `lineage` also
  answers `declared by`, its kinds of event alone, the table's short words for `declared`.
- The page, in the mockup's order, its sections dashboard rows (*Its life*, *Who shapes it*, *Who depends on it*, *Its
  neighbours*, *Over time*), the work log after them and *More about it* folded last. *Part of a stuck goal* and the
  goal charts read `readers`: only the goals on what counts the item now (a running task no longer draws the chart of
  a goal on its provisioning stock).
- An item's `purpose` (its materialization's description), a computed column of `items`, for 1c.
- The two rough edges: a goal chart ranged to the item's life (`range: {query: life}`) took its scale from the
  window's readings before that life too, so its axis read up to 122 while the goal said now 19; it now scales to the
  values inside its span (C3). An open loop's stuck goal said no *stuck at*: the model query's `stuck at` now says the
  goal page's words, "nothing acts for it".
- Measured on a record of 1,183,500 events (200,000 tickets): each step 5 to 23 ms on a typical item and 29 to 48 ms on
  one of 3,000 events, as on one of 121,500 events: what a step costs does not grow with the record. A materialization's
  `writers` 62 ms, `readers` 3 ms.

Screenshots at 1280 wide, light and dark: `story7-item-light.png`, `story7-item-dark.png` (a ticket routed by
route-ticket on a copy of examples/aws-sim with a `ticket`, `user` and `organization` materialization added). Differences from
the mockup: the head is today's (its id, then its name under it); the neighbours table's item column is cut short at
1280 beside the graph; the writers' lanes draw a writer whose events all fell in one second as a tick.
