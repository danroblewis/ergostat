# Designing a page

The one brief to give any agent, or ergostat's own AI, that designs a page of ergostat or a page design (a set of
default pages). With it you design by configuration alone: a page is YAML (or a design's JSON), never new React.

This is a guide, not a second Design Bible. Where the Bible ([DESIGN-BIBLE.md](DESIGN-BIBLE.md)) is the reference,
this links to it; where you act, this says exactly what to write. Read with it: `CLAUDE.md` (invariants, especially
13, and *The page*), `NOTES.md` (the words) and [QUERYING.md](QUERYING.md) (how to write each panel's query: the
model query's steps, readings and shapes, with a cookbook).

**Working on the page solver** (`web/ui/src/lib/layout/`, its candidates in `modelquery/candidates.py`)? Read
[SOLVER-RULES.md](SOLVER-RULES.md) first (invariant 14). Fix a wrong layout in a fact (what a panel is or says) or in
the model, never with a new rule for the case in front of you; a new or changed term or hard rule is a proposal in
`docs/solver/proposals/`, reviewed by someone else and decided by the owner, off by default until then.
`tests/test_solver_rules.py` fails when the code's rules and that page differ.

## 1. What a page is

- **A page is a dashboard of panels.** Every page, ergostat's own and the owner's, is a dashboard: a title, optional
  `variables:`, and a list of panels. Never hand-build a page, a header or a section outside the panel system.
- **A panel is a query, a component and its options:** `{panel: COMPONENT, query: ..., draw: {...}}`, plus how it
  sits (`title`, `note`, `says`, `size`, `fit`, `quiet`, `none_is_answer`, `views`: drawn only beside these diagram views, dynamics, blocks or
  process, on a page that switches between them) and what it does when used (`on`, `axis`, `repeat`, `live`).
  These are every key a panel takes (`spec/dashboards.py` `PANEL_KEYS`, and a kind's own: a diagram's `system`,
  `controls`, `compact`). The query makes a data set of one of the Bible's shapes; the component draws that shape;
  `draw:` configures it ([Bible 4.3](DESIGN-BIBLE.md#43-a-use-case-is-a-configuration)). `size` is `s`, `m`, `l` or
  `full` (a third, half, two thirds, the row); `fit: true` makes it as tall as what it shows; `quiet: true` leaves it
  out while it has nothing to say; `none_is_answer: true` says its empty words answer its question ("Nothing waits for
  you."), so an empty answer stays on the page (without it the solver leaves an empty panel off: SOLVER-RULES.md).
- **`says:` is a panel's words filled from its answer**, under its title in its `note:`'s place (when nothing can be
  said, the `note:` is shown). Any panel takes it; `check` reads it (`spec/dashboards.py` `_says`); the page fills it
  (`web/ui/src/lib/says.ts`). It is a template, never code:
  - `{column}` is the row's value as the page writes it; `{column|FORMAT}` in one of `number`, `duration`, `ago`,
    `time`, `clock`, `share`, `text`, `usd` (dollars); `{#rows}` the number of rows; `{sum(column)}`, `{min(column)}`,
    `{max(column)}`, `{mean(column)}` over the rows, a format allowed after it (`{sum(cost)|number}`). A column may
    be several words (`{stuck at}`); a name is letters, digits, `_` and spaces. Nothing else goes between braces.
  - A template is said only when the row has a value for every `{...}` in it. Write a list and the first that can
    be said is (`["Stuck at {stuck at}", "Moving: {state}", "Not measurable yet."]`); a template with no `{...}`
    is always said, so put one last for the words when nothing else can be.
  - The row is the answer's first (`row: last` for its last). With no rows, only a template of no columns (or of
    `{#rows}`, 0) is said. A series answer is read as one row a series: `name`, `value` (its last), `min`, `max`,
    `mean` over the window.
  - Written as a map, `{text: TEMPLATE or LIST, query: QUERY, from: ID, row: first | last}`: `query` its own query
    (any component query: `{model: ...}`, `{sql: ...}`, `{promql: ...}`, a preset), for a panel whose answer is not
    rows (a diagram); `from` the id of the one of the panel's queries it reads, when there are several (none: the
    query of its rows, else the first).

  ```yaml
  - panel: diagram
    title: Its loop
    query: {model: "all | goal $goal | as control"}
    says: {text: ["Stuck at {stuck at}: {why}", "{state}: it keeps {keeps}"],
           query: {model: "all | goal $goal | where kind = goal | show state, keeps, stuck at, why | as table"}}
  ```

  The same templates are a stat's `of` (a line under each tile) and a table column's `text` (the cell's words).
- **Pages are designed one at a time, from a user story and an approved mockup.** The stories are in
  [docs/stories/](stories/) (Story 1: [01-new-project-from-event-feeds.md](stories/01-new-project-from-event-feeds.md)).
  The order is: the story's step says what the reader does and what question the page answers; a text mockup names,
  for each box, its component and its query; the owner refines it and approves it; then it is built as
  configuration; then a screenshot is set beside the mockup (section 7). No page's layout changes outside an approved
  mockup. Ask "what is this page for, in this story?" first, keep the page to what the story needs, and put the rest
  behind a fold.
- **The layout rules** (where each panel goes, read by the owner and the page drafter alike) are in
  [the design guide](../ergostat/library/templates/modelling/page-design.md), *Laying the page out*: the answer to the
  first question whole on the first screen at 1280x900 (about 650 px of panels); the diagrams first; a table beside the
  drawing it explains; small multiples for comparisons; six to twelve panels; nothing drawn twice. A page can be built
  on the Query page itself, its panels dragged from the box onto it (story 12), where its edit mode counts the panels on
  the first screen.
- **What the owner cares about is an object** (a materialization's item) with a page of its own. Each page is about one
  noun, an item or a model part, and is titled by it.

## 2. The look and the words

### The look (invariant 13, [DESIGN.md §8.1](DESIGN.md#81-how-it-looks-and-why))

A page looks as a system dynamics, control or process engineer would draw it in a textbook. Check each of these
before calling a page done:

1. Greyscale. Hue only in three places: **red with its word** for off or failing, **amber** for a warning or open,
   **the blue accent for interaction only** (links, focus, the selected thing, a variable chosen by a click). Fine
   is plain: no colour, no word.
2. Chart lines are ink, told apart by dash, never by hue. A setpoint is a muted dash.
3. No chips, pills, badges, status dots, cards, shadows, coloured stripes or boxes in boxes. A state is a word in a
   column. (C1's `chip` column format is still accepted by the code; never use it.)
4. Tables: hairlines between rows only, no outer border, no header fill, numbers right-aligned in tabular figures,
   each cell on one line.
5. Type: the platform's face; 12, 14, 17 and 22 px in the interface, 11 to 13 in drawings; weights 400 and 600;
   headings in sentence case. Monospace only for ids, code and raw event data. No emoji.
6. Status by words and weight, never colour alone (Blocks stays monochrome, but for the one part where a stuck loop
   stops, its word in red: `mark: {stops: off}`, the owner, 2026-11-30; Bible C10).
7. The page's tokens only (`ergostat/web/ui/src/styles/style.css`): configuration never writes a colour or a size.
8. It reads in both themes, light and dark (section 7).

### The words (`NOTES.md`)

- Use the settled terms and no others: work, item, materialization, sensor, controller, valve, disturbance, residual,
  agent, rung, retired, owner, Supervisor. Never "task", "worker" or "machine" for these, and never "kind" for a
  materialization.
- **Never invent a domain word.** An undefined word on a page is a defect. Never "group" (an `ergostat.unexplained`
  item is "an unexplained-events item", named by its materialization and key) and never "feed" (say block, source, or
  collector, as the model does).
- **Say the field.** A filter, a subscript or a lane names its field: `source: ec2-feed`, never a bare `ec2-feed`.
- **Nouns first.** A page is titled by its noun; a panel's title says what it shows ("Its states", "What acted"), and
  its `note:` one line of how to read it.
- **Never show a part's id as text.** A model query's rows carry `id` (`goal.events-explained`,
  `block.ec2-feed`): show `name`, or `id` only as a `link` column (it then reads as the name). List `columns:`
  explicitly.
- **A block shows its rung** (invariant 4): a small grey word before its name ("program block", "AI block"), or a
  `rung` column.
- **A goal's state is one of four words**: met, correcting, stuck, unmeasured. Never "off" or "holding" to the owner.
  A stuck goal says where its loop is stuck (`stuck at`).
- **Never show something not broken as failing.** No data yet is "not measurable yet", in grey, said by the panel's
  `empty:` words (a model query answers no rows, or an empty series saying so). A bad query is the only error.
- **The Inbox is decisions only** (the owner answers them on the page). Faults, status and "not measurable yet" are
  kept apart from it.

### A textbook you can reveal (adopted 2026-12-05)

A page is a textbook figure whose layers open and close ([DESIGN.md §8.1](DESIGN.md#81-how-it-looks-and-why); the
study: [dynamic-textbook.md](bible/proposals/dynamic-textbook.md)). Two rules, checked on every panel and side panel:

1. **Draw it or cut it.** For each line of words, in order: drawn on the figure already? Cut it. Could be drawn (a
   mark, a chart, a cut in a line)? Draw it. The same for every part of its kind? The legend or the Guide. Provenance
   (a query, a definition, where a number comes from)? The folded notes. What is left (this part's, true now, not
   drawable) is one line.
2. **One gesture and one place per depth.** The figure on the canvas; a layer over all of it by a toolbar toggle, in
   register; one value by hover, a tooltip at the point; one part by click, in the side panel (the part stays marked
   in the accent); a cut through the system as the part's loop drawn as a row, or the canvas narrowed by a query;
   inside a box by *Open it here*, in place; the reasoning and the sources folded at the foot of the detail; what a
   term or mark means in the Guide and the diagram's legend. Never two gestures for one depth, never one depth in two
   places.

And six that support them: a reveal never moves the figure, and closing it leaves the figure as it was; a detail
opens with a figure (its own small diagram, or a chart of its signal), its scale on the axes; never say what the
figure's connectors show, point at the part instead; a convention is said once, in the legend; absence is drawn (an
open loop is drawn open, not measured is left blank, "no feedback" is never a row); and only exceptions are words, in
red or amber with the word.

## 3. Shapes and the components that draw them

Find the shape your data has, then a component that draws it. The table is the Bible's
[2.15](DESIGN-BIBLE.md#215-which-renderings-each-shape-allows) with the panel kind that draws each; the options are
the built ones (`ergostat/spec/dashboards.py` `DRAW`, offered to the editor by `GET /api/panel-kinds`, which says
what each does). An option the Bible or a mockup names and `DRAW` does not have is not built: do not write it
(`check` refuses it: `'x' is not an option of a table`). `tests/test_designing_pages.py` fails when `DRAW` gains an
option this section does not name.

| shape (Bible §2) | panel | component |
|---|---|---|
| S2 table, S3 pivot | `table` | [C1 Table](DESIGN-BIBLE.md#c1-table--takes-s2-s3) |
| S2 (profile *stat*) | `stat` | [C2 Stat tiles](DESIGN-BIBLE.md#c2-stat-tiles--takes-s2-profile-stat-s1-each-series-last) |
| S1 series | `time-chart` | [C3 Time chart](DESIGN-BIBLE.md#c3-time-chart--takes-s1) |
| S2 (category, measures; *ranges*) | `bars` | [C4 Bars](DESIGN-BIBLE.md#c4-bars--takes-s2-category-and-measures-profile-ranges-s4) |
| S2 (profile *spans*) | `spans` | [C5 Spans](DESIGN-BIBLE.md#c5-spans-timeline-gantt-band--takes-s2-profile-spans) |
| S5 graph (`as graph`) | `graph` | [C6 Graph](DESIGN-BIBLE.md#c6-graph--takes-s5) |
| S10 log | `log` | [C7 Log](DESIGN-BIBLE.md#c7-log--takes-s10) |
| S11 document | `document` | [C8 Document](DESIGN-BIBLE.md#c8-document--takes-s11) |
| S2 (profile *datasheet*: a row, its columns' facts), S9 schema | `datasheet` | [C19 Datasheet](DESIGN-BIBLE.md#c19-datasheet--takes-s2-profile-datasheet-s9) |
| S6, S7, S8 (`as dynamics`, `control`, `process`) | `diagram` | [C9 Dynamics, C10 Blocks, C11 Process](DESIGN-BIBLE.md#c9-dynamics-diagram--takes-s6--c10-blocks-diagram--takes-s7--c11-process-map--takes-s8-and-s5) |
| S2 (profile *actions*), repeated | `decisions` | [C12 Decisions](DESIGN-BIBLE.md#c12-decisions--takes-s2-profile-actions-drawn-once-per-entry-owner-2026-11-29) |
| S10 (profile *transcript*) | `transcript` | [C18 Transcript](DESIGN-BIBLE.md#c18-transcript--takes-s10-profile-transcript-owner-2026-11-29) |
| S12 points, S1 two signals, S2 two numbers | `xy` | [C13 XY](DESIGN-BIBLE.md#c13-xy--takes-s12-s1-two-signals-s2-two-measures) |
| S13 response | `frequency` | [C14 Frequency](DESIGN-BIBLE.md#c14-frequency--takes-s13) |
| S4 distribution, S1 | `distribution` | [C15 Distribution](DESIGN-BIBLE.md#c15-distribution--takes-s4-s1) |
| S12 points, S4 bins over time, S5 | `heatmap` | [C16 Heatmap](DESIGN-BIBLE.md#c16-heatmap--takes-s12-s4-bins-over-time-s5-its-adjacency-matrix) |
| S1 (candle roles) | `candlestick` | [C17 Candlestick](DESIGN-BIBLE.md#c17-candlestick--takes-s1-candle-roles) |

**The pivot rule** (D9, 2026-11-30, awaiting the owner's review). Every general component (`table`, `stat`, `bars`,
`time-chart`, `xy`, `distribution`, `heatmap`, `document`, `datasheet`) draws any table answer (S2) by defaults, as an OLAP pivot is
drawn by any chart: the first text or time column its category or X, the numbers its measures (bars: the first number
its length, the others said beside it; stat: a tile a row, its words the first text column, its number the last
number; time chart: X its first time column, a series each number, or each value of a text column; xy and heatmap: X
the first number, Y the next; distribution: the values of the first number). What `draw:` names is taken as named. In
the panel editor's preview a quiet line says what it assumed (`category: source; measures: events, last minute`).
The special ones (`frequency`, `candlestick`, `spans`, `graph`, `log`, `transcript`, `decisions`, `diagram`) say what
they need instead; the editor's Kind select greys each that cannot draw the answer, with what it needs
(`lib/pivot.ts`).

Each component's built options. Where an option names a column, it is a column of the query's answer; where it
takes `{column}`s, it is a template as `says:` is (section 1).

- **`table`**:
  - `sizes`: with `page`, the viewer chooses the rows a page (page, 25, 100 or 300).
  - `columns`: the columns in order, each `{name, title, format, unit, to, none, lines, text, aside, off, beside}` (list them always:
    section 2). `format` is one of `text`, `number`, `duration`, `time`, `ago`, `share`, `bar`, `histogram`,
    `list`, `link`, `rung`, `code` (a list: each value in code), `json`, `sparkline`, `actions`, `indicator`. A
    `link` goes `to: item | materialization | agent | goal | path` (path: the value is an address ergostat wrote, a
    step's or a finding's, starting `/`). `none`: what a cell with no value says (none given: –; `""`: nothing).
    `lines: true`: a list cell a value a line, not separated by dots. `text`: the cell's words, a template or a
    list of them filled from its row (none can be said: its value), its link still its value's. `aside`: words said small and grey after the text's (filled as `text` is; left out when the same or not all there): `aside: "{id}"` an item's key beside its name. `off`: a column of the row; where it is true the cell is said in
    red (its words say what stopped: a loop's part where it stops, `off: stops`; a failed run, `off: failed`). `unit`: the words
    after a `number` (and an `indicator`'s numbers), or `{COLUMN}` the row's own unit (a goal's `unit` reading: each
    goal in its own); a time kept in hours (`h`, `hours`) is said as a duration (0.35 h: `21m`).
    `beside: ID`: the cell a link that opens the panel `ID` of the row's page as a dialog beside this page (section 5,
    *Dialog, page or side panel*; a runs table's `did`, `beside: did`, the run page's `did`); Cmd, Ctrl or Shift click
    goes to that page, and a click on the rest of the row still does what `on: {click: link}` says.
  - A `sparkline` cell draws a series cell (a model query's `show READING over window`, section 4, or a list of
    numbers), a line in ink: `range: [LO, HI]` two muted dashes (numbers or columns of the row); `style: bars` a
    bar a bucket; `y: {max: N}` a bucket above N cut, with a break; `from: ID` the series of that query of the
    panel whose name is the row's value in the table's `join` column (a series of a PromQL or a model query
    matched to each row); `bucket`: seconds a point, its counts summed (60: a point a minute, as the Time chart's);
    `width` in px (120).
  - An `actions` cell is the row's verbs (a list, or comma-separated) as buttons, answered through the table's
    `answer: inbox` (or `control`: a loop's proposals, `goal G | proposals`, accepted or dismissed); `id`: the column naming what they answer (none: `id`).
  - An `indicator` cell is a value against its setpoint on a hairline scale: `{value: COLUMN, band: [LO, HI],
    scale: [LO, HI or auto]}`, each a number or a column (the setpoint range a grey segment, the value an ink tick);
    `empty`: the words when there is no value (`{column}`s); `width` in px (160); `unit` as a number's (a goal kept
    in hours: its value, setpoint range and ends said as durations: `15m, its setpoint range 0 to 21m`; the band from
    a goal's `allowed lo` and `allowed hi`).
  - `group`: the pivot's hierarchy, rows headed by these columns' values (`source: ec2-feed`), outermost first, each
    heading folding its rows when clicked; `totals`: with `group`, the columns summed in each heading; `folded`: with
    `group`, each heading starts folded, its count said beside it (an agent's What it made, by materialization);
    `group_head`: a heading's words filled from its first row (none: `COLUMN: VALUE`).
  - `join`, `answer` (above); `rows`: the id of the query whose answer is its rows (the others: its caption's head);
    `caption`: words above it, filled from the head query's one row; `key`: the head's column naming the key fields,
    said first and large; `emphasis`: a column, rows where it is true marked; `cut` (owner, 2026-12-05: approved as an
    option): `{after: N or a column of the head query's row (its first number: r "≤ 1" is 1), label: words with the
    head row's {column}s}`, a muted dashed hairline after the first N rows with its words, so a list shows a limit as a
    chart shows a setpoint (the rows under it are past it; after the last row when they do not reach it); `flex`: the column cut short with an
    ellipsis when the panel is narrow (`'none'`: none is); `empty`; `sortable`, `search`, `page` (B8, section 5).
  - `finished: hide`: a materialization's finished items left out until shown ("N finished not shown · show"), its query
    asked with `:finished`; `address: true`: its sort, search, page and finished kept in the page's address (`sort=`,
    `q=`, `page=`, `finished=show`; one such table a page). A model query ending `items | as table` is paged, sorted
    and searched by the source, the pager saying "1 to 25 of N".
- **`stat`**: one tile a row (of every query it asks). `value` (the column of its number), `label` (of its words),
  `spark` (a sparkline under the number, in ink: a series cell's column, or true for each series' own over the window),
  `unit`, `format` (number, duration, share, ago), `href` (the column of its link) and `to` (what that column names:
  item, materialization, agent, goal, path or dashboard), `of` (a line under each tile, a template or a list of them),
  `empty`; `group` (a column: tiles under a heading for each value; a counted query's heading its entry's `group:`),
  `hide_zero` (a tile of 0 or none not drawn), `count` (`true` or query ids: a tile a query, its number how many rows
  it answers, its words the entry's `name:`, its link the entry's `href:`), `cap` (a column or a number: the number
  against it as a thin bar, over it said in red), `segments` (a column of `{state, n, finished}`: a thin bar of its
  parts, as a materialization's `by state` reads). `reduce`: of values over time, each tile the series' last (none), or its
  avg, min, max or sum over the window.
- **`time-chart`**:
  - `range`: window (the page's), series (first to last of what its series hold: one item's own life) or
    `{query: ID}` (the times that query's rows cover, first start to last end, an open one to now: a Spans panel of
    the same rows with `range: spans` and this chart on one axis). `steps`: the
    steps its queries ask the window in, 2 to 1000 (none: 120).
  - `style`: line, smooth, step, area, stacked, bars, points (none: levels step, rates a line, counts bars). `stack`:
    none, stacked (a pane's series each on the ones before it, bars on bars, areas on areas) or percent (each step's
    share); several bar series unstacked stand side by side, each its grey. `nulls`: gap, connect or zero. `points`:
    auto or always (a dot at each value of a line). `width`: a line's width in px, 1 to 4. `split`: role
    (each kind, level, rate, count, its own pane) or unit. `series`: a query's own drawing by its id, `{ID: {style,
    dash}}` (dash: auto, never a hue). `legend`: end, below, none.
  - `y`: `{min, max, clip}`, clip `p95`, `outliers` or a number (a value above it cut, with a break, named under the
    chart).
  - `band`: a setpoint as a muted dash, or a region shaded: `{query: ID}` (that query's one row's `value`, or `lo`
    and `hi`), `{value: N}`, or `{values: [LO, HI]}`; `on: ID` the pane of that query; `label`: the words it is named with ("goal: p90 under
    2 h"; none: setpoint N); `style: dash | shade`.
  - `marks`: times marked with a muted dash from a query's rows (`time`, else `start`; `label`, `id`): `{query: ID,
    label: COLUMN, delta: true, emphasis: COLUMN}` (query: one id or a list, each's rows marked; label: a column or a
    list, the first a row has; delta: the series' change across each; emphasis: where that column is true, the mark
    in full ink, solid: a bad event); a click follows its `id` with `on: {click: link}`.
  - `mode`: chart, or response (panes of y and r, e, u on one axis); `u`, in response mode: `{style: impulses,
    effort: ID}`. `limits`: none or xmr (the mean and the natural process limits), with `exclude`: `{first: N}` or
    `{query: ID}`, and `say:` the words it is named with.
  - `bucket`: seconds a point (60: a point a minute): steps merged, counts summed, a rate their mean, a level its
    last. `coarsen`: at most this many buckets drawn, neighbours merged, the merged step said under the chart.
  - `empty`: text, or `{say, head: ID}` filled from that query's one row.
  - A query entry's `kind`, `role`, `unit`, `name` say how a series is drawn.
- **`bars`**: `category`, `value`, `range` (two columns: solid to the first, lighter to the second), `format` (number,
  duration, share), `columns` (said beside each bar: a column's name, or `{name, title, format}`), `hover`
  (`{column}`s), `sort` (none, value-desc, value-asc), `mark` (a column whose value is a tick on each bar: one item against its peers'
  range, each bar then scaled to its own row; past the range's second, said in amber), `empty`. Values over time draw a
  bar a series, its last, or with `reduce` (as `stat`'s: avg, min, max or sum) that over the window: `reduce: sum` is
  each series' total (events per source from `... | events | as series`).
- **`spans`**: `lane` (a column, or `{column, link: true}`: a lane's name a link to its item), `label`, `start`,
  `end` (null: still open), `lanes` (their order, each drawn even with no span), `still_open` (outline, dashed),
  `now`, `label_at` (inside, after, auto, hover), `emphasis`, `range` (window, spans), `hover`, `empty`, `height`
  (pixels; under 80 a strip: one row of ticks, its axis named at its ends; story 20, a prototype ahead of approval, the
  owner decides).
- **`graph`** (`as graph`, as `all | materialization $materialization | moves | as graph` answers): `layout` (right, down),
  `node` (`{label, value, finished, faded}`: each a field; `lines`: a box's lines of words under its name, each a
  template over the node's fields; `datasheet: {of: fields, fields: N}`: each box its kind's datasheet, up to N
  fields (6), "▸ N more fields" opening the rest over the graph without growing it, its relations its edges: the
  ERD, `as graph nodes as schema`), `edge` (`{label}`: a field; `text`: its words, a line each, templates over its
  fields; `ends` (`{from: FIELD, to: FIELD}`): words at each end, the multiplicities; `dashed`: a field, true or the
  word inferred, drawn dashed; `link`: a field holding the address its click follows; `orders`: a field, empty: the
  edge does not decide the layers, drawn where its ends fall, a one-to-one), `group` (a field of the
  nodes, or `group`, the answer's own: each group's nodes boxed together under its name), `counts`, `select`
  (`link`, or `{set: VARIABLE, from: id | label}`), `empty`.
- **`log`**: `fold`, `compact`, `empty`, `address` (the filter kept in the page's address, so a link opens the same
  view), `read` (the line saying how its query was read: how many match, from the index, how long), `filter` (the filter bar: any of query, unexplained, scope, runs, remotes),
  `changes` (each event's move and field changes: an item's history), `page` (N events a page, with Prev and Next),
  `open` (a work log's rows opened in place: `{session: transcript, run: log}`), `order` (newest, oldest: the oldest
  first, as a diary reads).
  An item's history: `all | item $item | items | events | where not type ~ claude.* | as log`, `draw: {changes:
  true, page: 25}`, `live: true`. Its query is the events language (`{events:
  TEXT}`, with `item`, `system`, `match` or `n` beside it) or a model query ending `events | as log` (section 4).
- **`document`** (text in a format; a row as its fields is a `datasheet`, below): `text` (its own words, drawn in
  its format, with no query: a note), `format` (markdown, yaml, json, code, log-tail), `column` (the column holding
  the text; none: the first), `rows` (the query of its text; the others: a diff's other side), `fold`, `empty`,
  `lines` (the lines drawn, 1 to 1000, the rest behind "Show all N lines": a `log-tail`'s last N, in mono; any other
  text's first N), `diff: {against, context}` (`against` a query id or a column of the same row; `context` all or N
  lines). An agent's log's end: `all | where kind = block and name = $agent | where log | show log | as document`,
  `draw: {format: log-tail, column: log, lines: 15}`, `quiet: true`. The old `kind: document` with `draw: {format:
  fields}` is still read, as a `datasheet` (with `arrange: list` when it said no arrange, layout, crumbs or heading).
- **`slice-picture`** (proposed 2026-12-16, not adopted: docs/bible/proposals/slice-picture.md; drawn only for a
  query of the new model query language with no `as`, answered by the new engine, `ergostat/slicequery`): what the
  slice holds, by containment: the trail of steps with what each kept and cut, each held materialization's states as
  rows of items (dots, or a bar past 2,400), its fields' commonest values, the parts held, and the relations leaving
  it with what a click adds; every name a step appended to the query. `empty`: the words when it holds nothing.
- **`datasheet`** (C19, `as datasheet`, `as schema`; adopted with changes 2026-12-16, by the coordinator on the owner's
  instruction, for the owner's review): one thing drawn by its attributes, each by its type and size (Bible C19):
  a head, a lede in the thing's own words, a red "off" line only when a goal is off, a grid of short values, maps of
  the same keys (and a list of maps of the same keys, a goal's loop) one aligned table, long lists inline with "and N
  more", the materialization's `sections:` each a part, the bookkeeping folded; every cut value whole on hover and a
  link to its source where it has one. `arrange` (shape, none: each placed by its value's shape as above; list: a
  name and its value a line), `layout: row` (the fields as one row of labelled values), `rows` (the query whose
  answer it draws; none: the first), `fields` (N: the attributes drawn before "N more fields"), `first` (N, per item:
  the datasheets drawn before "and N more"; none: 20), `head` (false: no head line, the page's own head says it),
  `empty`. **A page's head** is a datasheet with `crumbs: address`: the breadcrumbs from the page's address (system
  path / kind / name), its name after its kind word, its other fields beside it. `kind`: the kind word, small and grey
  (a column, a `{column}`s template, or the words themselves: `kind: goal`; a rung said in words); `name`: the name (a
  column or a template: `source: {source} · {type}`); each none: the columns `kind` and `name`. The kind word is also
  the breadcrumb before the name, a link to its list (an item's materialization, the system's Agents or Goals);
  `trail: true` adds a link up one level, "Up to" the nearest breadcrumb above the name that has a link (that list,
  else the system). `heading` (1 to 3: a head of its own without breadcrumbs, its name, kind word and fields beside
  it), `columns` (with crumbs or heading: the fields beside the name, each as a table's column), `under` (a column
  said as a paragraph under the head's line). A page whose panels hold a head draws no title of its own. A click
  (`on: click: {set: VAR, from: field}`) sets a variable from a schema's field. Options also come as words after the
  query's `as` (`as datasheet per item fields 8`); saying one both there and in `draw:` is a `check` error.
- **`diagram`**: by the view its model query answers.
  - Blocks (`as control`): `layout` (row, system), `values` (live, none: the whole diagram's default live, with a
    Values button beside Fit for the viewer; a loop row's none; with values, what did not move in the window is drawn
    in the muted grey, as Dynamics always draws it: the Bible's *What moved*), `live`, `mark` (true, `{part, says}`, or
    `{stops: off}`: where a stuck loop stops, its word for what stopped in red, "stops here: failed", a quiet step's
    in amber, "waiting for you"; that one part only, the rest ink: the owner, 2026-11-30), `notes: stuck`, `empty` (a
    loop row's words when it answers no loop: an agent's page, "It is in no loop"; else "No loop yet: ... no goal").
  - Dynamics (`as dynamics`): `layout` (chain, snake), `per-row`, `loops` (names, tags or goals, or `all`),
    `subscript` (`{flow, by}`), `pending`, `levels-only`, `per` (min, h, day), `spark: level` (each stock's level
    over the window drawn under it, stepped, with its range and its value now).
  - Process (`as process`): `node` (`{wip, median, tokens}`; `tokens` true names each item by its id, or a
    template of its fields names it by them: `"{source} · {type}"`), `tokens_most`, `counts`, `times` (none, median, p90),
    `hide_unreached`, `grid`, `value_stream`, `exceptions` (`{share, most}`, or all), `empty`.
  - Every view: `legend: true` (how to read it, its marks under the drawing).
  - The panel's own keys beside `draw:`: `system`, `controls` (the Diagrams page's own controls: its views, zoom,
    export; it then draws the address's diagram and keeps no `draw:` option but `legend`), `compact`. Any panel's
    `views: [dynamics | blocks | process]` draws it only beside those of the address's diagrams (the lists under the
    Diagrams page's drawing).
- **`decisions`**: `answer: inbox` (the Inbox's own) or `answer: control` (a goal's control proposals: accept or
  dismiss), `empty`, `why` (a column of each entry's row said under its title, "why: ...": the `inbox` step's `root`,
  what holds the goal it is about), `link: entry` (each entry's title opens its own page, `/ergostat.inbox/KIND/KEY`;
  none: what it is about). Drawn once per entry with `repeat: row`; its query `all | inbox | where state = waiting |
  sort asked | as table` (or one entry: `all | inbox | where id = $item | as table`); the preset `inbox-decisions`.
- **`transcript`**: `fold` (`{tools: line | open | hidden, thinking: folded | shown | hidden}`), `cut`, `margin`
  (turn, tokens_in, tokens_out, cost, time), `controls` (expand, thinking, raw, follow), `links` (ids, none), `notes`
  (shown, hidden: the margin's sidenotes, each item a call, a line or a message is about and how it was linked, by id,
  held, seen afterwards or refers to; the Bible C18), `who` (`{user, assistant}`), `order` (oldest, newest), `empty`, `send` (`{about: agent | item | session, placeholder,
  when: running | always}`: a box under the conversation whose words are sent as the owner's message about the page's
  thing, `POST /api/message`, delivered to its running session as its next turn; story 13, the Bible proposal
  [transcript-send.md](bible/proposals/transcript-send.md)). **With `send:` the transcript is a chat** (its 3a, and
  [dialogs.md](bible/proposals/dialogs.md) 6): oldest at the top, newest at the bottom (`check` refuses `order:
  newest` with it), in a scroll box `height` pixels tall (none: 560; in a dialog, the dialog's), the box pinned under
  it; it opens at the newest and follows new turns only while the reader is at the bottom, else one line "N new turns
  ↓" jumps there; a second query of the panel with the id `queue` (`… resident | queue | as table`) gives the owner's
  messages still waiting, drawn grey at the bottom ("waiting for its next turn · 1 ahead of it") until each is a turn;
  a resident's turn prompt folds to one line ("woken by 1 event (change/1) · your message · 2 items"), the owner's
  words quoted under *you*, the batch a click away. The panel's `kind: transcript` is written (two queries: no one
  `as` says it).
- **`xy`** (C13): `form` scatter (none), phase (one signal against another in time order) or line (a line whose X
  is a number). A table's `x` and `y` columns (none: its first number and the next). Scatter: `size` (px, or a
  numeric column whose area it shows), `opacity`, `trend` (none, linear), `color_by` (series, or a column). Phase:
  `direction`, `fade`, `markers` (each on or off). Line: `style` (linear, smooth, step-after, step-before,
  step-middle), `fill` (none, area, gradient), `stack` (none, stacked, percent), `points` (auto, always, never),
  `width`, `nulls` (gap, connect, zero). `unit`, `empty`.
- **`frequency`** (C14): `form` bode (none), nyquist or pole-zero; `coherence` (shade, hide-low, off), `phase_wrap`
  (unwrapped, wrapped), `unit_circle` (on, off), `mirror` (off, on), `empty`. Its query a response (`goal NAME | as
  response`).
- **`distribution`** (C15): `form` histogram (none) or box. A table's `value` column (none: its first number) and,
  for a box, `by` (a box for each value of a column; none: its first text column). Histogram: `bins`, `cumulative`
  (off, on), `normalize` (count, percent, density), `stack` (none, stacked). Box: `whiskers` (tukey, min-max,
  p5-p95), `outliers` (on, off), `orientation` (vertical, horizontal), `violin` (off, on). `unit`, `empty`.
- **`heatmap`** (C16): `x`, `y` (a table's columns), `y_bins`, `scale` (linear, log), `palette` (sequential,
  diverging), `empty` (blank, zero), `unit`.
- **`candlestick`** (C17): `style` (candle, ohlc-bar, hollow), `volume` (off, on), `up_is` (good, bad), `unit`,
  `empty`. Asks its query as candles (a model query's `agg: ohlc`).

The `query` panel is deleted (D9): a dashboard naming it is `bad-dashboard`, the error writing the component its
`form:` is drawn by now, its `queries:` that component's `query:` and its `options:` its `draw:` (line: `time-chart`;
bar: `bars`, or a `time-chart` of bars over time; stat, table, graph: their own; scatter, phase: `xy`; histogram, box:
`distribution`; heatmap; candlestick; bode, nyquist, pole-zero: `frequency`). A generator's query (`{source: items |
moves | counts | series | events, ...}`, the old editor's shortcuts) is still an entry of a component's `query:`.

A design may still name one of today's other panel kinds (`materializations`,
`materialization-model`, ...: `GET /api/panel-kinds` lists every kind) where the Bible maps it to no component yet
(its appendix B). Do not add a new use of one where a component draws the same thing.

## 4. Queries

### The four sources

A panel's `query:` is one of (Bible [5.1](DESIGN-BIBLE.md#51-how-a-panel-holds-its-query)):

| source | written | answers | use it for |
|---|---|---|---|
| `model` | `{model: TEXT}` | every shape a component here takes | **the default**: anything the model gives meaning to |
| `sql` | `{sql: TEXT}` | table, series (first column `time`) | items and their fields the model query cannot say yet |
| `promql` | `{promql: TEXT}` | series, table | a metric the model has no part for |
| `events` | `{events: TEXT}` (a `log`) | log | the record itself, through its index |

or `{preset: NAME, ...its words}` (a shipped configuration: `ergostat/web/presets.yaml`), or a list of these, each
with an `id` (a table's rows and its caption's head; a band's query). **Every query reads the page's words itself:
write nothing beside it.** A model query's or an event query's `$WORD`, and a SQL query's `:WORD`, reads the page's
word of that name (`system`, `materialization`, `item`, `agent`, `goal`, `session`) or the dashboard's variable
(`{model: "all | goal $goal | as control"}`, `{sql: "select ... where system = :system"}`); a preset reads the page's
words it takes (`{preset: materialization-schema}` on a materialization's page). `check` refuses a word written beside a model
query, a SQL query or a preset (`goal: $goal`: drop it). A word the page does not have is an error naming it, from
`check` at its line (`$goal (at character 12) is taken from no address: this page has no word goal`; `:goal (line 3
of its SQL) reads the page's word goal, and this page has no goal`) and from the query when asked, never the whole
model and never a silent null. The one exception is SQL's all-or-one form: a query that tests `:WORD is null` (`:item
is null or id = :item`) says what none means, so a page without the word asks it with null. The window's `:since`,
`:until` and `:step` are always bound; a table's own `:field`, `:state`, `:n`, ... are null until its controls set
them. At the top level `$system` (`:system`) is `""`, which is how `model_contains` names the top level.

### The model query

The default. It says what the model means (which metric, which view, which states are finished, which cap), writes
the PromQL, SQL and event queries itself, and shows them under the query box (read-only; "Copy as a custom panel"
starts a SQL or PromQL panel from one). The reference is the proposal
[model-query.md](bible/proposals/model-query.md), revision 4 ([section 12](bible/proposals/model-query.md#12-revision-4-2026-11-29-expanding-to-rows-shaping-as-a-data-shape),
which wins over sections 5.2 to 5.7); as built in `ergostat/modelquery/` (the grammar in `parse.py`'s docstring).

**A query reads: start → select parts → expand to rows → shape → `as` a shape.**

```
query  = start { "|" step } ;            start = SYSTEM | all | $system
select = connecting PART, PART [along KINDS] | path PART to PART | around PART [within N]
       | goal NAME | loop NAME | item REF | about ENTRY | materialization NAME | budget NAME
       | keep PART, PART | drop where COND | drop edges KINDS | fold SYSTEMS | open SYSTEMS
expand = states | stays | fields | items | moves | kinds | runs | sessions | events | definition | inbox
       | steps | funnel | loops | attention | refused | parts | decisions | proposals | follow FIELD | field PATH
shape  = where COND | show COLUMN, ... | sort [-]COLUMN, ... | first N
as     = as series | table | pivot | distribution | graph | dynamics | control | process | schema | log
       | document | points | response | datasheet [of fields | of readings] [per item]
         [(OPTION, ...)]          (the bracket after graph or datasheet: nodes as schema, first N, fields N)
```

A part is `KIND.NAME` (`stock.tasks-pending`, `block.ec2-feed`, `materialization.ergostat.unexplained`) or a variable
holding one. Node kinds: stock, flow, auxiliary, parameter, sensor, controller, valve, block, goal, materialization, budget,
daemon, system (the last two parts for their readings only: never drawn, no edges).
Edge kinds: flow, information, signal, fills, counts. Line breaks are spaces; `#` starts a comment; `as` comes last.

- **`about ENTRY`** (Story 3, 2026-11-30) selects what an Inbox entry (`ergostat.inbox/KIND/KEY`, `$item` on its
  page) is about: the parts its `subject` names and, for a part on a goal's loop (the goal, its stock, a block that
  fills a role of it), that goal's whole loop; an entry naming no part selects nothing. Its queries are a goal's page's
  with `about $item` where those say `goal $goal`: `all | about $item | where kind = goal | show r, y | as series`.
- **`where`** is the one filter: on parts before an expand, on the expanded rows after. On parts it tests `kind`,
  `name` (`~` a glob), `in SYSTEM`, `internal` (ergostat's own subsystems), `rung` (person, ai, narrow-ai, decision,
  program, rule), `daemon`, `inferred`, `state` (a goal's four words), with `and`, `or`, `not`, `in (A, B)`. After
  `events` it tests `type`, `source`, `item` (`=`, `!=`, `~`) and `unexplained`, answered by the record's index.
- **`show`** names readings of parts, or columns of expanded rows; a column may be several words (`stuck at`).
  The readings of each part (proposal [5.6](bible/proposals/model-query.md#56-the-readings-each-part-carries)): every
  part `id`, `kind`, `name`, `system`; stock `level`, `unit`; flow `rate`, `how`, `disturbance`; goal `state`,
  `keeps` (its setpoint in its unit's words: a goal kept in hours `oldest-running ≤ 21m`), `r` (setpoint, so too),
  `unit` (its stock's, `h` for a setpoint written as a time), `y`, `e`, `value`, `acting`, `stuck at`, `why`, `root` (what holds most of the items its stock counts, followed to its root, in
  words: `ergostat held-up`'s fold), `who acts` (who, and what to do: "you: start the engine"), `how` (the command),
  `holds` (its items held, and how long in all), `root evidence` (link pairs), `how far`, `time off` (a share of the
  window), `off since`, `back in`, `slowest back`, `times off`, `answers in`, `acted` (and `u` in a series),
  `behaviour` (the background's loop analysis: flapping, oscillating, saturated, within its bound), `open loop`,
  `urgency` (`sort urgency`: the stuck first), `allowed lo`, `allowed hi` (a sparkline's `range`), `law` (its
  tuning), `settling`, `saturation`; block
  `rung`, `type`, `model`, `recorded`, `a minute`, `runs today`, `spend today`, `failing` (why its last run failed),
  `fault` (the engine's faults open on its steps), `alarm` (an alarm block raised: since when, what, its bound),
  `running since` (its open run's start, from `ergostat.run`), `running for`, `state` ("running for 11m (since 14:03)"
  while a run of it is open, else its object's state: idle, failing, retired; `materialization ergostat.agent | items` says it in its `state` column the same way, a `where` on state still its object's own), `prompt` (its prompt or program as written: its prompt file's text, the prompt or ask in its
  block, its program's first file, or the command it runs; a file read only from inside the project, never under
  the state directory, under the size limit, paths taken out; a rule: none), `log` (its log's last 40 lines, paths
  taken out; none while it has none); budget `spent`, `cap`, `covers`; materialization `items now`, `states`, `objects`, `open` (not
  finished), `by state` (its objects in each state now: a stat's `segments`), `arrived` (in the window, a count),
  `events taken` (in the window), `kinds of event`, `fields` (as the model defines them), `arrivals` (an
  hour over the window; `show arrivals | as series`: its objects arriving a step, a count), `finished` (in the window)
  and `median took` (how long those took from arriving), `finished states` (its finished states, declared or inferred,
  as words; none when it has none: it lives on), `process map` (its address: a `says:` link); sensor `latest`, `health`
  (reads, never read, failing, unmeasurable), `failing` (why), `failed in a row`, `last read`; valve `position`,
  `openings`; daemon `state`, `why`, `serves`, `restarts`, `restarts in all`, `last line`, `in flight`,
  `concurrency`, `cpu`, `memory` (MB), `alarm`, `object` (its `ergostat.daemon/NAME`), `run`; system `quiet` (its
  sentence while every goal in it is met; none else), `goals`, `description`. The ones only the engine's snapshot
  holds are class *computed* (no query text under the box); a `where` tests any of them (`where kind = daemon and
  alarm`, `where kind = system and quiet`). `where scope = $system` keeps the parts the system contains, its
  ancillary ones too (`in SYSTEM` leaves those out).
- **`show READING over window`** puts a reading's series over the window in each part's row, a series cell for a
  table's `sparkline` (section 3): any reading a part has as a series (a stock's `level`, a flow's `rate`, a goal's
  `y`, `e` or `u`), and a block's `recorded` or `a minute` (its events a step, from the record's index): `$system |
  where kind = block | show name, recorded, recorded over window | as table`. A part with no such series has none.
- **The expand steps**, each following a link the model holds and answering these columns as built:

| step | from | columns |
|---|---|---|
| `states` | a materialization (or a goal's loop: the materialization its stock counts) | state, step (the model's, below), stage (waiting, working, stopped, done), items now, median stay, p90 stay, arrivals (an hour), wip (L), stay (W), finished; `show items \| as series`: a level a state (`show stage, items`: a level a stage) |
| `stays` | items | id, lane (the state), start, end |
| `fields` | a materialization | field, type, key, distinct, empty |
| `items` | a materialization (or one item: `item $item \| items`; or a goal's loop, or a goal: the items its stock counts) | id, state, first, last, and any field of it a `show`, `sort` or `where` names, and `step`; after a goal, `counted` (true for an item in the states its stock counts now: `where counted`); of a run (`item $run \| items`), `log` (its run log's last 40 lines while kept, else what it said); computed when named: `waiting`, `next`, `why`, `evidence` (why it is not done, of the record now; the first 20 rows), `expected done`, `expected by`, `expected why` (its estimate) |
| `follow FIELD` | items | the items a relation the materialization declares names (`relations:`; `ergostat.unexplained`'s `change`, to `ergostat.model-change`), as `items` answers them: `items \| where id = $item \| follow change \| show title, state` |
| `field PATH` | items | a list or map field as rows: a row an element of a list (a map's keys its columns, else `value`), one row of a map; `field review.findings`, `field edit`; `item` the item each came from, when more than one |
| `moves` | a materialization | from, to, count, median time |
| `runs` | blocks | id, block, started, ended, outcome, cost, session (a running run's too: the session its block started as it began; its cost the session's when the run says none), item (the item it took), failed (true for a failed or timed-out run: Spans' `emphasis: failed`) |
| `sessions` | blocks, or all | id, started, took, turns, tokens, cost |
| `events` | blocks (as sources), items (expanded: after `items`), sessions | the log shape (`as log`), or a count a step (`as series`) |
| `definition` | a materialization, block or goal | its YAML as written (`as document`) |
| `inbox` | parts | id, state, type, subject, from, age, verbs, fields (its card, as C12 draws it), asked, title, root (what holds the goal it is about: the Inbox's why line); `where id = $item` one entry, by id |
| `steps` | a goal | while it misses (stuck or correcting): step, says, stuck, first, stops (the one it stops at, or is at, said), link (an address: `format: link, to: path`); met or unmeasured: none |
| `steps` | items (`items \| where id = $item \| steps`) | each step its materialization declares (`steps:`, a `processes:` entry), in order, a checklist: n, step, status (done, now, waiting, not yet, not taken), first, last, by, state; none declared: no rows |
| `funnel` | a goal | while it misses: its maker of changes' steps, step, says, changes, stopped by, link |
| `loops` | parts | the feedback loops through them, a row each: loop (its R1/B1 tag), name, polarity (R, B, ?), closes, drawn (named, minor), parts, goals, systems |
| `refused` | one item (`item $item \| items \| refused`) | its refused changes, newest first: time, type, form (data, patch, set, read, lease, from, final, sealed, operating), why, event, link (the Query page's events at it: `format: link, to: path, text: "{type}"`); from the item's fold, one item's events; none: no rows |
| `attention` | a system | what asks for the owner, a row each: group (off, correcting, housekeeping, suggestions, waiting), heading, word, what, link, says, stops at, stops at link, acting, diagnosis in; what is about no part at the top level only |

- **Steps, in the model.** A materialization says which of its states make up each step of its work and who fills it
  (`steps: {Draft: {queue: [unexplained], states: [sent-back], by: drafter}, ...}`), or a `processes:` entry says it
  for a materialization the model does not define (modelling's `unexplained-stream`, for `ergostat.unexplained`). Then
  `states` and `items` say each state's `step` (a queue's state: `before Draft`; none: null, so `where step` keeps
  the stepped ones), and a value stream (`draw: {value_stream: ...}` with no `steps:`) draws the model's steps, the
  owner's (`by: owner`) as the owner's step. Never type the step words in a design.
- **One item's events** (its history, a Log with `changes: true`): `events` follows items, so expand to the item
  first. Either of these, on an item's page:
  `all | item $item | items | events | as log`, or
  `all | materialization $materialization | items | where id = $item | events | as log` (a design's item page of one materialization
  names it: `all | materialization ergostat.unexplained | items | where id = $item | events | as log`). Two forms fail:
  `all | item $item | events` ("events follows blocks (as sources), items or sessions: select them first": `item`
  selects, it does not expand) and `all | items | where id = $item | events` ("items follows one materialization; these
  parts hold 22": select the materialization, or the item, before `items`).
- **`as dynamics` already carries each stock's level over the window** (each stock node's `points`, beside its
  `value`): `spark: level` draws it from the diagram's own answer, with no second query.
- **`as`** names a data shape, never a component. Every shape in the grammar is answered (`as pivot`, `as schema`,
  `as points` and `as response` too: fac1139a4).

### Eleven worked examples, one per common panel

Each passes `check` as a dashboard of `tests/fixtures/model-query`, and its model query answers there (as
`tests/test_page_designs.py`'s `ask` asks it); the words come from the page's address (section 6).

1. **A page's head** (Datasheet, `crumbs: address`), on a goal's page:
   ```yaml
   - panel: datasheet
     size: full
     fit: true
     query: {model: "all | goal $goal | where kind = goal | show name, state, keeps, y, e, acting, stuck at | as document"}
     draw: {layout: row, crumbs: address, kind: goal}
   ```
2. **A list of parts** (Table): every goal here and where its loop is.
   ```yaml
   - panel: table
     title: Its loops
     query: {model: "$system | where kind = goal | show name, state, keeps, r, y, stuck at | sort state | as table"}
     draw:
       columns: [{name: name, title: goal, format: link, to: goal}, {name: state}, {name: keeps},
                 {name: r, title: setpoint}, {name: y, title: now, format: number}, {name: stuck at, title: where}]
       empty: "No goals here yet: nothing is held to a setpoint."
   ```
3. **Facts in a row** (Datasheet, `layout: row`): a budget against its cap.
   ```yaml
   - panel: datasheet
     title: AI today
     query: {model: "all | budget ai-daily | show name, spent, cap | as document"}
     draw: {layout: row, empty: "No AI cap: nothing here runs AI."}
   ```
4. **Time in each state** (Bars, median solid and 90th lighter), on a materialization's page:
   ```yaml
   - panel: bars
     title: Time in each state
     query: {model: "all | materialization $materialization | states | show items now, median stay, p90 stay | as table"}
     draw: {category: state, range: [median stay, p90 stay], format: duration, columns: [items now]}
   ```
5. **Levels over time** (Time chart, stacked): objects in each unfinished state.
   ```yaml
   - panel: time-chart
     title: Objects in each state
     query: {model: "all | materialization $materialization | states | where not finished | show items | as series"}
     draw: {style: stacked, legend: end, empty: "Not measurable yet: no object in this window."}
   ```
6. **Counts over time** (Time chart): events arriving, by source.
   ```yaml
   - panel: time-chart
     title: Events arriving, by source
     query: {model: "$system | where kind = block | events | as series"}
     draw: {style: line, legend: end, y: {clip: outliers}, empty: "No events recorded in this window yet."}
   ```
7. **A goal's response** (Time chart, `mode: response`): r, y, e and u on one time axis.
   ```yaml
   - panel: time-chart
     title: Its response
     query: {model: "all | goal $goal | show r, y, e, u | as series"}
     draw: {mode: response, u: {style: impulses}}
     axis: share
     on: {drag: window}
   ```
8. **What acted** (Spans): the runs of the blocks in a goal's loop, on the same axis.
   ```yaml
   - panel: spans
     title: What acted
     query: {model: "all | goal $goal | where kind = block | runs | as table"}
     draw: {lane: block, start: started, end: ended, label: outcome, still_open: outline, now: true, range: window,
            empty: "No block of its loop has run in this window."}
     axis: share
   ```
9. **A source's events** (Table setting a variable, Log reading it). A `log`'s events language reads a dashboard
   variable or the page's words (`{events: "source == $agent"}`: a block's own events on its page); the model query's
   `events | as log` draws in a Log or a Transcript.
   ```yaml
   variables:
     source: {values: none, default: none}
   panels:
     - panel: table
       title: Your events, by source
       query: {model: "$system | where kind = block | show name, rung, recorded | sort -recorded | as table"}
       draw: {columns: [{name: name, title: source}, {name: rung}, {name: recorded, title: events, format: number}]}
       on: {click: {set: source, from: name}}
     - panel: log
       title: Its events
       query: {events: "source == $source", n: 50}
       draw: {compact: true, empty: "Choose a source above."}
       live: true
   ```
10. **A diagram** (Dynamics, Blocks or Process, by the `as`):
    ```yaml
    - panel: diagram
      query: {model: "$system | as dynamics"}
      draw: {layout: snake, pending: true}
    - panel: diagram
      title: Its states
      query: {model: "all | materialization $materialization | as process"}
      draw: {node: {wip: true, median: true}, counts: true, empty: "No object has entered a state yet."}
    ```

11. **Events per source** (Bars): how many events each source recorded in the window, the first panel most people
    want. A source is a block (its events' `source`), so the model query reads the blocks and their `recorded`:
    ```yaml
    - panel: bars
      title: Events per source
      query: {model: "$system | where kind = block | show name, recorded | sort -recorded | as table"}
      draw: {category: name, value: recorded, format: number, empty: "No source has recorded an event in this window."}
    ```
    The same in SQL, from the `events` view (every event recorded, counted by type and source per minute as it
    arrives, never a read of the record): `select source, sum(n) as n from events where at > :since and at <= :until
    group by source order by n desc`, `draw: {category: source, value: n}`; by type, `group by type`. In PromQL:
    `sum by (source) (increase(ergostat_events_total[$window]))`. Over time, a series a source, as in example 6, or in
    Bars with `reduce: sum` (each bar the series' total over the window, not its last point).

More in the default pages themselves (`ergostat/web/ui/src/lib/designs/current.json`): a transcript
(`all | sessions | where id = $item | events | as log`), a materialization's objects with their fields
(`all | materialization P | items | where state = running | show cost | sort -cost | first 20 | as table`), its definition
(`all | materialization $materialization | definition | as document`, `format: yaml`).

### When to fall back, and how

Fall back to SQL, PromQL or the events language only when the model query cannot say it, and say why in the panel's
`note:` or, in a design, its `why_sql` (v3.json keeps one per panel). What it cannot say yet (v3.json `why_sql` and
revision 4's *Kept out*):

- joins, `by`, `sum` and arithmetic across rows (SQL's job, by design);
- a lane or a label taken from an item's field (`stays` names lanes by state, rows by id);
- a field's part inside `show` (`show review.round`: `field review | show round` is its own rows).

Answered since the owner's approval (2026-11-29): following a relation to the items it names (`follow`), a list or
map field as rows (`field`), the steps the model names (`step`, a value stream's steps) and a materialization's own
readings (`objects`, `open`, `events taken`, `kinds of event`, `fields`, `arrivals`, and arrivals as a series).

How:

- **SQL** reads the stable views (`ergostat/datasources/_itemviews.py`, its docstring says each one's columns):
  - the items: `item_list(id, materialization, state, first, last, entered, events, latest, arrived)` (`first` and `last`
    when its events were recorded; `arrived` and `entered` by their own time, as the spans are), `item_fields(id, materialization,
    field, value)`, `item_spans(id, materialization, state, entered, left, entry, reason)`, `transitions(id, materialization,
    at, from_state, to_state, event, type)`, `item_links`, `item_numbers`, `item_labels`, `item_state_groups`;
  - the counts the index keeps: `events(type, source, at, n)` (events of each type and source in the minute ending
    `at`: every source's arrivals, with no scan) and `materialization_events(materialization, kind, at, n)` (a materialization's
    events each of its kinds of event took, in the minute starting `at`; `kind` null: the events it reads that no
    kind takes), `materialization_steps(materialization, from_state, to_state, n)`;
  - the model's: `model_materializations`, `model_states`, `model_fields`, `model_goals`, `model_contains(system, kind,
    name, ancillary)`; and the forecast's `forecast_*`.

  Filter by `materialization = :materialization`, never a materialization's own view by name. Only SELECT, the views and the
  functions `_itemviews.py` `FUNCTIONS` names are allowed: **`json_each` is refused** (and so is any table-valued
  function), so SQL cannot open a list field into rows: the model query's `field PATH` does (`all | materialization
  $materialization | items | where id = $item | field review.findings | as table`). Every value is **bound**: the window `:since`, `:until`, `:step`; the
  page's words `:system`, `:materialization`, `:item`, `:agent`, `:goal`, `:session`, read from the page with nothing
  beside the text (section 4, *The four sources*): one the page has not is an error naming it, unless the query tests
  `:WORD is null`; a table's `:field`, `:state` null until set; a dashboard variable as `:NAME`, null when "all" or
  none is chosen, so write `(:source is null or source = :source)`. Never splice a value into the text;
  `$NAME` in SQL (outside its strings and comments) is refused by `check` at its line ("write :name") and when asked
  ([Bible 5.2](DESIGN-BIBLE.md#52-parameters-and-the-window)). One SELECT, 10 s, 5,000 rows.
- **PromQL** interpolates `$NAME` escaped for where it stands; the page gives `$window`, `$materialization_metric`,
  `$system_stocks`, `$system_flows`, `$system_blocks`.
- **The events language** (a `log`'s `{events: TEXT}`, with `item`, `system`, `match`, `n` beside it: these narrow
  it): `$NAME`, the page's word of that name (`$agent`, `$item`, `$system`, ...) or a dashboard variable, is a
  constant of its parse, never text; one the page does not have is an error naming it. It reads through the record's
  index, never by scanning the record.
- A preset (`{preset: materialization-schema}`: the page's words it takes, read from the page) before hand-written SQL,
  where one says it.

## 5. Variables, scope and behaviours

A panel's query is bound to (Bible [5.5](DESIGN-BIBLE.md#55-variables-and-behaviours-built-2026-11-29-3543c595f)):

- **the window**: the header's (`:since`, `:until`, `:step`, `$window`), or a brush (B4);
- **the system**: `$system`, the system whose address the page is at (every page has one: "" at the top level, the
  whole model); a query reads it itself, with nothing beside it;
- **the address's words**: `$materialization`, `$item`, `$agent`, `$goal` on the pages of one thing (section 6); a word
  the page does not have is an error naming it, never the whole model;
- **the dashboard's variables**: `$NAME`, declared under `variables:`;
- **repeat-by**: `$row`, in each copy of a repeated panel.

```yaml
variables:                      # at most 8; never since, until, step, window, system, row, n, offset, q, sort, at
  source:
    title: source
    values: {sql: "select distinct value from item_fields where materialization = 'ergostat.unexplained' and field = 'source'"}
    default: all                # all, latest, first, none, or a value; kept in the address as var-source=VALUE
                                # (latest and first: the first value its values, or the panel that sets it, offers:
                                #  first for a list's first row, the one waiting longest)
  session: {values: none, default: none}       # set only by a panel's click
```

A model query reads a variable as one value (a part or a name). When the variable is `all`, or none is chosen,
`where PROP = $NAME` (and `PROP ~ $NAME`, or `$NAME` in an `in (...)`) filters nothing, so "all or one" is one model
query: `all | materialization ergostat.unexplained | items | where source = $source | as table`. Anywhere else such a
variable has no one value and is an error (`!= $NAME`, `not ... = $NAME`, `keep $NAME`, `goal $NAME`); a Log or a
Transcript whose query names a variable with none chosen waits ("Nothing chosen yet") rather than ask.

The behaviours (a component lists those it has; checked at load):

| | behaviour | YAML | on |
|---|---|---|---|
| B1 | follow a link (built from the row's kind and id) | `on: {click: link}` | table, stat, bars, spans, diagram, time-chart |
| B2 | set a variable; a second click clears it | `on: {click: {set: session, from: id}}` | the same |
| B3 | open beside the page: the row in the side panel; or, with a panel's id, that panel of the row's page as a dialog | `on: {click: beside}`; `on: {click: {beside: did}}`, a column's `beside: did` | the same; a table's column |
| B4 | brush time: a drag sets the window | `on: {drag: window}` | time-chart, spans, query |
| B5 | shared crosshair | `axis: share` | time-chart, spans, query |
| B6 | fold | the component's `fold` option | document, log, transcript |
| B7 | answer (writes through a named action set, then asks again) | `draw: {answer: inbox}` | decisions |
| B8 | sort, search, page (`:sort`, `:q`, `:n`, `:offset`) | `draw: {sortable: true, search: true, page: 50}` | table |
| B9 | repeat by (at most 24 copies) | `repeat: row` (a component's own rows); `repeat: {by: QUERY}`; `repeat: $VARIABLE` (one with `values:`) | any panel; `row` a component |
| B10 | hover detail | `on: {hover: detail}` (always on) | any |
| B11 | live tail | `live: true` | table, log, transcript |

A table of sessions whose row opens the session's own page (B1), where the Transcript is the main panel (the owner,
2026-11-29: "the obvious answer is go to a session page"); never a Transcript beside the list:

```yaml
- panel: table
  title: Its sessions
  query: {model: "all | where kind = block and name = $agent | sessions | sort -started | as table"}
  draw: {columns: [{name: id, title: session, format: link, to: item}, {name: started, format: time},
                   {name: took, format: duration}, {name: turns, format: number}, {name: cost, format: number, unit: USD}]}
  on: {click: link}
```

One loop per goal (B9), each copy's `$row` its goal's part id:

```yaml
- panel: diagram
  title: The loop
  query: {model: "all | goal $row | as control"}
  draw: {layout: row, values: live, live: true, mark: true, notes: stuck}
  repeat: {by: {model: "$system | where kind = goal | show state | sort state | as table"}}
```

**Rows.** An entry of `panels:` may be a row: a titled group of ordinary panels that folds by its title (each
viewer's fold remembered in their browser; `collapsed: true` folds it until they open it). Rows don't nest. A row
repeated (`repeat: $VARIABLE` or `{by: QUERY}`) draws all its panels once per copy, each copy's panels bound as a
repeated panel's are: `$row` the first column, the answer's other columns by their names (read in SQL as
`:state`; a model query and a word read `$row` alone, which check can know), and for a model query's parts `name` and the part's kind; the title is a template of them. Repeat
a row, not each of its panels, when several panels belong to one thing: repeated one by one, all the loops come first
and then all the responses. v2's Goals, a goal a row, its loop beside its response:

```yaml
- row: "Goal: {goal}"
  repeat: {by: {model: "$system | where kind = goal | show state | sort state | as table"}}
  panels:
    - {panel: diagram, title: The loop, size: m, query: {model: "all | goal $row | as control"},
       draw: {layout: row, values: live, live: true, mark: true, notes: stuck}}
    - {panel: time-chart, title: Its response, size: m, query: {model: "all | goal $row | show r, y, e, u | as series"},
       draw: {mode: response}, axis: share}
```

Use rows sparingly: for a thing repeated (a goal, a source), or to fold a long section away (a materialization's fold
rules). A page of six to twelve panels rarely needs one.

### Dialog, page or side panel (adopted 2026-12-04)

A **dialog** is one panel of another page, shown at the right edge of the page you are on without leaving it (the
Bible's B3 with a panel: [dialogs.md](bible/proposals/dialogs.md)): by reference, `{beside: ID}` naming a panel the
row's page already has, in the address as `dialog=` (never a path: Back closes it, a refresh or a shared link reopens
it), with *Open as a page* and × in its head. When a click opens what, one test, in this order:

1. **A page** (navigate; B1) when you are **going to a thing**: you click its name or its row; it is an object (an id,
   a history); you might come back to it or share it; or it needs more than one panel. **Lists of objects always
   navigate.**
2. **The side panel** (B3, `on: {click: beside}`) when you ask **what is this part of the diagram**: since 2026-12-05
   (the owner: "yes, it should be configurable"), the default dashboard of its **kind of part** (`pages: part-gap`,
   `part-stock`, `part-flow`, `part-process`, `part-sum`, `part-valve`, `part-controller`, `part-sensor`,
   `part-sampler`: lib/designs current.json, or the project's own `pages: part-KIND:`), its panels reading `$slice`,
   the part and what is next to it (blockdiagram.py `part_pages` says which page and slice each node of the Blocks
   view opens; components/diagram/PartDetail.tsx `opensOf` the Dynamics view's), drawn with `density: compact`
   (panels packed close, each drawn whole at the panel's width). A part no page answers yet (a system, a collector, a
   bus, a cloud) keeps the side panel's own code. Where dialogs on a diagram are opened from.
3. **A dialog** (B3 with a panel) only when **all three** hold: (a) **one panel** of some page answers it; (b) the
   place you are reading **holds state you would lose** and still matters while you look (a diagram's pan, zoom and
   live values; the Query page's result; a long table scrolled to a row); (c) it is **about one value or one part** on
   that place (a cell, a node, a field), not the place's main subject. Fail any one: navigate. Never a dialog of a
   panel **on the page it is opened from**: that is a missing variable (B2), and `check` refuses it.
4. **Never a dialog:** a decision (the Inbox), a confirmation, editing configuration (the panel editor is a modal
   tool), a list of objects, anything you would bookmark.
5. **Always a way out:** Cmd, Ctrl or Shift click navigates instead; every dialog's head has *Open as a page*.

| Where | Click | Opens | Rule |
|---|---|---|---|
| Blocks, Dynamics, Process | a node, a valve, a stock | the side panel | 2: what is this part |
| a resident's side panel (a block's, or the valve it fills) | *Open its chat* | **dialog**: the agent page's `chat` | 3: one panel; the diagram is the state; about this node |
| the side panel | *Its page*, *Now*, *Its runs* | page | 1: going to the agent; *Now* is its page's first screen |
| the agent page | its own `chat` panel | in place (a panel) | 3: never a dialog of the page's own panel |
| a block's runs table | the row, its time | page (the run's trace) | 1: an object; its trace is several panels |
| a block's runs table | the `did` cell | **dialog**: the run page's `did` | 3: one panel about one value; the list keeps its scroll |
| a run's or an episode's trace | *Woken by*'s commander, *Produced*'s items | page | 1: following a chain of objects |
| a run's *Its output* | *Show all 212 lines* | in place (B6 fold) | more of the same panel |
| an item's page | a field's value | B2: a variable the page's `lineage` table filters by | 3: the panel is on this page already |
| a table of items elsewhere | a field's value | **dialog** (later): that item page's `lineage` | 3: one panel, about one value |
| the Inbox | an entry's verbs | in place (C12 answers) | 4: a decision is never a dialog |
| the Inbox | an entry's evidence | **dialog** (later): the goal page's `loop` | 3: one panel, beside the question |
| the Query page | an id in the result | page | 1: the query is in the address (`q=`) |
| a table of sessions (any page) | a row | page (the session) | 1: never a transcript beside the list |

```yaml
- name: Its runs                     # the agent page's: the row goes to the run's page, the did cell opens beside
  query: {model: "all | where kind = block and name = $agent | runs | as table"}
  on: {click: link}
  draw:
    columns:
      - {name: id, title: when, format: link, to: item, text: "{started|ago}"}
      - {name: did, none: "", beside: did}
```

The dialog is as wide as its panel's size (`s` 420 px, `m` 560, `l` and `full` half the window), the page keeping at
least 560 px; narrower, and on a phone, it takes the whole width under the header. It is flat (a hairline at its
left, no shadow, nothing dimmed), a landmark, not a modal: focus goes to its title (to the box, for *Open its chat* on
a wide screen) and back to what opened it. Escape closes the innermost first: a menu, the panel editor, a send box
with words in it (blurred, the words kept), then the dialog, then the side panel. The browser tests
(tests/test_react_dialogs.py) name the rule each use follows.

## 6. Page designs

### Where a page's configuration goes

- **The owner's own pages** are in the model's YAML, `dashboards:` (Bible
  [appendix A](DESIGN-BIBLE.md#appendix-a-where-configurations-live)). A dashboard named as one of ergostat's pages
  (`overview`, `diagrams`, `goals`, `agents`, `events`, `inbox`) replaces that page for its system; one with
  `page: agent | goal | item | materialization` draws in place of that page; `nav: true` (or its link's words) puts it in
  the nav bar. A materialization's own: `materializations: P: dashboards: {list, show}`. The in-page editor's Save writes here.
  **The owner's own dashboard always wins** over any design's default.
- **The project's own pages** are in the main `ergostat.yaml`, `pages:` (SPEC §4f, *The project's own pages*): one
  entry per page name (`pages` below), the same shape as a design's `pages`, panels as the YAML writes them, without
  `id`s. Each is drawn wherever that page is (every system's Overview, every materialization's list, every item), over
  whichever design is chosen, and under the owner's dashboards for one system or materialization. Precedence when a page is
  drawn: the owner's dashboard for this one > the project's `pages:` > the chosen design's page (its `items` page for
  that materialization, then its `pages`) > `current`'s. The in-page editor's second Save button (*Save for every overview in
  this project*, *... every materialization's list*, *... every item of every materialization*) writes here; edit mode says which
  level the page is drawn from and has **Revert to the design's**. **One item's own page** (SPEC §4f): an item's page
  (an agent's and a goal's too) has a third Save, *for this item only*, kept under its materialization by the item's key
  (`materializations: P: dashboards: items: KEY:`; a built-in's, `pages: ergostat.agent: items: NAME:`), drawn first of all
  for that item alone; **Revert** drops it to the next level. **Every item of a kind** (SPEC §4f): an item whose key
  leads with a kind (an Inbox entry's `change/KEY`) has a Save between those two, *Save for every change entry*, kept
  by the kind (`materializations: P: dashboards: kinds: KIND:`; a built-in's, `pages: ergostat.inbox: kinds: change:`) and
  drawn under the item's own, over the materialization's `show:` (a built-in's under `pages: ergostat.inbox: show:`, *Save
  for every entry*). **This is how a design is iterated by hand**: edit
  the generic pages in your own project until they look right, then **Copy as a design** (edit mode) gives the JSON of
  `pages:` in a design's file shape (`about`, `pages`, `items`, ids added) to propose as a built-in set.
- **ergostat's built-in defaults** are sets, the page designs: `current` (today's, every page: `current.json`) and
  `v1` to `v5` (Story 1's directions), each configuration only and each the same kind of thing, a JSON file in
  `ergostat/web/ui/src/lib/designs/`. No page's panels are written in code. A default edited on the page is copied
  into the owner's YAML on Save (the Bible's D5), and from then on the owner's wins.

### A page at a system's level

Every address is read in a system (SPEC §4f, *Addresses*; `spec/routes.py`): `/overview` is the top level's
Overview, `/factory/overview` the system `factory`'s, `/factory/intake/overview` its subsystem's; `/factory` leads to
its Overview. Every page binds `$system` to the system its address is in (`""` at the top level: the whole model), so
one configuration serves every level when its queries read `$system` (`$system | where kind = goal | ...`; SQL's
`:system`, nothing beside it).

- **An owner's page for one system**: a dashboard written in that system, either with `system: NAME` in it or in a
  file whose `defaults: system:` is NAME (the dashboard is then `NAME.DASH` model-wide). It is at `/NAME/DASH`; named
  as a default page (`overview`, `diagrams`, `goals`, `agents`, `events`, `inbox`) it replaces that page in that
  system only; named as a materialization the system contains, it is that materialization's list there. `nav: true` puts it in
  that system's nav bar. A dashboard with no system and in a file with none is the top level's.

  ```yaml
  dashboards:
    overview:                 # /factory/overview (and /factory): factory's Overview, no other system's
      system: factory
      title: Factory
      panels:
        - {panel: table, title: Its loops,
           query: {model: "$system | where kind = goal | show name, state, stuck at | as table"},
           draw: {columns: [{name: name, title: goal, format: link, to: goal}, {name: state}, {name: stuck at}]}}
  ```

- **What a design may address**: only the page names (`pages`, below) and one materialization's item page (`items`). A
  design's `overview` is every system's Overview (the top level's and each subsystem's), its queries told apart by
  `$system`; a design cannot give one system a page of its own, add a new address, or put a page in the nav bar.
  Those are the owner's dashboards (above).

### How a design set is written

A set is one JSON file, `ergostat/web/ui/src/lib/designs/NAME.json` (`current.json`, the only one since 2026-12-05), wrapped by
`NAME.ts` and listed in `index.ts` (`DESIGNS`, `SETS`):

```jsonc
{ "about": "one line: what this direction puts first",
  "why_sql": { "PAGE.PANEL-ID": "what the model query cannot say here" },
  "pages": { "PAGE": { "title": "...", "variables": { ... }, "panels": [ { "id": "...", "panel": "...", ... } ] } },
  "items": { "MATERIALIZATION": { "title": "...", "panels": [ ... ] } } }
```

- **`pages`** keys are the page names (`lib/pages.ts` `PageName`): `overview`, `diagrams`, `goals`, `agents`,
  `events`, `inbox` (each binds `$system`), and the pages of one thing: `agent` (`$agent`, `$item`), `goal` (`$goal`,
  `$item`), `materialization` (`$materialization`), `item` and `session` (`$item`). A set may leave a page out; today's
  (`current.json`'s) is drawn there. `current` has every page: change today's page there.
- **`items`** gives one materialization's items a page of their own (`ergostat.unexplained`), drawn in place of the item
  page (binds `$item`).
- Each panel is a dashboard panel as the YAML writes it, with an `id` unique in its page. A page that opens with a
  Datasheet drawn with `crumbs:` draws no title of its own (`index.ts` `headed`).
- **Which set a viewer sees:** `current`, the only one. The alternative sets v1 to v5, the header's Design select
  and `?design=` were removed (owner, 2026-12-05: "focus on model query, remove other dashboards"); a project's
  `page-design: vN` is a finding (`removed-page-design`) and `current` is drawn.
- **It is checked as the model checks an owner's dashboards:** `tests/test_page_designs.py`
  (`test_a_designs_dashboards_are_what_the_model_checks`) loads each page as a dashboard of the fixture model; its
  `DESIGN_PAGES` lists the pages and item pages each set defines (update it with the set). Each set has a browser
  test: the page smoke suite, `tests/test_react_pages.py`, and each page's own `tests/test_react_*.py`.
- The JSON is part of the page's bundle: after changing it, `npm run check` and `npm run build` in `ergostat/web/ui`
  and commit the build (`ergostat/web/ui/README.md`).
- A new set also touches code: `DESIGNS` in `index.ts` and in `spec/dashboards.py`, `DESIGN_WORDS`, `SETS`,
  and the tests that pin them. Only when the owner asks for one.
- **Rebasing.** The built bundle (`ergostat/web/static/app`, its files named by their hashes) conflicts on every
  rebase over someone else's UI change. Never hand-merge it: resolve the sources (`ergostat/web/ui/src`, the
  designs' JSON), then `npm run build` in `ergostat/web/ui` (it empties and rewrites `static/app` from the resolved
  sources), `git add -A ergostat/web/static/app` and `git rebase --continue`. Each commit of yours that holds a
  build conflicts again, so squash a design's commits into one before rebasing. After the rebase, `npm run check`,
  the build again and the design's tests: the committed bundle must be what the sources build.
- **A test may pin an option as not built** (`tests/test_process_map.py`: `"source" not in kinds["diagram"]["draw"]`).
  When an option is built at the owner's word, update that test with it; it is not a failure to work around.

### A minimal complete page

A materialization's page in a design (`"pages": {"materialization": ...}`); the same panels, without the `id`s, are an owner's
dashboard with `page: materialization`, and pass `check`:

```json
"materialization": {
  "title": "A materialization",
  "variables": {"state": {"values": "none", "default": "none", "title": "state"}},
  "panels": [
    {"panel": "datasheet", "id": "head", "size": "full", "fit": true,
     "query": {"sql": "select 'materialization' as kind, :materialization as name"},
     "draw": {"crumbs": "address"}},
    {"panel": "diagram", "id": "states", "title": "Its states", "size": "full",
     "note": "objects in each now; the moves between them in the window",
     "query": {"model": "all | materialization $materialization | as process"},
     "draw": {"node": {"wip": true, "median": true}, "counts": true, "empty": "No object has entered a state yet."}},
    {"panel": "bars", "id": "stays", "title": "Time in each state", "size": "m", "fit": true,
     "query": {"model": "all | materialization $materialization | states | show items now, median stay, p90 stay | as table"},
     "draw": {"category": "state", "range": ["median stay", "p90 stay"], "format": "duration", "columns": ["items now"]},
     "on": {"click": {"set": "state", "from": "state"}}},
    {"panel": "time-chart", "id": "levels", "title": "Objects in each state", "size": "m",
     "query": {"model": "all | materialization $materialization | states | where not finished | show items | as series"},
     "draw": {"style": "stacked", "legend": "end", "empty": "Not measurable yet: no object in this window."},
     "axis": "share", "on": {"drag": "window"}},
    {"panel": "table", "id": "objects", "title": "Its objects", "size": "full", "fit": true,
     "query": {"model": "all | materialization $materialization | items | where state = $state | show id, state, last | sort -last | first 50 | as table"},
     "draw": {"columns": [{"name": "id", "title": "object", "format": "link", "to": "item"}, {"name": "state"},
                          {"name": "last", "title": "last moved", "format": "ago"}],
              "empty": "No object here yet.", "sortable": true},
     "live": true}
  ]
}
```

The table filters by "all or the state clicked" in the model query itself: with no state chosen, `where state =
$state` filters nothing (section 5).

## 7. Before calling a page done

1. **`check` passes.** The configuration loads with no error: `uv run ergostat check -C DIR` for an owner's
   dashboards; `uv run python -m pytest -q tests/test_page_designs.py` for a design.
2. **See it live, with AI off.** Never spend the owner's AI budget to test: never `ai: true`, never run a drafter,
   reviewer or modeller to fill a page. Two ways, each on a free port of its own (never 8790, the owner's):
   - **Modelling's pages: the seeded fixture.** `uv run python scripts/story1_serve.py --port 8931` builds "Story 1
     at 15 minutes" (`tests/fixtures/story1`: the four AWS simulators' 18k events, the unexplained-events items
     modelling raised, three model changes, two drafter sessions with their transcripts, fifteen minutes of stock
     readings) in a new temporary folder and serves the page alone: no block runs and no AI is called. It prints the
     page's address when it is ready (a few seconds) and stays up until stopped (Ctrl-C, or kill it by its port). Use
     it for every page the mockups show: the Overview, an unexplained-events item, a model change, a session, the
     Inbox, a materialization, the Diagrams. Its record stands still: what it shows is the mockups' moment.
   - **The collectors live: a copy of `examples/aws-sim`.** For what moves (arrivals, live tails, a window that
     slides), with a home of its own:

     ```sh
     D=SCRATCH/aws; H=SCRATCH/home; mkdir -p $D $H
     cp examples/aws-sim/*.py $D/
     sed 's/ai: true/ai: false/' examples/aws-sim/ergostat.example.yaml > $D/ergostat.yaml
     ERGOSTAT_HOME=$H uv run ergostat check -C $D
     ERGOSTAT_AI="python3 route_ticket.py" ERGOSTAT_HOME=$H uv run ergostat run -C $D --port 8823   # (the router's free stand-in)
     # ... look (below) ...
     ERGOSTAT_HOME=$H uv run ergostat run -C $D --stop           # always, when done
     ```

     The four collectors record about 6 h of backfill in the first seconds, then events every 10 s. With drafting
     off, modelling's pages stay empty here: look at them on the fixture.

   An empty panel must still read right: its `empty:` words, in grey, never as failing.
3. **Screenshot each page at 1280 wide, in light and in dark**, with `scripts/walk.py` (docs/DEVELOPMENT.md,
   *Looking at a running page*). `--size 1280x900` sets the viewport (width x height; 1440x900 when not given). A
   shot is the viewport; `"full": true` is the whole page, however long: the page scrolls inside its own box, which
   `walk.py` unrolls for the shot and puts back after. The header's theme button (`#when
   button[data-theme-choice]`) steps Auto, Light, Dark; `{"dark": true}` sets the system's scheme, which Auto
   follows. 

   ```sh
   uv run --with playwright==1.63.0 python scripts/walk.py --size 1280x900 --shots SCRATCH/shots \
     '[{"goto": "http://127.0.0.1:8931/overview"}, {"wait": 8000}, {"shot": "overview-light.png", "full": true},
       {"click": "#when button[data-theme-choice]"}, {"click": "#when button[data-theme-choice]"},
       {"wait": 1000}, {"shot": "overview-dark.png", "full": true}]'
   ```

   Look at every shot: against the mockup (every box there, in its order, with its words), against section 2's look
   and words, and for what overlaps, is cut short or reads as failing. `walk.py` ends with the console errors and
   failed requests: both must be 0.
4. **A browser test per page**: it opens the page with no page errors and its main panels there
   (`article.panel[aria-label="TITLE"]`), as `tests/test_react_page_designs_v3.py` does, seeded like its `site`.
   Run it under the watchdog: `uv run python scripts/suite_watch.py -- uv run --with playwright==1.63.0 python -m
   pytest -q tests/test_react_page_designs_v3.py`.

### Every page is laid out by the solver

Every page that shows panels is laid out by the page solver (`ergostat/web/ui/src/lib/layout`): the dashboards, the
Overview, Goals, Agents, Inbox, /diagrams (its one diagram is solved too, trivially), the item, goal,
agent and materialization pages, a saved query's page, a part's detail in the side panel, and the Query page's answer and
slice view. There is no switch and no page key for it (the owner, 2026-12-06: "i think we should just always use the
solver, we dont need a config anymore, not just dashboards or whatever"). A page's YAML (or a design's JSON) still
writes its panels, rows, sizes and order: those are preferences the solver weighs (invariant 14), never a layout it
must keep. While a dashboard is being edited in place, the page is the YAML itself, so its preferences can be arranged
by hand; Save keeps them, and the page drawn after is solved from them. A panel the YAML gives that is not on the
solved page is either folded (under "More on this page", one click away) or left out with a reason, which the explain
view says (below).

### The page's environment variables

Switches kept in the browser's localStorage and read like environment variables (the owner, 2026-12-06), all listed
in one place, `ergostat/web/ui/src/lib/env.ts`; a new switch is added there and here, never read ad hoc. Set one in
the browser's console, e.g. `localStorage["ergostat.explain"] = "on"`, and reload.

| variable | values | what it does |
|---|---|---|
| `ergostat.explain` | `on`, `drawer`, `notes` | the solver's explain view on every page it lays out: the overlay, the overlay with the detailed tables open, or only margin notes (unset: off); below |
| `ergostat.layout-bare` | `1` | the experiment's base query alone: no panel the YAML gives, only what the solver takes from the query |
| `ergostat.solver.scoring` | `currency`, `validated` | the solver's scoring mode, for experiments and the judging page (unset: weighted) |
| `ergostat.solver.backend` | `clingo`, `z3`, `search` | (prototype, branch `solver-backends`) what solves the page: the constraint model by clingo in the page, or by Z3 in the page when it is cross-origin isolated (`ERGOSTAT_ISOLATE=1`) else on the server (the extra `solver`); its layout drawn when it comes (unset or `search`: today's search); docs/solver/proposals/solver-backends.md |

### Why the solver laid a page out so (explain)

A page the solver lays out can say why each panel is on it and where it is: every page that lays out panels (the
dashboards, the item, goal and part pages, and the Query page's slice view, whose sections are the candidates the
solver took from the query). Turn it on with the page's environment variable `ergostat.explain` (below): `on`, or
`drawer` to open the page-level explanation at once; Alt+Shift+E outside a text field toggles it. `?explain` in an
address (`?explain=drawer`, `?explain=0`) only sets the variable once. It is an inspection tool, like the browser's
devtools: drawn over the page, never a panel kind, never on a dashboard (`ergostat/web/ui/src/inspect/`; the trace is
`lib/layout/trace.ts`). Explain moves the page down a little to make room for its notes, never its order or sizes.

What it shows (`ergostat.explain` = `on`):

- **The overlay**: a layer over the whole page, the page washed pale beneath it (Esc hides it; its handle at the
  window's foot brings it back). Above each panel's own box, a one-line tab (the panel itself stays in view), the
  whole callout on hover or focus: why it was chosen (the question it answers, its
  worth), what it **serves** and what it **costs**, term by term in plain words with the term and model behind each
  ("covers the question ... (coverage, M8) +1.0", "scroll: the page is longer (length, M6) 0.9"), the filters it
  writes or reads, what placed it, what the eye models say of it (its share of the first 3 s, M1; when it is first
  looked at, M2, in words: "likely seen in the first 2 seconds (about 5 looks)", "1 in 7 readers would miss it in a
  15-look glance", the raw numbers on hover), and the reader-model terms that name it. Each box is shaded by M1's share of the first glance, and
  M2's likeliest gaze path is drawn as numbered stops. A summary card at the top right gives the page's qualities as
  the models see them, grouped as eye tracking, psychology, behaviour and design: each term's value, unit and status
  (placeholder, proposed, component-validated, admitted), and whether it votes. Only voting terms choose the layout;
  the rest are shown so nothing looks more scientific than it is. "Eye models not yet in" when they are absent.
- `ergostat.explain` = `notes` draws only the thin margin notes below, without the overlay.


- **Over each panel, a margin note** in grey: its headline always, the rest on hover or focus. `worth +1.5: a question
  answered +1.0 · answers: Its work done` means the page scores 1.5 worse (in the solver's demerits, lower is better)
  with the panel folded or taken off and the rest laid out again nearby, mostly because of the term named. Hovering
  says what it answers, the terms it buys and what it costs (`it costs the page's length 0.5`), the terms that put it
  at its place (what a place later or earlier would cost), and what another width would cost.
- **`low value (+0.1): not a reason to comment on it`**, in italic with a dashed outline: the panel is there for little
  reason (under 0.25), and the note says why it is kept anyway (the YAML gives it, a hard rule, the layout is the one
  last searched here laid out again). Judge the page without it.
- **In the console**, a collapsed group: the score by term (value, weight, contribution, the term's own words), a
  group per panel with each counterfactual's terms, the panels not on the page and why, the runner-up layouts. The
  whole trace is `window.__ergostatLayout.trace`.

- **The page-level explanation**: the "Why this layout" button at the window's bottom right (or `ergostat.explain` =
  `drawer`):
  the score by term with what each counted, every panel's worth and the terms that placed it, the panels not on the
  page and why (nothing to draw, folded, not added: with what having it would cost), the runner-up layouts and how
  they differ, the page as its YAML prefers it (its rows, sizes and order as written, scored by the same terms), and the
  page's questions with what answers them.
- **Screenshots**: `scripts/layout_explain_shots.py URL OUT --drawer` (light and dark, and the trace). The judging
  work (`scripts/page_judge`): `gen.py --explain` shoots each solved variant a second time with the notes on, and the
  judging page offers "why the left was laid out so" only after the pair is picked; its server refuses an explained
  shot before then, so the notes never bias a pick.

How to read the numbers: each is a counterfactual, the score of the best nearby layout without the panel (or with it a
place later, or at another width) less the chosen one's, broken down by term. A search solver's path is not a reason;
this is. "Where it was last time" (stability) is left out of every counterfactual: it says where a panel is, not why
it is worth its place. A panel's value is mostly "what the YAML gave" (its importance) when the YAML gives it, and "a
question answered" when the solver added it from the page's query. A wrong-looking value is traced to a fact or a rule
(invariant 14), never fixed on the page.

## 8. When configuration cannot do it

Stop. Never write a new component, a new `.tsx` under `components/`, or an endpoint a panel would call
([Bible 4.2](DESIGN-BIBLE.md#42-when-to-stop-and-think-about-design-instead-of-code)).

1. Try again: another component the shape allows (§3), another option, a preset, a model query with another expand
   step, SQL as the fallback.
2. If one **option** on an existing component would do it, say so: that is ordinary reviewed code, not yours to add
   while designing.
3. If it needs a new **component** or **shape**, write the proposal by [Bible 4.4](DESIGN-BIBLE.md#44-proposing-an-addition-to-the-bible)
   (`docs/bible/proposals/NAME.md`: what was tried, the shape, the options, two uses, the cost); someone else reviews
   it and the owner decides. Until then the page goes without it, and the mockup says what is missing.
4. If the data is in no store, ask first whether it should be an object (a materialization folded from events) or a model
   view; never a JSON file, a log line or a view stitched from several stores.

### What configuration can't do yet

Asked for by the designs built so far (v4, v5) and not built: none of these is an option, a reading or a view today,
so do not write them; name the one you need in the mockup's proposals instead. Each would be ordinary reviewed code,
decided by the owner.

- **A moving-range reading on blocks**, for a `sparkline`'s `range` (its natural process limits beside its events a
  step).
- **A level and a trail on the dashboard's title row**: a page's own title has neither; only a Datasheet head
  (`crumbs: address`, `trail`) does.
- **The alarm summary in the header**: the header holds no panel; alarms are read on a page (`show alarm`).
- **A table link `to: system`**: a `link` goes to item, materialization, agent, goal or path only.
- **A question line above a panel's title** (the panel's frame has `title`, `note` and `says`, all under or as the
  title).
- **A `materialization_residual` view**: no SQL view counts the events a materialization read and could not key, or refused.
- **`controls` that keep `draw` options**: a diagram with `controls: true` draws the address's diagram with its own
  controls and ignores `draw:`.
