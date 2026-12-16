# The items are the value: drill down, what and why

Working notes, 2026-12-15, from a conversation with the owner after the overnight research systems
([research-as-control.md](research-as-control.md)). Status: **proposal; the owner said "do it, then implement it"**.
The new step, component option and page behaviours below are the additions it asks for (Design Bible §4.4: written
up, reviewed by someone else, decided by the owner).

## What the owner said

> "The thing I care most about are the items. I care that the items are managed well by the factory system, but my
> value is in the items. The view of the items is supposed to be the stocks-and-flows diagram, but that only shows
> quantities and flows. The items themselves also have relationships to one another; they are a relational database,
> or at least they're supposed to be. Then I want some way to explore, learn, filter, query the relationships."

> "From one perspective we care about the process an item goes through, from another about the fields of the items.
> I don't see a view yet that is primarily about the fields, or field relationships across multiple items."

> "OLAP is nice because it has the drill-down. Imagine OLAP mixed with a process system: you want to know why process
> ABC123 was stuck; you drill down to it, find which valves and actuators worked on it, a time chart of when it was
> worked on and by whom, an animated timeline of the diagram showing when it was in what process, when and why it was
> stuck, its state evolving, when it got certain fields, why certain decisions were made. You can also see what it is
> now and its relations, and a clear difference between the why and the what."

No inbox, no outbox: a data resource at rest that ergostat keeps, and the owner explores.

## Three moves, one meeting point

| Move | Along | Example (arxiv-research) |
|---|---|---|
| **Drill** (OLAP) | aggregates, down and up | all questions → contested ones → `dropout-llm` |
| **Relate** | relations, sideways | `dropout-llm` → its cells → paper 2505.24788 → every question that paper decided |
| **Trace** (process) | time, in one item's life | `dropout-llm`: asked, each lead searched, each paper rated, when it stalled and why, when it settled |

Drill-down ends at a row, and a row is an item; from the item, relations go sideways and the process goes back in
time. The reference is **object-centric process mining** (van der Aalst; object-centric event logs, OCEL): an event
concerns several objects of several types, objects relate, and you analyse both the aggregates and one object's path.
That is ergostat's record: an event folds into several materializations; items relate (`relations:`).

## What and why

- **What** is an item's fields and relations at a moment (now by default; any past moment with the page's `at=`,
  which every query already honours).
- **Why** is, for each field value, the event that set it, the run and block (and so the valve and agent) that made
  that event, and the decision behind it (a lead's value when it was chosen; a block that would not take the item, and
  why). `lineage` already answers the first half per field (`set by`, `run`, `when`, `why`); `why` answers why it
  waits, but only for the first block that could take it.

## What ergostat already has (inventory, 2026-12-15)

- Item page (current.json `pages.item`): head, life strip (drag sets `$from`/`$to`), parts it went through, what
  changed (a lane per field), record, `where`/`next`/`why`, `fields`, `lineage`, `writers`, `readers`, the goals it
  counts in, `related` (relations both ways), work log, numbers.
- Steps: `lineage`, `writers`, `readers`, `made`, `causes`, `caused`, `neighbours` (built, not on the page),
  `changes`, `through`, `spans`, `relations`, `associations`, `follow`, `with REL`.
- Fields: `as schema` (S9: each field's type, `distinct`, `empty`, `spread`), `as pivot` (S3), `as points` (S12),
  `as distribution`, a table's `format: histogram`; `count|sum ... by COL`.
- Relations: `relations:` with inverse, cardinality, `from:` + `facts:` (an association with its own facts); SQL
  `item_links`, `association_counts`; the associations diagram.
- Time: the Moment slider (`at=`) moves every page to a past moment.

## What is missing (after review, 2026-12-15)

An independent review checked each gap against the code and ran the mockups' queries against a fixture; its
corrections are folded in here.

| # | Gap | The change |
|---|---|---|
| G1 | The research examples declare **no relations**; arxiv-research has no `paper` entity (a cell's `paper` is a bare id, `doc` is one paper per question) | model: a `paper` materialization keyed by the arXiv id, and `relations:` everywhere, each `precedence: false` (else `why` may read them as waits) |
| G2 | A fields view of a materialization | **mostly built**: the materialization page already has the schema profile (`$slice \| as schema`: type, values, distinct, nulls, spread), `items` narrowed by `$state`, the states graph that sets `state` on a click. Add one panel: `$slice \| items \| show A, B \| as points` (C13) |
| G3 | Facets: a click on one field narrows every panel | **built for a declared variable** (`on: {click: {set, from}}`, B2). Missing: narrowing by *any* field. Change: `where` may name its column from a variable, as `show $with` already does; then a click on a schema row's histogram is a C1 option |
| G4 | A related item's field as a column | model-query extension, to-one relations only: `show paper.published` follows a declared relation (a relation wins over a map-field path; to-many is an error pointing to `with`/`follow`). Today it silently returns nulls: make that an error first |
| G5 | Why it is not taken, per block | engine: `why/blocks.py` already works out every block's reason and keeps the first (`got[0]`); return all, and a row for a block that would take it now. Exposed as a new expand step, `blocking` (one row per block: block, agent, rung, why not), since `why` is already a column |
| G6 | Who worked on it, when | `runs` follows items through `run_links` (today it gives the slice's blocks' runs, or refuses after `items`); then C5 spans with `lane: block`, the agent's rung shown (invariant 4) |
| G7 | Its life replayed | not a play button in the page chrome (outside the panel system): Bible B4's `$at` on the item's life strip (C5): click a span to set the moment, step forward and back through the item's events. Note: `why` declines at a past moment, so a replay shows what it was, not why it waited then |
| G8 | Why beside what | the `lineage` panel (field, value, set by, rung, run, when, why) placed beside the head; no hover |
| G9 | Export | dropped from this proposal (a new endpoint is a stop, Bible §4.2); the item index is already SQLite. Decide separately: a CSV option on C1 or a CLI `--csv` |

Corrections to the inventory: `at=` is honoured by every query **except `why`** (rows.py); the item page's Related
panel uses `associations`; `follow runs` / `with runs` already reach an item's runs, without a `block` lane column.

## The user story

**Who:** the owner, coming to a research dataset (questions, papers, cells) or the teams dataset, on their own time.
**I do / I expect / it answers:**

| # | I do | I expect to see | The question |
|---|---|---|---|
| 1 | open the questions materialization | every field profiled (full, distinct, spread), the verdicts as bars, margin against leads used as points, the rows | What is in this dataset? |
| 2 | click "contested" in the verdict bars | every other panel narrows to the contested questions | What is true of the contested ones? |
| 3 | click `dropout-llm` | its page: what it is now (leader, margin, verdict) with what set each field on hover | What is it, and why? |
| 4 | look at "who worked on it" | a lane per block (search, screen, reader, checker), each run a bar | Who touched it, when? |
| 5 | press play | the moment steps through its life; its fields and the diagram follow | How did it get here? |
| 6 | open its cells, show each cell's paper's date | cells with their paper's published date | Does the evidence's age matter? |
| 7 | it is stuck | each block that could take it and why each won't | Why is it stuck? |

## Text mockup: the materialization page, *Dataset* row (G2, G3)

```
┌ Dataset: question ──────────────────────────────────────────────────────────────────────┐
│ [table, C1] the fields profiled                                                          │
│   query: $slice | as schema   (built)                                    │
│   field | type | full | distinct | spread (histogram cell)                               │
├───────────────────────────────┬──────────────────────────────────────────────────────────┤
│ [bars, C4] by state (click →  │ [xy, C13] two numbers, one dot an item (NEW panel)       │
│  $state)                      │  query: $slice | items | where state = $state            │
│  query: $slice | items |      │   | show margin, leads_seen | as points                  │
│   count by state | as bars    │                                                          │
├───────────────────────────────┴──────────────────────────────────────────────────────────┤
│ [table, C1] the rows, narrowed by the picks; each row a link to its item                 │
│   query: $slice | items | where state = $state | as table   (built)                      │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

## Text mockup: the item page, two additions (G5, G6, G7, G8)

```
┌ head: what it is now ──────────────┬ [table, C1] lineage: field, value, set by, run, when ┐
├ Who worked on it ────────────────────────────────────────────────────────────────────────┤
│ [spans, C5] a lane per block (agent, rung), each run that touched it a bar                │
│   query: $slice | items | runs | as spans  (lane: block; runs follow items: G6)           │
├ Why it waits ────────────────────────────────────────────────────────────────────────────┤
│ [table, C1] each block that could take it: block, agent, why not (pool full, where not    │
│   met: field = value, unhealthy: stock.github-up reads 0, ...)                            │
│   query: $slice | items | blocking | show block, agent, rung, why not | as table  (G5)    │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

## Order of work

1. G1 (relations in the three examples), so there is real relational data to look at.
2. G2 and G3 as configuration where existing components allow; G4.
3. G5, G6 on the item page.
4. G7 (B4 `$at` on the life strip), G8 (placement).

Each change: its tests, `check`, `npm run check`, the browser smoke suite, and the page seen live at 1280 wide in
light and dark on one of the research datasets.

## Built (2026-12-15)

- **G2**: the materialization page's points panel (`numbers-xy`, C13), `$slice | items | where state = $state | show $x,
  its numbers | as points`: `its numbers` (new, model query) is the fields it declares numbers, else those its items
  hold numbers in (inferred, said); a click on a field in its schema sets `$x` (B2), the field across, Y its next number.
- **G3**: `where $field = $value` (model query). The C1 option (a click on a schema row's histogram bar setting two
  variables) is **not built**: it needs a new column option, a click handler in the histogram cell, a second variable
  set at once, and the dependency check to learn a column's writes; more than small.
- **G4**: `show REL.FIELD` through a to-one relation; a JSON path no item holds is an error.
- **G5**: `blocking`; on the item page under *Its life* ("Each block that could take it, and why not").
- **G6**: `items | runs` by `run_links`; on the item page under *Who shapes it* ("Who worked on it", a lane per block
  with its rung and agent in words: `who`).
- **G7**: B4's `$at` on a `spans` panel: `on: {click: {set: at, from: start}}` on the life strip; "‹ earlier · later ›
  · now" under it steps the page's moment through the item's events.
- **G8**: the lineage panel follows the head in the item page's order (size `l`); the page solver places it (a
  preference, never pinned), and it does not put it beside the head: the head is full width. Beside would need a fact
  or rule for the solver (docs/SOLVER-RULES.md), a proposal for the owner.
- To keep the item page within 24 panels, its *More about it* row's `placed` table (whose first three rows are *What
  stands out*) was taken out.
