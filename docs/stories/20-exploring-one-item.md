# Story 20: exploring one item, filtered by its own time chart

Status: **steps built** (2026-12-05): the model query steps (`changes`, `through`, and the time steps narrowing
`item`). The brush and the item page's *Explore it* row are **held**: the owner (2026-12-05) wants the page thought
of as a parent query with its panels as dependent queries in a tree, some interactions changing the parent (a time
range, which items are included), some the panel alone or a parent panel; a design panel is working that out, and the
brush's semantics come from it.

On main since 2026-12-06 (merged with the page solver, at the owner's word "just merge it"): the design panel's
round 3, the item page's *Explore it* row (a life strip whose drag sets `$from`/`$to`, the parts it went through, what
changed, the record, what it touched) in place of story 5's timeline and events over time, the spans `height` option
and the three check rules (one writer per name, readers below writers, no panel reads its own name): **a prototype
ahead of approval; the owner decides.**

Tests: tests/test_item_explore.py

**Who:** the owner, at work, thinking about one item (a ticket, an instance, a run) and how it changed.
**When:** they open an item, from a list, a link in a chat, the Query page (`item X | ...`) or a diagram, to
understand the model through it: what changed, when, by whom, where in the model, and what it counted in.
**In their words (2026-12-05):** "If I'm using the UI thinking about a particular item and its changes over time, I
would probably want to see some sort of time chart of the changes, and where they were changed. This might even make
sense as a filter, if I could modify the time chart (or other panels) to select certain types of changes and certain
time ranges ... for exploring the state and contributions of the item. I might want to see some diagrams that are
filtered to show only the components that the item passed through (affected or were affected by; for stocks it would
be showing 'presence', like it existed in and was counted in this stock at some point, not that it was removed from a
stock, not a negative change for stocks). ... What is more valuable here is the ability to introspect on a particular
item, to have filters applied by a time chart, and model query changes to facilitate per-item exploration and
visualization."

**Done when:** any query that starts from one item can ask for its changes (each event's field changes, from what to
what, and which block, valve, flow or agent made each), the parts it passed through (each stock it was counted in, as
spans of presence; the flows that moved it; the blocks, valves and agents that acted on it; the sensors that read it;
the goals it counted toward), and draw the diagrams of only those parts, all narrowed by an ordinary time step; and a
time chart (or a spans chart) on a dashboard can be dragged across to set a range that the page's other panels read,
and clicked to choose a kind of change, so the table and the diagram follow. The item page is one configuration of
these; the Query page and any item link reach the same steps.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open an item | a lane per part it passed through, its presence in each stock a bar, each move a tick in the flow's lane, each run a bar in its block's lane, the sensors and goals it counted in as lighter bars under their stock | Where in the model was it, and when? |
| 2 | read on | a lane per field, a tick at each change, on the same time axis | What changed, and when? |
| 3 | drag across the lanes, 11:00 to 14:30 | the range shaded on both charts, said in each panel that reads it ("from 11:00 to 14:30 ×"); the changes table and the diagrams narrowed to it | What happened to it in that stretch? |
| 4 | click the lane of the field `assignee`, or of the block `triage` | the changes table narrowed to that field, or that block's changes | Who changed that, from what to what? |
| 5 | look at the diagrams | the Blocks and Dynamics diagrams of only the parts it passed through in the range, its stocks with their presence numbers | Which loops did it go through? |
| 6 | click × (or drag again) | the range let go: its whole life again | |
| 7 | on the Query page, write `item issue/3 \| between 2026-12-05T11:00 and 2026-12-05T14:30 \| changes` | the same rows | Can I ask it myself? |

## What this asks of a model

For modelling agents (`ergostat help stories 20`):

- **The sensors that count an item say its states and fields** (`sensor: {materialization: P, state: S, where: {...}}`;
  docs/MODELLING-WELL.md section 3, *Declare the states*), so `through` can draw its presence in each stock as a span
  and say which sensors read it and which goals it counted toward.
- **A flow that counts moves says which** (`sensor: {materialization: P, entering: S}` or `leaving: S`), so a move is
  drawn in its flow's lane, and a change's *where* is its flow when no block of the model made it.
- **Each event says who recorded it** (`source`), and a block that acts on items fills a valve (`out:` its flow;
  docs/MODELLING-WELL.md section 3, *What caused what*), so a change's *where* is the valve that made it.

## What it asks of the model query

Three steps after one item (`item X`, or `item X | items`), each read from the item's own fold (its events by its key,
as its work log reads it), the item index and the model; never the record whole:

- **`changes`**: a row per change it took, oldest first: each field an event changed (`field`, `from`, `to`, `op`),
  and each move (`field` state), with `time`, `event` (its id), `type`, `kind` (its materialization's kind of event), the
  writer (`by`: the block, collector or person that recorded it; `rung`; `run`, when a run's), and the part of the
  model that made it (`part`, *the where*: the writer's role it fills, a valve, controller or sensor, else the block;
  for a move, the flow that counted it when no block of the model wrote it), the flow that counted the move (`flow`)
  and the stock it came to be counted in (`into`). A lane and a start for a spans chart (`lane` the field; `start`
  and `end` its time).
- **`through`**: a row per contact with a part of the model, oldest first: each stay in a stock that counted it
  (`way` *present in*: `start` when it entered a state the stock counts, `end` when it left, none while it is still
  there), each move a flow counted (*moved by*), each run of a block that took it and each block that wrote its events
  (*acted on it*: the block, and the valve or controller it fills, with the flows that valve moves), each sensor that
  counted it while it was in its stock (*read it*), each goal on such a stock (*counted toward*). Presence is a span,
  never a negative: leaving a stock ends a span, it is not a row. `id` the part (`stock.unfixed`), `kind`, `name`,
  `way`, `start`, `end`, `state` (its state there), `times`, `now`, `goal`, `link`. *Its contributions* are
  `through | where way in (read it, counted toward)`.
- **The time steps narrow an item**: `item X | between T1 and T2` (or `since`, `during`) keeps only the parts it was
  in contact with in that range, so `item X | between $from and $to | as control` (or `as dynamics`) draws only what
  it passed through then; `changes` and `through` after a time step keep only what falls in it. `between $from and
  $to` with neither chosen narrows nothing (as `where PROP = $NAME` with none chosen), so one query serves the whole
  life and the brushed range.

And `through | as graph`: the parts as nodes, the model's edges between them, as `item X | as graph` draws its parts.

## The brush (B4, set)

An option on the existing C3 time chart and C5 spans, beside today's `on: {drag: window}`:

```yaml
on: {drag: {set: [from, to]}}      # a drag across sets two variables: the range's start and end (seconds)
```

The range stays drawn on the panel it was brushed on (shaded in the accent, which is for interaction only) until it
is let go; each panel whose query reads `$from` or `$to` says it in its head ("from 11:00 to 14:30 ×", as B2 says a
chosen value), and the × lets it go. The variables are ordinary dashboard variables (`values: none`), so a link keeps
the range (`var-from=…&var-to=…`). The kinds of change are B2 as built: `on: {click: {set: field, from: lane}}` on the
changes lanes, `{set: part, from: id}` on the parts lanes or a diagram's part.

No new component, shape or endpoint.

## The mockup (1280 wide): `/item/issue/3`, the item page's top

The head (1a to 1d of story 7) is unchanged. A new row, *Explore it*, opens the page, before story 7's rows (which
stay as they are, after it):

```
 tracker / issue / 3                                                                              Up to issue
 issue  Login fails on Safari
 state in progress, entered 3h ago · first 2d ago · latest issue.assigned, 3h ago

 EXPLORE IT                                                                     from 11:00 to 14:30 ×   (the range)
 Where it was                                                                                              (A)
 stock  open-bugs        ██████████████████████████████████████████████████████████████████████████▶
 sensor count-open        ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░▶
 goal   bugs-held         ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░▶
 flow   reported         |
 flow   started                              |
 stock  in-progress                          ████████████████████████████▶
 block  triage    ai          ▮▮          ▮
 valve  triage                ▮▮          ▮
                           ┌────────── brushed ──────────┐
 What changed                                                                                              (B)
 state                   |                   |
 assignee                            |       |
 priority                     |
 labels                       |  |
                     Thu 09:00          Fri 00:00             Fri 12:00              now

 The changes from 11:00 to 14:30                                         assignee ×   (C)
 time    event            field      from          to            by          where
 11:02   issue.assigned   assignee   —             user/7        triage  ai  valve.triage
 13:40   issue.moved      state      open          in-progress   triage  ai  flow.started → stock.in-progress

 What it passed through from 11:00 to 14:30                                                                (D)
 ┌──────────── Blocks ─────────────────────────┐  ┌──────────── Dynamics ───────────────────────────┐
 │ r ─→○─→ [triage ai] ─→ (started) ─→ P ─→ y  │  │ ▭ open-bugs ①  ═▶ started ═▶ ▭ in-progress ②    │
 │      ↑−                          │          │  │                                                 │
 │      └──── [count-open] ←────────┘          │  │                                                 │
 └─────────────────────────────────────────────┘  └─────────────────────────────────────────────────┘
```

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| range | (the panel head's chosen words, B2) | `$from`, `$to`: `variables: {from: {values: none}, to: {values: none}}` | | B2 yes; time words new (a value in seconds said as a time) |
| A where it was | C5 Spans | `all \| item $item \| through \| as spans` | `lane: name` (with its kind word), `label: way`, `still_open: arrow`, `range: spans`, `axis: share`, `emphasis` none; `on: {drag: {set: [from, to]}, click: {set: part, from: id}}` | step `through` new; drag set new |
| B what changed | C5 Spans, ticks | `all \| item $item \| changes \| as spans` | `lane: field`, `axis: share`, `range: spans`; `on: {drag: {set: [from, to]}, click: {set: field, from: field}}` | step `changes` new |
| C the changes | C1 Table | `all \| item $item \| between $from and $to \| changes \| where field = $field and part = $part \| show time, type, field, from, to, by, rung, part, into \| as table` | `by` a link to its agent, `part` its kind word | new step; the rest built |
| D the diagrams | C10 Blocks, C9 Dynamics | `all \| item $item \| between $from and $to \| as control`; `... \| as dynamics` | `on: {click: {set: part, from: id}}` | the time narrowing new; the drawings built |

Every box is a model query and an existing component. No SQL, PromQL or events language.

**The textbook rules (dynamic-textbook study).** Presence is drawn, not said: A is a bar while it was counted,
nothing when it was not (P7); no row says "left open-bugs". One gesture per depth: a drag sets the range (a layer over
every panel, in register: P2), a click on a lane chooses one kind (depth 3), hover says one value (depth 2). The
range is shaded in the accent on the chart it was drawn on and said once in the other panels' heads, never repeated as
a sentence (P5). The sensor's and goal's lanes are lighter (what it counted in, not where it was), said once in the
key.

## The owner's answers (2026-12-05)

1. **Where on the item page?** "No separate pages, it can be on an item page for now; the model query changes are
   what I care about more. The question is how people can interact with panels to cause changes in a parent query:
   it's possible that a dashboard page should be a parent query and the panels dependent queries based on the main
   query, as a tree, and some panel behaviours can modify the parent query, some the panel only, or a parent panel."
2. **Is the range the page's window?** "It may be a good idea to let people change parts of the parent query (like
   time range or item inclusion) from a panel itself, and other times to adjust only the sub-query for the panel."
3. **A block that only wrote an event about it counts as *acted on it*?** Yes (built: `through`'s `by` says *took
   it* or *wrote it*).

**Built as asked:** `changes`, `through` and the time steps narrowing an item. **Held:** the brush (`on: {drag: {set:
...}}`) and the *Explore it* row, until the design of the parent query and its dependent panels is settled.

**One difference from the mockup's words:** `item X` without a time step draws what it did before (its path: the
stocks that counted it, the flows that moved it, the blocks that took it and the flows they move); a time step narrows
that path to what it touched in the window. The sensors, valves, goals and the blocks that only wrote its events are
in `through`'s rows and its `as graph`, not in the drawings, so no saved query's drawing changed.
