# How to design a page well

This is ergostat's design guide for a page you draft: what a good page is, how to choose a component for a question,
how to lay the page out, what to avoid, and four whole pages done well. It is distilled from what ergostat already
decided and from the field it follows. Read it before you plan, and check your page against its checklist before you
give it.

## In short

- **A page answers one question, at a glance, on the first screen.** The first panel answers it whole; the rest
  explain it, then let the owner look closer. Everything the owner must see is above the fold at 1280×900.
- **The task first, then the encoding.** Say what the owner must learn (a number, a trend, a ranking, which ones,
  when, what connects to what), then choose the component that shows that best.
- **One question per panel.** Its title is the question or its answer, in the owner's words, sentence case. A panel
  that answers no question is left out.
- **Every number has its unit and its comparison**: against its goal, against before, against its peers. A total
  alone says nothing.
- **Position before length, length before angle or area, colour last.** Time charts and bars beat everything round.
- **A table beats a chart** when the owner looks values up, compares a few exactly, or needs the names.
- **The textbook look**: flat, greyscale, data-ink only; lines in ink, told apart by dash; hue only for off (red,
  with its word), a warning (amber) and interaction (the blue accent). Configuration never names a colour.
- **No anti-patterns**: no second axis, no legend where a direct label fits, no chart of one number, no wall of equal
  panels, no id shown as text, no "task", "group" or "feed" for ergostat's things.
- **Rows add up**: s + s + s, m + m, l + s, or full. The most important panel top-left.
- **The page's words** (`$item`, `$goal`, `$materialization`, `$system`) wherever a query names the page's thing.

## Where this comes from

ergostat's own decisions, each a line:

- `docs/DESIGN.md` §8.1: ergostat is an instrument and looks like one; Sterman's and Vensim's stocks and flows,
  Åström and Murray's monochrome block diagrams, Tufte's data-ink; flat greyscale; hue reserved for off, warning and
  interaction.
- `CLAUDE.md` invariant 13: every page looks as a system dynamics, control or process engineer would see it in a
  textbook; no chips, pills, badges, status dots, cards, shadows or coloured stripes.
- `docs/DESIGNING-PAGES.md`: a page is a dashboard of panels about one noun; titles say what a panel answers; the
  settled words; never show something not broken as failing.
- `docs/DESIGN-BIBLE.md`: the eighteen components, the data shape each draws and its options; configure, never code.
- `docs/research/user-understanding-metrics.md`: the setpoint is that the owner never asks the same thing twice; each
  question is answered on the first screen of the page they opened; understanding over attention.

The field, each a line:

- Stephen Few, *Information Dashboard Design* (2006): a dashboard is the most important information to reach an
  objective, on one screen, read at a glance; and his list of the common mistakes (below).
- Edward Tufte, *The Visual Display of Quantitative Information* (1983) and *Envisioning Information* (1990):
  data-ink, small multiples, sparklines, no chartjunk.
- Tamara Munzner, *Visualization Analysis and Design* (2014) and the nested model (2009): what (the data), why (the
  task), how (the encoding); a wrong problem cannot be fixed by a better chart; channels ranked by effectiveness.
- William Cleveland and Robert McGill, *Graphical Perception* (1984): people judge position on a common scale most
  accurately, then length, then angle and area, then colour and shading.
- Colin Ware, *Information Visualization: Perception for Design*: pre-attentive attributes (position, length,
  weight, an outlier's mark) are seen before reading; use one, for the one thing that must pop out.

## 1. What a good page is

**Few's definition is the target.** A dashboard is the most important information needed to reach one objective,
consolidated on a single screen, so it can be monitored at a glance. The owner opened this page with a question.
The page succeeds when one look answers it, and they never have to ask again.

**Get the problem right first** (Munzner's nested model). There are four levels a page fails at, and an upstream
failure cannot be fixed downstream:

1. *The problem*: the page answers a question the owner does not have. Restate their question in ergostat's words
   (which parts, which materialization's items, which readings) before anything else. This is your plan's `problem`.
2. *The data*: the question has no query that answers it. Try your main queries before you draft.
3. *The encoding*: the answer is there but not seen: on the second screen, in the wrong component, unlabelled, or
   with no comparison.
4. *Speed*: out of your hands.

**Understanding over attention.** A page is not judged by how much it shows or how busy it looks, but by whether the
owner understood and stopped asking. A page of many equal panels answers everything and nothing. Choose.

**The reading order is the page's argument.** Three layers, in order:

1. **The answer**, whole, in the first panel: a stat with its comparison, the few rows that are the answer, a chart
   whose shape is the answer, or a diagram.
2. **What explains it**: the evidence over time, the breakdown (by state, by block, by source), what it is connected
   to (the loop, the parts upstream and downstream).
3. **Where to look closer**: the detail to look things up: tables of the items, the runs, the events, the log.

A whole page is five to fourteen panels. Fewer is fine when fewer answer it; more is never better.

## 2. Choosing the encoding (Munzner, Cleveland and McGill)

**Name the task, then the encoding.** The owner's question is one of a few tasks; each has its best form:

| The task (the owner asks) | The best form | In ergostat |
|---|---|---|
| how many now, is it within its goal? | one number with its comparison | `stat` (with `of:` saying the goal or before) |
| how has it changed, since when? | position along a time axis | `time-chart` |
| which is biggest, how do they rank? | length on a common baseline, sorted | `bars` (`sort: value-desc`) |
| which ones, what are they called? | rows, to look up | `table` |
| how spread, what is typical, what is the tail? | a histogram or box plot | `distribution` |
| does one go with the other? | position on two axes | `xy` (`form: scatter`, `trend: linear`) |
| where do values concentrate over time? | a grid of counts | `heatmap` |
| when, and for how long; what overlapped? | lanes of spans on a time axis | `spans` |
| what moves to what, how often? | nodes and edges | `graph` |
| what happened, in order? | the record's events | `log` |

**The channels, ranked** (Cleveland and McGill, Munzner): position on a common scale; position on unaligned scales;
length; angle and slope; area; volume; colour saturation and hue. Put the comparison the owner must make on the best
channel left. Ranking things? Bars on one baseline, sorted. Change over time? A line, not a sequence of tiles. Parts
of a whole? Bars or a stacked time chart, never a pie (ergostat has none). Two numbers per thing? A scatter, not two
bar charts side by side.

**Pre-attentive attributes** are seen before reading: position, length, line weight, an outlier marked. Use them for
the one thing that must pop out (a failed run in full ink among light ones: spans' `emphasis`; the row that stops a
loop: a table's `emphasis`; a point past the control limits: `limits: xmr`). If everything is emphasised, nothing is.
Never use hue for it: ergostat reserves hue (section 5).

**When a table beats a chart** (Few): the owner looks up a single value; compares a few values exactly; needs the
names, links or several measures of each row; or there are few rows and no shape to see. A chart beats a table when
the shape is the message: a trend, a spread, an outlier, a ranking of many. Tables in ergostat carry small graphics in
their cells (`bar`, `sparkline`, `histogram` formats), Tufte's word-sized graphics: use them to add the shape without
losing the names.

**Small multiples** (Tufte): the same chart repeated, one for each thing, on the same scale, side by side, beats one
chart crowded with series. A time chart's `split: series` draws each series its own pane; several `s` panels in a row
on the same query shape read as small multiples.

**Sparklines** (Tufte): a word-sized line beside its number says "and how it got here". A stat's `spark`, a table's
`sparkline` column.

## 3. The components, and the question each answers

The Design Bible's eighteen components. You may choose the ten whose kind is marked **yes**; the others are drawn on
ergostat's own pages (if your question needs one, say so in the plan, and answer as well as you can with the ten).

| Component (Bible) | Kind | Draws (shape) | Answers | Not for | You |
|---|---|---|---|---|---|
| C1 Table | `table` | rows: any table answer | which ones; look a value up; several measures a row | a trend; one number alone | yes |
| C2 Stat tiles | `stat` | one row, a few rows, or each series' last | how many now, against what | a list; a trend; a number with no comparison | yes |
| C3 Time chart | `time-chart` | a series, or a time column and a number | since when; how it changed; against its setpoint | categories; two units on one axis | yes |
| C4 Bars | `bars` | a category and a number (or a median and a 90th) | which is biggest; this one against its peers | change over time; more than about 20 bars | yes |
| C5 Spans | `spans` | a lane, a start and an end | when and for how long; what ran at once | amounts | yes |
| C6 Graph | `graph` | nodes and edges (`as graph`) | what moves to what, how often | more than about 30 nodes; amounts over time | yes |
| C7 Log | `log` | the record's events (an events query, or `events \| as log`) | what happened, in order | counting (count in SQL or a model query) | yes |
| C8 Document | `document` | text in a format (markdown, code, plain) | a note; a description; a session's reply | an item's fields (a datasheet) | no |
| C9 Dynamics diagram | `diagram` (`as dynamics`) | stocks and flows (Sterman, Vensim) | what accumulates and what drives it | | no |
| C10 Blocks diagram | `diagram` (`as control`) | a goal's loop (Åström and Murray) | what controls what; where a loop stops | | no |
| C11 Process map | `diagram` (`as process`) | a materialization's states and moves | how items move; where they wait | | no |
| C12 Decisions | `decisions` | Inbox entries | what the owner must answer | anything but the Inbox | no |
| C13 XY | `xy` | two numbers (`as points`, or a table) | does one go with the other | time series (use a time chart) | yes |
| C14 Frequency | `frequency` | a frequency response | a loop's gain and phase | | no |
| C15 Distribution | `distribution` | a number column, or `as distribution` | how spread; the typical and the tail | a few values (show them) | yes |
| C16 Heatmap | `heatmap` | points, or buckets over time | where values concentrate over time | exact values | yes |
| C17 Candlestick | `candlestick` | open, high, low and close a bucket | a bucket's range and drift | | no |
| C18 Transcript | `transcript` | one AI session's conversation | what an AI said and did | | no |
| C19 Datasheet | `datasheet` | a row a thing, its columns carrying their facts (`as datasheet`, `as schema`) | a page's head; what one thing is, field by field; a kind's fields | many things at once (a table) | yes |

Options worth knowing, by component (give only those you are sure of):

- `table`: `columns` (each `{name, title, format, to, text, none}`; formats `text`, `number`, `duration`, `ago`,
  `time`, `share`, `bar`, `sparkline`, `histogram`, `link`, `rung`, `code`; a `link` with `to: item` and
  `text: "{name}"` shows the name and links the id), `emphasis` (a true column's rows in bold), `sortable`, `page`,
  `flex`, `empty`.
- `stat`: `value`, `label`, `of` (the line under each tile: the comparison, a template), `unit`, `format`, `cap` (a
  bar against a cap), `spark`, `hide_zero`, `count` (a tile of how many rows), `empty`.
- `time-chart`: `style` (`line`, `step`, `area`, `stacked`, `bars`, `points`), `split` (`role`, `unit`, `series`),
  `legend` (`end`: each line named at its end), `band` (a setpoint dashed, or a range shaded), `limits: xmr` (a
  control chart), `mode: response` (a goal's r and y), `y`, `empty`.
- `bars`: `category`, `value`, `range` (a median solid and a 90th lighter), `mark` (this one against its peers),
  `sort`, `format`, `columns` (said beside each bar), `empty`.
- `spans`: `lane`, `start`, `end`, `label`, `emphasis`, `still_open`, `now`, `range: window`, `empty`.
- `log`: `changes` (each event's move and field changes), `compact`, `page`, `fold`, `order`, `empty`.
- `distribution`: `form` (`histogram`, `box`), `value`, `by`, `bins`, `cumulative`, `unit`.
- `graph`: `layout`, `counts`, `node`, `edge`. `xy`: `form`, `x`, `y`, `trend`. `heatmap`: `x`, `y`, `scale`.

`empty:` is the words when there is nothing to show: "Not measurable yet: ...", in grey, never as failing.

## 4. Laying the page out

- **Above the fold.** At 1280×900 the first screen holds the page's head and about 650 px of panels: a row of stats
  and one chart, or one full-width chart and the top of a table. The answer must be there. Put it first.
- **Top-left is read first**, then along the row, then down (the Z of a western page). The most important panel is
  first; the second most important beside it or under it.
- **Rows whose sizes add up.** `s` a third, `m` a half, `l` two thirds, `full` the row. A row is `s + s + s`,
  `m + m`, `l + s`, `s + l` or `full`. A row that does not add up leaves a hole and pushes the next panel out of line.
- **Alignment.** Panels side by side are about the same height: two charts, or a stat beside a short table. A long
  table goes `full`, near the end. A time chart that the owner must read against another shares its width and is
  stacked under it, so their time axes line up.
- **Give the answer its room**: the first panel `full`, or `l` beside one `s` that explains it. Detail tables last,
  `full`, paged.
- **Group by question, not by component.** "What's off" then "What acted" then "What it's connected to", never all
  the stats then all the charts.
- **The diagrams first** (invariant 9): a page about part of the model opens with its drawing (its loop, its stocks
  and flows), and what explains it follows. **A table beside the drawing it explains** (`l` and `s`, or `m` and `m`).
- **Small multiples for comparisons** (one panel repeated, or `against`), never one chart with every series tangled.
- **Six to twelve panels.** More is a second page. Count those on the first screen from their sizes (a row is as
  tall as its tallest panel: a chart or a table about 290 px, a diagram about 430, a stat about 190): the first
  question's panels must all be there.
- **Nothing drawn twice**, and each panel's rows or series about what it shows (a table of 20 rows, a chart of a few
  series), not everything the slice has.

## 5. The textbook look (invariant 13, DESIGN.md §8.1)

- **Flat and greyscale.** Hue in three places only: red with its word for off or failing, amber for a warning, the
  blue accent for interaction (links, the selected thing). Fine is plain: no colour, no word. Configuration never
  names a colour; ergostat's tokens draw everything.
- **Data-ink** (Tufte): every mark carries data. Erase what is not data, then what repeats it. No chartjunk: no 3D,
  no gradients, no decoration, no icons.
- **Lines are ink**, told apart by dash and weight and named at their ends (`legend: end`), never by a coloured key.
  A setpoint is a muted dash (`band`). Stacked bands are greys.
- **No chips, pills, badges, status dots, cards, shadows or coloured stripes.** A state is a word in a column.
- **One series needs no legend; two units are two panels**, never a second axis.
- **Never a 0 for "no data"**: a missing reading is "not measurable yet", in grey.
- **The diagrams keep their notations**: stocks and flows as Sterman and Vensim draw them, block diagrams monochrome
  with the function in each block as Åström and Murray do, process maps as a value stream.

## 6. Titles, words and numbers

- **A title is the question or its answer**, in the owner's words, sentence case: "Which goals are stuck", "Runs that
  failed today", "Where its items wait longest". Never the component's name ("Goals table", "Chart 2").
- **`note:`** is one line on how to read it ("the goal's value against its setpoint; each miss marked").
- **`says:`** states the answer in words, filled from the first row: "Stuck at review: 3 items waiting", "12 open,
  4 more than an hour ago". It turns a chart into a sentence the owner reads first. Give it where the answer is one
  row's numbers; leave it out when unsure.
- **Numbers with their units**: "4h 10m", "$1.20", "12 items", never a bare 4.17. Use the formats (`duration`,
  `ago`, `share`, `number`) and a column's `unit`.
- **Numbers with their comparison**: against the goal ("12, its goal ≤ 20"), against before ("12, 3 more than an hour
  ago"), against its peers ("4h here; most take 1h"). A stat's `of:` and `says:` say it; a time chart's `band` draws
  the goal; bars' `mark` and `range` put one against its peers.
- **ergostat's words**: work, item, materialization, sensor, controller, valve, disturbance, residual, agent, rung,
  retired, owner, Supervisor. Never "task" (unless it is a materialization's own name), "worker" or "machine". Never invent
  a domain word: never "group" or "feed" (say block, source, or collector, as the model does). Say the field: a lane,
  a filter or a category names its field (`source: X`), never a bare value.
- **A goal's state is one of four words**: met, correcting, stuck, unmeasured. A stuck goal says where its loop is
  stuck. Never show something not broken as failing.
- **Show a part's `name`, never its `id` as text**: an id is a `link` column whose `text` is the name.
- **An agent shows its rung**: a `rung` column beside its name.

## 7. Anti-patterns, and their fixes

| Anti-pattern | Why it fails | The fix |
|---|---|---|
| A pie or donut chart | angle and area are read badly (Cleveland and McGill); ergostat has none | `bars`, sorted, on one baseline; or a stacked time chart for shares over time |
| A second y-axis | two scales invite a false comparison; the crossing means nothing | two panels, one a unit, stacked so their time axes align; or `split: unit` |
| A legend where a direct label fits | the eye goes back and forth to decode | `legend: end` (each line named at its end), or one series and no legend |
| Rainbow colour, a hue per series | hue is not ordered and is reserved | lines in ink, told apart by dash; greys for a stack |
| 3D, shadows, gradients | chartjunk: ink that is not data, and it distorts | flat marks |
| A total with no comparison | "312" means nothing alone | `of:` or `says:` with its goal, its last value, or its peers; or a time chart of it |
| A chart of one number | a line of one point, a bar of one bar | a `stat` with its comparison |
| A wall of equal panels | nothing says what matters; nothing at a glance | the answer first and large; fewer panels; detail last |
| An id shown as text | `goal.events-explained` is not a name | a `link` column with `text: "{name}"` |
| "task", "group", "feed", "worker" | not ergostat's words; undefined words are defects | the settled words; the materialization's own name |
| Status by colour alone | unreadable without hue; not the textbook | the word (stuck, failed), in a column; weight for emphasis |
| A 0 drawn for no data | reads as a fact | `empty:` "Not measurable yet: ..." |
| Stats in a row with no story | numbers without the question they answer | each tile answers part of the first question, or is cut |
| Truncated bar baselines | length lies when the bar does not start at 0 | bars start at 0; a time chart's `y` may zoom |
| A table of every column | the answer is lost among fields | `columns`: only those that answer, in reading order |

**Few's common dashboard mistakes** (abridged): exceeding one screen; supplying inadequate context for the data (no
comparison); displaying excessive detail or precision; choosing a deficient measure; choosing inappropriate display
media (a pie, a gauge); introducing meaningless variety (a different chart for each panel for its own sake); using
poorly designed display media (3D, a legend far from its lines); encoding quantitative data inaccurately (a truncated
bar); arranging the data poorly (the answer last); highlighting important data ineffectively, or not at all;
cluttering the display with useless decoration; misusing or overusing colour; designing an unattractive display.

## 8. Worked examples

Four whole pages in your answer's form, from ergostat's own best designs. Each says the question it answers and why
it is laid out so. Use their queries' forms; try yours before you rely on them.

### Example 1: an Inbox entry (Story 3: why am I asked)

Asked on an Inbox entry's page: "Why was I asked this, and what should I do?" From the entry page `current` draws
(docs/stories/03-why-am-i-asked.md). The answer (the goal, where its loop stops and why) first, in words; then what is
off and since when; what acted; what it is connected to; then the items to look closer at, and the record.

```
{"dashboard": {"title": "Why you are asked", "panels": [
 {"title": "Where its loop stops, and why", "source": "model", "query": "all | about $item | where kind = goal | show name, state, keeps, value, stuck at, why | as table", "kind": "stat", "size": "full", "draw": {"value": "value", "label": "name", "of": "{state}: it keeps {keeps}"}, "says": ["Stuck at {stuck at}: {why}", "{state}: it keeps {keeps}", "Not about a goal."], "note": "the goal the entry is about, its value now against what it keeps"},
 {"title": "What's off, and since when", "source": "model", "query": "all | about $item | where kind = goal | show r, y | as series", "kind": "time-chart", "size": "full", "draw": {"mode": "response", "empty": "Not measurable yet: what it is about has no reading in the window."}, "note": "the goal's value against its setpoint over the window"},
 {"title": "What acted", "source": "model", "query": "all | about $item | where kind = block | runs | as table", "kind": "spans", "size": "full", "draw": {"lane": "block", "start": "started", "end": "ended", "label": "outcome", "emphasis": "failed", "still_open": "outline", "now": true, "range": "window", "empty": "No block of its loop has run in this window."}, "note": "the runs of the blocks on its loop; a failed run in full ink"},
 {"title": "Its parts along the loop", "source": "model", "query": "all | about $item | where kind = goal | parts | as table", "kind": "table", "size": "m", "draw": {"columns": [{"name": "kind", "title": "part"}, {"name": "name"}, {"name": "agent", "title": "filled by", "format": "link", "to": "agent", "none": ""}, {"name": "rung", "format": "rung", "none": ""}, {"name": "reading", "title": "last"}], "emphasis": "stops"}},
 {"title": "Where its loop stops, step by step", "source": "model", "query": "all | about $item | where kind = goal | steps | as table", "kind": "table", "size": "m", "draw": {"columns": [{"name": "link", "title": "step", "format": "link", "to": "path", "text": "{says}"}, {"name": "stops", "title": "", "none": ""}], "flex": "link"}},
 {"title": "Look closer: its items, the one waiting longest first", "source": "model", "query": "all | about $item | where kind = goal | items | where counted | show id, name, state, entered, waiting | sort entered | first 25 | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "id", "title": "item", "format": "link", "to": "item", "text": "{name}"}, {"name": "state"}, {"name": "entered", "title": "in it for", "format": "ago"}, {"name": "waiting", "title": "waiting on", "none": ""}]}},
 {"title": "Its history", "source": "model", "query": "all | item $item | items | events | as log", "kind": "log", "size": "full", "draw": {"changes": true, "page": 25, "empty": "Nothing recorded about it yet."}}]}}
```

Why so: the answer is a sentence (`says:`) over the number it is about, full width, first; the chart and the runs share
the time axis, stacked, so a failed run lines up with the miss; the loop's parts and its steps are two halves of one
row (`m + m`); the long tables and the log come last.

### Example 2: an item's work log (Story 4)

Asked on an item's page: "What has been done on this item, and why isn't it done?" From `current`'s item page
(docs/stories/04-item-work-log.md). Why it waits first, its work log right under it, then how it compares.

```
{"dashboard": {"title": "Its work", "panels": [
 {"title": "Why isn't it done?", "source": "model", "query": "all | item $item | items | show waiting, next, why | where waiting | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "waiting", "title": "waiting on"}, {"name": "next"}, {"name": "why"}], "empty": "Nothing holds it: it is finished, or moving."}, "says": ["Waiting on {waiting}: {why}", "Nothing holds it."]},
 {"title": "Its work log", "source": "model", "query": "all | item $item | items | with runs | with sessions | events | as log", "kind": "log", "size": "full", "draw": {"changes": true, "page": 50, "open": {"session": "transcript", "run": "log"}, "empty": "Nothing recorded about it yet."}, "note": "its own events, its sessions' and the runs that touched it, newest first"},
 {"title": "How long it took, against its peers", "source": "model", "query": "all | item $item | items | compare | as table", "kind": "bars", "size": "full", "draw": {"category": "state", "range": ["p50", "p90"], "mark": "took", "format": "duration"}, "note": "a bar a state: its peers' median solid, their 90th lighter; the tick this item"},
 {"title": "Its numbers over time", "source": "model", "query": "all | item $item | items | numbers | as series", "kind": "time-chart", "size": "m", "draw": {"split": "series", "range": "series"}},
 {"title": "Its events over time, by kind", "source": "model", "query": "all | item $item | items | buckets | as series", "kind": "time-chart", "size": "m", "draw": {"stack": "stacked", "range": "series"}},
 {"title": "Its fields among its peers'", "source": "model", "query": "all | item $item | items | placed | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "field", "format": "code"}, {"name": "placed", "title": "where it stands"}]}}]}}
```

Why so: the owner opened one item to see what was done on it, so the work log is high, full width, one timeline;
the comparison against its peers (Few's context) comes after; two small charts share a row as small multiples.

### Example 3: a materialization's flow (design v3)

Asked on a materialization's list: "Where do its items wait, and is the flow steady?" From design v3's materialization page.

```
{"dashboard": {"title": "Its flow", "panels": [
 {"title": "Where its items wait longest", "source": "model", "query": "all | materialization $materialization | states | where not finished | show items now, wip, arrivals, stay, median stay, p90 stay | as table", "kind": "bars", "size": "l", "draw": {"category": "state", "value": "median stay", "range": ["median stay", "p90 stay"], "format": "duration", "columns": ["items now"], "sort": "value-desc"}, "note": "a bar a state not finished: the median stay solid, the 90th lighter; beside it, its items now"},
 {"title": "Not finished now", "source": "model", "query": "all | materialization $materialization | states | where not finished | show items | as series", "kind": "stat", "size": "s", "says": ["{sum(value)|number} items not finished, in {#rows} states"]},
 {"title": "Its items in each state over time", "source": "model", "query": "all | materialization $materialization | states | where not finished | show items | as series", "kind": "time-chart", "size": "full", "draw": {"style": "stacked", "legend": "end", "empty": "Not measurable yet: no item in this window."}},
 {"title": "Is the flow into it steady?", "source": "model", "query": "all | materialization $materialization | where kind = materialization | show arrivals | as series", "kind": "time-chart", "size": "full", "draw": {"style": "points", "limits": "xmr"}, "note": "items arriving a minute: the centre line the mean, dashed the natural limits", "says": ["mean {mean|number} items a minute, the most {max|number}"]},
 {"title": "How its items move between states", "source": "model", "query": "all | materialization $materialization | moves | as graph", "kind": "graph", "size": "full", "draw": {"counts": true}},
 {"title": "Little's law per state", "source": "model", "query": "all | materialization $materialization | states | where not finished | show items now, wip, arrivals, stay, median stay, p90 stay | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "state"}, {"name": "items now", "format": "number"}, {"name": "wip", "title": "L", "format": "number"}, {"name": "arrivals", "title": "λ an hour", "format": "number"}, {"name": "stay", "title": "W = L ÷ λ", "format": "duration"}, {"name": "median stay", "format": "duration"}, {"name": "p90 stay", "format": "duration"}]}},
 {"title": "Its items, the latest first", "source": "model", "query": "all | materialization $materialization | items | show id, name, state, entered, events, last | sort -last | first 25 | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "id", "title": "item", "format": "link", "to": "item", "text": "{name}"}, {"name": "state"}, {"name": "entered", "title": "entered its state", "format": "ago"}, {"name": "events", "format": "number"}, {"name": "last", "format": "ago"}]}}]}}
```

Why so: the answer (where they wait) is a ranking, so sorted bars on one baseline, `l` beside its total (`s`); the
behaviour over time and the control chart follow, full width, their time axes aligned; the moves and the numbers
behind them, then the items to look up.

### Example 4: a system's agents

Asked on a system's Agents page: "Which agents are failing, and what do they cost?" From `current`'s agents page.

```
{"dashboard": {"title": "Its agents", "panels": [
 {"title": "Agents whose last run failed", "source": "model", "query": "all | where kind = block and scope = $system and exception = 'last run failed' | show name, rung, exception why, last run | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "name", "title": "agent"}, {"name": "rung", "format": "rung"}, {"name": "exception why", "title": "why"}, {"name": "last run", "format": "ago"}], "empty": "No agent's last run failed."}, "says": ["{#rows} agents' last run failed"]},
 {"title": "What each agent cost in the window", "source": "model", "query": "all | where kind = block and scope = $system | show name, cost in window | as table", "kind": "bars", "size": "m", "draw": {"category": "name", "value": "cost in window", "sort": "value-desc"}},
 {"title": "How often each ran", "source": "model", "query": "all | where kind = block and scope = $system | show name, runs in window | as table", "kind": "bars", "size": "m", "draw": {"category": "name", "value": "runs in window", "sort": "value-desc"}},
 {"title": "Agents in each state over time", "source": "model", "query": "ergostat | materialization ergostat.agent | states | where not finished | show items | as series", "kind": "time-chart", "size": "full", "draw": {"style": "stacked", "empty": "No agent in a state not finished, in the window."}},
 {"title": "Every agent, with its rung", "source": "model", "query": "all | where kind = block and scope = $system | show name, rung, runs in window, last run, cost in window | as table", "kind": "table", "size": "full", "draw": {"columns": [{"name": "name", "title": "agent"}, {"name": "rung", "format": "rung"}, {"name": "runs in window", "title": "runs", "format": "number"}, {"name": "last run", "format": "ago"}, {"name": "cost in window", "title": "cost", "format": "number"}], "sortable": true}}]}}
```

Why so: the failures are the answer, so they come first as the few rows that matter (empty, it says so plainly, not
as failing); cost and runs are two rankings of the same agents, `m + m`, sorted; every agent with its rung last, to
look up.

## The checklist

Check the page against each line before you give it; change what fails.

1. **Answer first, above the fold.** The first panel answers the owner's question whole; it and what explains it fit
   on the first screen at 1280×900.
2. **One question per panel.** Each title is a question or its answer, in the owner's words; a panel that answers
   none is out; no two panels answer the same one.
3. **The right component** for each question (section 3's table); a table where the owner looks things up.
4. **Units and comparisons.** Every number has its unit and is set against its goal, before, or its peers.
5. **No anti-patterns** (section 7): no second axis, no legend where a direct label fits, no chart of one number, no
   wall of equal panels, no id shown as text, no 0 for no data.
6. **The textbook look**: no colour named, lines in ink, status in words.
7. **The words**: ergostat's terms; never "task" (but a materialization's own name), "group", "feed", "worker" or
   "machine"; a goal's state met, correcting, stuck or unmeasured.
8. **The page's words**: `$item`, `$goal`, `$materialization`, `$system` where a query names the page's thing, never its
   value.
9. **Rows add up** and the reading order is answer, explanation, detail.
