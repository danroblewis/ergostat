# Story 11: the whole slice on the Query page

Status: **built** (2026-12-03). The owner approved it ("They are both fine actually, do it"), with every question
answered as recommended (*Questions for the owner*, below, and *The owner's decisions*). It
draws what docs/proposals/model-algebra.md decides in section 12 (the bare slice, D8, D10, D17) and 9.8 (the fork),
on the Query page of story 2. The engine already answers it (`answer(..., bare=True)`, modelquery/answer.py
`slice_view`); only the page is missing.

Tests: tests/test_react_query_slice.py, tests/test_react_query_slice_layout.py, tests/test_react_component_query.py, tests/test_react_query_canvas.py, tests/test_model_query_process_no_systems.py

(The page: sections, counts, a narrowing step, a heading's `as`, a fork, the panel buttons; values live, Values off on every diagram, loop state on several loops, `all | as process` on the farm. The panel editor's preview and Save needing an `as`. Story 12's handles on the real sections. G1 to G4 are in tests/model_algebra/test_bare_slice.py.)

**Who:** the owner, or an agent working for them, on the Query page, not yet sure what a part of the model holds.
**When:** they type a query that ends in a slice and says no `as` (`all`, `modelling`, `all | goal structure-searched`)
and want to see everything there is, cheaply, before choosing what to look at.
**In their words (D8, 2026-12-03):** "when someone queries a slice alone with no `as` at the end, it should show all
of the available things, which would be awful and expensive, so we need to limit each one somehow in the query page
... We expect people to filter it down to a particular data shape or rendering type, but it's a convenience instead
of a requirement. We don't have a default dashboard for it, it's just 'render this entire slice' ... the ideal query
language would let the user iteratively filter down the `all` slice into the part they care most about, with quick
snappy limited data queries and renders."

**Done when:** a query with no `as` draws every section of 12.2 the slice has data for, in that order, the diagrams
first; each says what it cut in the counts' own words and offers the steps that narrow it; a click on a step or on a
section's heading edits the query box and runs it, so the page never holds a state its text does not say; a fork
`as (…)` draws its members the same way, in the order written; the first section is drawn within 300 ms of Run and
the whole of a bare `all` within 1 s (12.4) on Story 1's fixture.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | type `all`, Run | a line of the sections it has, then Dynamics, Control, ... each drawn as it comes, the diagrams first | What is in here at all? |
| 2 | read a section's count line | "first 50 of 164 parts", "newest 50 of 8,435 events": what was cut, never silently | How much am I not seeing? |
| 3 | click a narrowing step (`\| goals stuck`) | the query box says `all \| goals stuck`, run; the page now that smaller slice | Can I get closer to what I care about? |
| 4 | click a section's heading (`\| as control`) | the query ends `\| as control`; only that rendering, at its own (deeper) bounds, as story 2 draws one answer | This one: show me it properly. |
| 5 | write `\| as (control ⏎ dynamics)` | those two sections, in that order, the others not asked | Just these, side by side? |
| 6 | Back | the slice before the step, from the cache, nothing asked again | Can I go back up? |

## The design

### Where it is drawn

The Query page as story 2 built it, with one change: **when the model query's answer is a slice** (it ends in a slice
and has no `as`, or it ends in `as (…)`), the single answer of story 2 (its answer line, Kind, Options, the panel
drawn) is replaced by the **slice view**: a line saying what the slice is, the index of its sections, then the
sections. Everything else on the page (the box, the folds, the action row) is story 2's. A query that ends in `as X`,
or in rows (`all | goals | show name, state`), is story 2's page exactly, unchanged.

Today a bare `all` is drawn as its dynamics (164 parts, one Diagram: the reference screenshot below). That is what
changes.

### Each section is an ordinary panel

Every section is an existing component drawing one ordinary query: no new component, no new shape (12.7). Its query is
the one the engine writes for it (`slice_view` returns each section's `query`), so the page never builds query text of
its own. The sections, in 12.2's order (the diagrams first, invariant 9):

| section | component | its query (as the engine writes it, for a slice `Q`) | its bound (12.3, D17) |
|---|---|---|---|
| Dynamics | C9 Dynamics diagram (kind `diagram`) | `Q \| as dynamics` | 120 parts drawn; past that, systems folded to boxes, largest first |
| Control | C10 Blocks diagram (`diagram`) | `Q \| as control` | the same |
| Process | C11 Process map (`diagram`) | `Q \| as process` | 6 materializations, the most items first |
| Parts | C1 Table | `Q \| as table` | first 50 rows |
| Items | C1 Table, once per materialization covered | `all \| materialization P \| items \| first 20 \| as table` (a slice narrowed to items: `Q \| items \| first 20 \| as table`) | 20 items, newest first; 6 materializations |
| Readings | C3 Time chart, `split: unit` | `Q \| as series` | 12 series over the page's window |
| Events | C7 Log, `compact`, `fold` | `Q \| events \| first 50 \| as log` | the newest 50 |
| Runs | C1 Table | `Q \| runs \| first 20 \| as table` | the newest 20 |

A section the slice has no data for is not drawn (12.2: as `quiet: true` leaves a panel out). It is still named in the
index, in grey, with why ("Process: none, the materializations it covers have no states yet"), so a missing section is
never mistaken for a failing one (question 2).

### What a section's frame holds

Each section is drawn as a row heading is drawn today (DESIGN-BIBLE 5.5: 17/600, a hairline above, no box, no fill),
then two lines, then its component:

1. **The heading** is the section's name and, after it, the step that keeps it alone, in the accent: `Control
   | as control`. A click appends that step to the query and runs it (12.3: "each section's heading appends its own
   `| as X`").
2. **The count line**, in the counts' own words (12.3's "said as"), each count from a count table or the graph, never
   from reading what is not shown (section 14): "first 50 of 164 parts", "newest 50 of 8,435 events", "120 of 164 parts
   drawn: modelling folded to a box". A section that was not cut says its size plainly ("9 parts").
3. **Narrow:** the steps that would narrow this section, written as query text (monospace, the accent: they are
   interaction), each one click that appends it and runs: `| goals stuck`, `| blocks ai`, `| materialization
   routed-ticket | items`. They are the ones 12.3 lists, filled from this slice's own parts (the noun of the largest
   kind in Parts, the busiest block in Events, the materialization with the most items in Items). The box's completion
   offers the same steps (`GET /api/query/follows`).

A click edits the text in the box and runs it, exactly as typing it and pressing ⌘↵ would; the address's `q=` changes,
so each click is a step Back returns to and the link reproduces the view (story 2's *The address*).

### Loading order

The page asks the sections, not one big answer, so the first is drawn at once and a slow one holds nothing up (12.2:
"sections are asked in parallel and drawn as each arrives, the diagrams first"):

1. **The plan, within 50 ms.** One request answers which sections the slice has and the query of each, with no data
   (the structure only: 12.4's 50 ms budget). The page draws the slice line and the index at once, and a heading for
   each section that will come, so nothing below the reader moves as the sections arrive.
2. **The sections, in parallel**, the diagrams asked first. Each is an ordinary `GET /api/query` of its own query,
   through the engine's cache (so Back and a narrowing that comes back ask nothing twice). Each section's body is
   drawn under its heading as it arrives, whatever the order of arrival.
3. **Too slow.** A section past its budget (12.4) is drawn when it comes; one past the request's limit says "busy:
   not answered within 5 s" in grey under its heading, as a panel says it today, and the rest are drawn.

The line under the index says the times as they come ("first drawn 140 ms · all 690 ms"), as story 2's answer line
says a query's (`took_ms`).

### A fork

`Q | as (control ⏎ dynamics)` is drawn by the same view: its members are the sections, in the order written, each
headed by the member's own text (`control`, `items | table`), each with its count line and narrowing steps, under the
same exploring bounds (9.8, D10). The index lists the members only. The engine already answers it (`_fork`: one query
per member, a member that cannot be answered says why in its place, in red with the word only if it is an error in
the query).

### What a panel can and cannot be made from here

A panel draws one rendering (D6). So, while the answer is a slice:

- **Kind** and **Options** are not shown: there is no one answer to choose them for. In their place: "A panel draws
  one rendering: choose a section's heading, or end the query with `| as` and a shape."
- **Add to a dashboard…** and **Copy YAML** are disabled, with that sentence as their title. Each section's heading is
  the way to one panel; story 12 adds a quicker one (drag a section onto a dashboard).
- **Make a dashboard of this…** stays: a dashboard of this slice is exactly 12.8's fork (story 12).
- **Copy link** and **Make a goal…** are story 2's (Make a goal… needs one series: disabled with its own reason, as
  now).

## Mockup 1 (1280 wide): `all`

Numbers from a copy of `examples/aws-sim` (system `chirp`, AI off, two minutes after start, its own ERGOSTAT_HOME):
164 parts, 6 goals (one stuck), 24 blocks, 28 materializations, 141 series, 8,435 events.

```
ergostat  System chirp v  Running  2 for you   Overview  Diagrams  Query  Inbox 2  Goals  Agents        Since start v  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Query · chirp                                                                                               [Run ⌘↵]
┌ Source: (•) model  ( ) SQL  ( ) PromQL  ( ) events ─────────────────────────────────────────────────────────────────┐
│ all                                                                                                            (A) │
│                                                                                                                    │
└──────────────────────── A model query: what to read | what to keep | as a shape. ⌘↵ runs it. How to write a query ─┘
 The whole slice: 164 parts, each rendering it has data for, cut short.                                          (B)
 A panel draws one rendering: choose a section's heading, or end the query with | as and a shape.
 Dynamics · Control · Parts · Items (6) · Readings · Events · Runs · Process: none, no materialization has states yet  (C)
 first drawn 140 ms · all 690 ms

 Dynamics  | as dynamics                                                                                         (D)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 120 of 164 parts drawn: modelling folded to a box.          Narrow: | system modelling   | open modelling   | stocks
     tickets-routed
     AI block route-ticket            ┌───────────────────┐
     1,675/h        ☁ ════⋈════════▶ │ routed-tickets  59 │
                                      └───────────────────┘
     ┌ ─ modelling ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┐
     ╎ 10 stocks, 19 flows, 5 goals · 1 goal stuck inside: structure-searched ╎   Open   Into
     └ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘                                              − Fit +

 Control  | as control                                                                                           (E)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 6 goals, 24 blocks: 120 of 164 parts drawn, modelling folded.       Narrow: | goals stuck   | goal router-budget
     r router-budget ≤ 1 ──▶ (Σ) ──▶ [router-gate · rule] ──▶ [route-ticket · AI agent] ──┐
                              ▲−                                                         │
                              └──────────── [ergostat: cost.usd@route-ticket · H] ◀─────┘
     [ec2-feed · program]  [ebs-feed · program]  [rds-feed · program]  ... 9 collectors
     ┌ ─ modelling: 1 goal stuck inside: structure-searched, stuck at structure-finder ─ ┐                  − Fit +

 Parts  | as table                                                                                               (F)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 first 50 of 164 parts.                      Narrow: | goals   | blocks   | blocks ai   | materializations   | stocks
   kind         name                       system
   block        deploy-feed                –                     (program block)
   block        improver                   modelling             (AI block)
   goal         structure-searched         modelling             stuck
   ...                                                                                   page 1 of 4  Next

 Items  | materialization routed-ticket | items | as table                                                          (G)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 first 20 of 59 routed-ticket items, newest first.  6 of 28 materializations' items are shown here.
                                             Narrow: | materialization routed-ticket | items | where …   | materializations
   item            state      first          last
   ticket/10059    –          1m ago         1m ago
   ticket/10058    –          1m ago         1m ago
   ...
 Items  | materialization ergostat.run | items | as table
 first 20 of 66 ergostat.run items, newest first.
   ...  (4 more materializations, each as above)

 Readings  | as series                                                                                         (H)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 12 of 141 series, over since start.                       Narrow: | stocks   | goal router-budget | show r, y
   tickets                                       USD
   60 ┤        ┌──────────────── routed-tickets   1 ┤
      │   ┌────┘                                    │
    0 ┼───┘                                       0 ┼──────────────────────── router-spend
      21:15        21:16        21:17                21:15        21:16        21:17
   ... one pane a unit (split: unit)

 Events  | events | as log                                                                                     (I)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 newest 50 of 8,435 events.                     Narrow: | keep block.lb-feed | events   | during 1h   | unexplained
   21:17:02   lb.access          source: lb-feed      ×220 folded
   21:17:00   k8s.metrics        source: k8s-feed
   21:17:00   aws.metricstream   source: ebs-feed
   ...

 Runs  | runs | as table                                                                                       (J)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 newest 20 of 66 runs.                                    Narrow: | block route-ticket | runs   | blocks failing
   block               rung      started     took     ended
   route-ticket        AI        1m ago      1.0 s    moved 1
   structure-finder    program   2m ago      0.8 s    failed: exited 1
   ...

 ▸ Rows (first 50, as a table)          ▸ YAML of this panel           ▸ Recent queries                           (K)
 [Add to a dashboard…]  [Make a dashboard of this…]  [Copy YAML]  [Copy link]  [Make a goal…]
   (Add and Copy YAML greyed: "A panel draws one rendering: choose a section's heading, or end with | as …")
```

"failed: exited 1" is the run's own words in red (it is off, with its word); nothing else here has a hue but the
accent on headings' steps and the Narrow steps. The process map is left out because this copy, with drafting off, has
no materialization with states (the Overview's Process map says "Nothing on the record in the window" today).

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| A query box | story 2's `QueryEditor` | the text | as built | yes |
| B the slice line | the page's answer line (`AnswerLine`), given the plan | the plan's `parts`, the sections' `took_ms` | | the plan **G1** |
| C the index | a line of in-page links, one a section, the absent in grey with why | the plan's sections | | **G1** |
| D Dynamics | C9 (`diagram`), its frame's Open and Fit as now | `all \| as dynamics` | the drawing cut to 120 parts, systems folded | yes; the fold at 120 **G2** |
| E Control | C10 (`diagram`) | `all \| as control` | `mark: {stops: off}` | yes; **G2** |
| F Parts | C1 Table | `all \| as table` | `columns: [kind, name, system]`, a block's rung word, `page: 50` | yes |
| G Items, per materialization | C1 Table | `all \| materialization routed-ticket \| items \| first 20 \| as table` | `columns: [item (link to item), state, first (ago), last (ago)]` | yes; the uncut count **G3** |
| H Readings | C3 Time chart | `all \| as series`, the first 12 | `split: unit` | yes; "of 141" yes (`total`) |
| I Events | C7 Log | `all \| events \| first 50 \| as log` | `compact`, `fold` | yes; "of 8,435" yes (`total`) |
| J Runs | C1 Table | `all \| runs \| first 20 \| as table` | `columns: [block, rung, started, took, ended]` | yes; the uncut count **G3** |
| headings, counts, Narrow | the section frame (below) | the section's query, the plan's narrowing steps | | **G4**, **G5** |
| K | story 2's folds and action row | | Add and Copy YAML disabled on a slice | yes |

## Mockup 2 (1280 wide): `all | goal structure-searched`, and a fork

A goal's slice is small: its loop and what its parts cover (4.3). Here the goal is stuck (its block exits 1 without the
`discover` extra), so the sections it has say why without anyone writing a page for it.

```
┌ Source: (•) model ... ───────────────────────────────────────────────────────────────────────────────────────────────┐
│ all | goal structure-searched                                                                                        │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
 The whole slice: 9 parts of 164, about goal structure-searched.
 Control · Parts · Events · Runs · Dynamics: none (no stock or flow in it) · Process: none · Items: none · Readings: none
 first drawn 40 ms · all 210 ms

 Control  | as control
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 9 parts, all drawn.                                                Narrow: | steps   | crossings   | parts
     r ──▶ (Σ) ──▶ [keep-structure-searched · rule] ──▶ [structure-finder · program]  stuck here  ──┐
             ▲−                                                                                       │
             └────────────────────────────── [sensor] ◀──────────────────────────────────────────────┘

 Parts  | as table               9 parts.                       Narrow: | blocks   | goals
 Events  | events | as log        4 events.                      Narrow: | during 1h
 Runs  | runs | as table          1 run.                         Narrow: | where ended = failed
   structure-finder   program   2m ago   0.8 s   failed: exited 1 — "discover: true needs the discover extra"
```

The same slice with `| as (control ⏎ runs | table)` draws only those two members, headed `control` and `runs | table`,
in that order; the index lists those two; the others are not asked.

| Box | Component | Query | Exists? |
|---|---|---|---|
| Control | C10, the stuck part's word in red (`mark: {stops: off}`) | `all \| goal structure-searched \| as control` | yes |
| Parts | C1 | `... \| as table` | yes |
| Events | C7 | `... \| events \| first 50 \| as log` | yes |
| Runs | C1 | `... \| runs \| first 20 \| as table` | yes |
| the fork | the same frames, a member a section | `_fork`: one query a member | yes (engine) |

## The section list as configuration

The slice view is the Query page's own drawing of one query, written as configuration (12.7), the same for every
slice. The engine owns which sections a slice has and the query of each (so bounds live in one place, answer.py
`BARE`); the configuration says how each is drawn:

```yaml
# ergostat/web/ui/src/lib/designs/slice-view.json (as YAML here): one entry a section, in 12.2's order
sections:
  dynamics: {panel: diagram, size: full, fit: true}
  control:  {panel: diagram, size: full, fit: true, draw: {mark: {stops: off}}}
  process:  {panel: diagram, size: full, fit: true}
  parts:    {panel: table, size: full, draw: {columns: [kind, name, system], page: 50}}
  items:    {panel: table, size: full, draw: {columns: [{name: id, title: item, format: link}, state,
             {name: first, format: ago}, {name: last, format: ago}]}}
  readings: {panel: time-chart, size: full, draw: {split: unit}}
  events:   {panel: log, size: full, draw: {compact: true, fold: true}}
  runs:     {panel: table, size: full, draw: {columns: [block, rung, started, took, ended]}}
```

Each is drawn by `PanelBox`, as a dashboard draws a panel, with its query from the plan and `quiet: true`.

## Laid out on the dashboard grid (the owner, 2026-12-04)

The owner, on first use: "Only thing I'd change is to be able to change the width/height of the panels (to a grid),
and be able to move them around. It would be nice if it had some little algorithm to guess what a nice layout might
be ... I guess if it could just show them half-width or something I'd be happy." And: the handles (⠿) were there but
dragging did nothing (story 12's, which acted only while a dashboard was open below).

So the sections stand on the dashboard's grid (`.panel-grid`, twelve columns; a section spans as a panel does, `s` a
third, `m` half, `l` two thirds, `full`), not in a vertical stack. No new component: each section is still `PanelBox`
inside the page's section frame; the grid is the one every dashboard is drawn on. The `size:` written in the
configuration above is replaced by this first arrangement (pages/query/sliceLayout.ts, where the rules are said again):

1. A section that is absent, or answered with nothing to draw, is left out (named in the index, in grey, as before).
2. A diagram (Dynamics, Control, Process) is full width, or half when it is small (8 parts drawn or fewer).
3. A table, a series and a log are half width, so two of them stand side by side.
4. A small one is a third: a table of 3 rows or fewer, a stat.
5. The rows are filled in 12.2's order, never reordered: a section goes on the row if it fits in what is left of the
   twelve columns, else a new row begins, and the last section of the row it ends is widened to fill it (a half
   alone is full width; a third beside a half, two thirds).
6. Heights by what is drawn: a diagram as tall as its drawing (its own cap, then it pans); a table of 8 rows or fewer
   as tall as its rows, one of more than 20 the taller height; a log of more than 20 events, and a chart of more
   than 6 series, the taller height; else the usual. Past its height a section scrolls inside.

Until a section's answer is here it is placed by its kind alone. The rules are deterministic: the same answers, the
same arrangement. The diagram layout rules (docs/layout-rules.md) are about a drawing's insides and do not apply here.

**Moved and resized, always, with nothing to save.** Each section's handle ⠿ moves it (a hairline where it would go,
as on a dashboard being edited); its right edge makes it narrower or wider, its bottom edge shorter or taller (both
seen on hover); from the keyboard, arrows move it earlier or later, shift and arrows resize it. The arrangement is
remembered in the viewer's browser (localStorage, in try/catch: a convenience, never needed) by the query's shape:
its start and each step's first word, its values left out, so `all | goal a` and `all | goal b` share one. The line
over the grid says whether it is laid out by what each draws or arranged by the viewer; **Reset layout** forgets the
viewer's and draws the first again.

**The handle, and story 12's canvas.** The one handle does both: it always moves the section on the slice's grid, and
while a dashboard is open below (story 12's canvas) letting it go over that dashboard puts the section there, at its
place's size (Enter on it puts it at that dashboard's end, as before). Chosen over "a drag opens the canvas" because
the owner's drag was a move: he expected the section to go where he let it go, on the page he was looking at; opening
a dashboard on every drag would turn rearranging into building one. Chosen over "handles only while the canvas is
open" because moving is now always possible, so a handle is always worth showing.

**Keep as a dashboard.** The whole slice's keep line (story 12) says "a panel each, as arranged" and has Keep as a
dashboard: a new dashboard opens below (story 12's canvas) with every section that has something to draw on it, in the
arranged order at the arranged widths and heights; the viewer names it and Saves, written in the new form (`name:`,
its query ending in `as`, `size:` with `-tall` where taller). Drag the whole slice and Put them all on the dashboard
use the same arrangement.

## At narrow widths

Under 720 wide every section is already one column. The index wraps to as many lines as it needs. The count line and
the Narrow steps are two lines, the steps wrapping one a line. Diagrams keep Fit (drawn to the width, zoomable); tables
scroll sideways inside their own box, never the page; the time chart's panes stack. The headings stay links.

## What this asks of a model

For modelling agents (`ergostat help stories 11`). Nothing of its own: the slice view reads whatever the model holds.
It reads better when the parts are named and described in the world's words (docs/MODELLING-WELL.md section 4), since
the Parts section and every narrowing step say their names.

## The gaps

Each is ordinary reviewed code, none a component or a shape.

**G1, the plan.** A way to ask which sections a slice has and the query of each, without asking their data: on the
existing `GET /api/query`, a model query entry with `bare: "plan"` (no new endpoint). Today `slice_view` answers every
section in one call, in sequence; the page needs the list first to draw sections in parallel and as they arrive (12.2).
`bare: true` (all at once) stays for the corpus and for an agent.

**G2, the 120-part fold.** `BARE["drawn"]` is declared but not used: Dynamics and Control draw every part. The fold
(systems folded to boxes, largest first, until 120 fit) and its count line are needed for `all` on a big model.

**G3, the uncut count after `first`.** A table's `total` after `first 20` is 20 (measured: `all | materialization
routed-ticket | items | first 20 | as table` answers `total: 20`). Items and Runs need the count before the cut, from
the item index's counts, never by reading the rows (14.3). The log's `total` is already uncut (8,435).

**G4, the narrowing steps.** Each section's answer carries the steps that narrow it (`narrow: ["| goals stuck", ...]`),
written by the engine from the slice (12.3's list, filled with this slice's names), so the page writes no query text.

**G5, the section frame.** A section's heading with its `| as X` link, its count line and its Narrow line, drawn by the
Query page around each `PanelBox` (page code in `pages/query`, not a component: it draws no data). The steps and the
heading edit the box's text and run it.

## What is reused

Story 2's Query page whole (the box, the address, the folds, the action row); `PanelBox` for every section; C1, C3, C7,
C9, C10, C11 with options they already have; the row heading's look (5.5); `quiet`; the engine's `slice_view`, `_fork`,
its bounds (`BARE`) and its cache.

## Questions for the owner

1. **The plan request (G1).** Ask the plan first and each section on its own, or one `bare` request drawn when it all
   arrives? Recommended: the plan first; it is what makes "the first section within 300 ms" and "diagrams first" true
   on a large model, and it adds a parameter, not an endpoint.
2. **A section with no data.** Left out silently (12.2 as written), or named in the index in grey with why ("Process:
   none, no materialization has states yet")? Recommended: named in the index; nothing else drawn. "Is it empty or broken?"
   is answered in one line.
3. **Where the heading's `| as X` goes.** Appended and run at once (as above), or appended to the box for the reader to
   Run? Recommended: run at once, as every narrowing step; Back undoes it.
4. **The Items section's materializations.** The 6 with the most items (12.3), or the slice's own materializations before
   ergostat's internal ones (`ergostat.*`)? For `all`, 26 of the 28 materializations are ergostat's own. Recommended: the
   slice's own first, then by items; the count line says how many were left out either way.
5. **The section list as configuration.** Fixed (as above, shipped), or editable in place like a dashboard (the owner
   reordering sections)? Recommended: fixed for now; 12.2 calls it a fixed fork, and its bounds are the engine's.
6. **The panel editor.** 12.5 says the panel editor draws the bare slice too. The same view, inside the editor's
   preview, with Save disabled until the query ends in `as`? Recommended: yes, the same view; its headings then set the
   panel's `as`.

## The owner's decisions (2026-12-03)

- The six questions above: as recommended. The plan first, then the sections; an empty section named in the index in
  grey with why; a heading's `| as X` runs at once; the slice's own materializations first; a fixed section list
  (lib/designs/slice-view.json); the panel editor previews the same slice view and Save needs an `as`.
- **The Narrow steps are suggestions; typing is the main path.** The owner: "I expect people to type those in ...
  users will probably type down and enter, or continue typing then hit enter or tab." So each step is drawn as the
  query text it adds (monospace, the accent: `| goals stuck`), with the title "Add to the query (and run it)", and a
  click appends it to the box's text and runs it, exactly as typing it and pressing ⌘↵ would. The box's completion
  offers the same steps.
- Control diagrams on the Query page (its one answer and the Control section) start with their values live, a loop
  row's too, and show loop state as a goal's page does: each loop's step marked, a stop in red with its word, a note
  under each loop (`mark: {stops: off}, notes: stuck`). The Values toggle means the same on all three diagrams: off is
  the symbols alone.

## As built

- **Engine** (modelquery/answer.py): `bare="plan"` answers the sections, the query of each, its heading's step and the
  query that keeps it alone, its narrowing steps (each checked by the analyser) and the absent sections with why;
  `bare=SECTION` answers one section under 12.3's bounds with its count line (`cut_line`); Dynamics and Control fold
  the largest systems until 120 parts are drawn. A table's `total` after `first N` is the count before the cut.
  `GET /api/query` takes `bare` on a model query; the same query asked twice at once is answered once
  (query/engine.py).
- **Measured** on Story 1's fixture, in the container, fastest of five: a bare `all` whole in about 400 ms (it was
  about 610 ms, once 1,044 ms on a loaded machine), its first section at 5 ms; the plan in 35 ms. On the aws-sim copy
  over HTTP: the plan 38 ms, each section 2 to 140 ms (events 940 ms cold).
- **Page** (pages/query/SliceView.tsx, page code; lib/designs/slice-view.json, configuration): each section an
  existing component through PanelBox, its query the engine's.
- **On the grid** (2026-12-04; pages/query/sliceLayout.ts): the first arrangement, the viewer's moves and resizes
  remembered by the query's shape, Reset layout, Keep as a dashboard; story 12's separate section handle
  (KeepLine.tsx SectionHandle) folded into the slice view's one handle.

## Reference

The Query page today, on the same copy, with `all` (drawn as its dynamics: one diagram of 164 parts) and with
`all | as table`, was screenshotted at 1280 wide in light and dark while this story was written (scratch, not kept).
