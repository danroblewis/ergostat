# Proposal: a part's detail in a dialog (text mockup)

> **Status: a mockup for the owner's decision, not built.** The owner, 2026-12-05: *"I'm also not sure if I need the
> sidebar at this point. A dialog with representative information might be good."* That is an idea, not an approved
> design. What **is** built (the same day, the owner's answers to the textbook study, scratchpad p-textbook/study.md):
> a part's detail is a **default dashboard per kind of part** (`part-gap`, `part-stock`, `part-flow`, `part-process`,
> `part-sum`, `part-valve`, `part-controller`, `part-sensor`, `part-sampler` in lib/designs/current.json, each
> overridable under the project's `pages:`), drawn with `density: compact` **in the side panel**. This mockup asks one
> thing: should that same dashboard open in a dialog instead of the side panel? Nothing about the dashboards changes
> with the answer: only the frame they are drawn in.

## 1. The frame

The chat's frame (405510aee, the Bible's *Not a component: the dialog frame*): a large dialog centred over the page,
modal (focus kept in it; ×, Escape or a click outside closes it), the page under it covered flat in its own background,
a hairline frame, no shadow; on a phone the whole screen. Kept in the address as `dialog=`, so Back closes it.

What changes for a part: the dialog's address names the part, not a panel of a page (`dialog=part:proc:stock.unfixed`,
its page and slice read from the drawing's answer, as the side panel reads them now). The diagram stays under the cover;
the part stays marked on it in the accent (P2 of the study: the figure is the plate, a reveal never moves it). One
dialog at a time: clicking another part means closing this one first, which is the dialog's cost against the side
panel (section 4).

```
┌──────────────────────────────────────── page, covered flat ─────────────────────────────────────────┐
│                                                                                                      │
│     ┌─ dialog, 720 wide, centred ───────────────────────────────────────────────────── × ─┐          │
│     │ Process, the world's: nothing fills it   unfixed            0 issues                │ ← A      │
│     │──────────────────────────────────────────────────────────────────────────────────────│          │
│     │ What moves it                                                                        │ ← B      │
│     │   fixer    AI   fixer-ai, haiku   idle since its last turn 31m ago   Open its chat   │          │
│     │   triage   AI   fixer-ai, haiku   idle since its last turn 31m ago   Open its chat   │          │
│     │──────────────────────────────────┬───────────────────────────────────────────────────│          │
│     │ Its output y        issues       │ Its inputs u and d          issues/h              │ ← C | D  │
│     │  1 ┤                             │  2 ┤┌───────────────── fixes                      │          │
│     │  0 ┼──┘──────────────────        │  1 ┤│ ─ ─ ─ ─ ─ ─ ─ ─  triaging                   │          │
│     │     14:30        14:45           │  0 ┼┘                 declines                    │          │
│     │──────────────────────────────────┴───────────────────────────────────────────────────│          │
│     │ Its objects now                                                                      │ ← E      │
│     │   issue/5    triaged   3m                                                            │          │
│     │   ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌ ≤ 1 desired      │          │
│     │   issue/7    triaged   1m                                                            │          │
│     │ ▸ Notes: the stock as written                                                        │ ← F      │
│     └──────────────────────────────────────────────────────────────────────────────────────┘          │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

At 720 px the compact dashboard's panels sit two to a row where both are charts (the `size:` of each panel: `m` beside
`m`); in the side panel's 420 px every panel is full width, one under the other, as built today.

## 2. What each kind of part shows

Each box is a panel of the kind's page: its component (the Design Bible, section 3) and its model query, `$slice` the
part and what is next to it (the slice blockdiagram.py `part_pages` gives each node). These are the built pages; the
dialog would draw them unchanged.

### 2.1 The plant, P(s) (`part-process`; a process node, `proc:` or `gen:`)

| box | shows | component | query |
|---|---|---|---|
| A head | its kind word ("Process, the world's: nothing fills it"), its name, its level and unit | C8 document, `heading: 2` | `$slice \| where kind = stock or kind = auxiliary \| show name, level, unit \| as document` |
| B what moves it | each block whose valve moves one of its flows, its rung and agent, what it is doing now; a block's name a link to its page | C1 table | `$slice \| where kind = block \| show name, rung, machine, now \| as table` |
| C its output y | the level over the window | C3 time chart | `$slice \| where kind = stock or kind = auxiliary \| as series` |
| D its inputs u and d | each flow's rate over the window | C3 time chart | `$slice \| where kind = flow \| as series` |
| E its objects now | the items it counts now, newest first | C1 table | `$slice \| where kind = stock \| items \| where counted \| sort -entered \| first 10 \| show state, entered \| as table` |

The owner's "I don't know what is controlling that block" is box B: fixer and triage, each AI, each filled by the one
resident session of fixer-ai.

### 2.2 A summing junction of a stock (`part-sum`; `psum:`)

| box | shows | component | query |
|---|---|---|---|
| A head | "Σ, the net flow into" and the stock's name, its level | C8 | `$slice \| where kind = stock \| show name, level, unit \| as document` |
| B in less out | its flows' rates over the window (the junction's inputs, signs on the figure) | C3 | `$slice \| where kind = flow \| as series` |
| C what moves it | as 2.1 B | C1 | as 2.1 B |

### 2.3 A goal's comparison or setpoint, the gap (`part-gap`; `sum:G`, `ref:G`, and the Dynamics view's gap and desired level)

| box | shows | component | query |
|---|---|---|---|
| A head | "Gap of the goal", its name, its state, its value now, how far | C8 | `$slice \| show name, state, keeps, value, how far \| as document` |
| B against its desired level | y against r, where it is met shaded; the gap is the distance, never written | C3, `mode: response` | `$slice \| show r, y \| as series` |
| C its objects now | the items its stock counts, oldest first, a dashed rule after the first r rows: the rows under it are the excess | C1 with `cut: {after: r, label: "{r} desired"}` | rows `$slice \| items \| where counted \| sort entered \| show state, entered \| as table`; head `$slice \| where kind = goal \| show r \| as table` |
| D its loop | the goal's loop as one textbook row, live; an open loop drawn as the cut (the dashed controller, "nothing acts for it") | C10, `layout: row`, `values: live` | `$slice \| as control` |
| E notes, folded | the goal as written | C8 `fold` | `$slice \| definition \| as document` |

Not built of the study's 3.1: B stacked by state. `states` after a goal's slice answers the materialization's states (the
finished ones too), not the states its stock counts, so the stack would not be the stock's objects; B is the level
against the dashed desired line until `states` can be narrowed so.

### 2.4 A sampler or trigger (`part-sampler`; `evs:`, `smp:`, `dly:`, `zoh:`, `dz:`)

| box | shows | component | query |
|---|---|---|---|
| A head | "Trigger of" and the block's name, its rung | C8 | `$slice \| where kind = block \| show name, rung, now \| as document` |
| A′ its block's line | Open its chat · Now · Its turns · Its page, and what it is doing now (story 14) | the side panel's line (code; section 3) | the agent page's own queries |
| B the runs it started | each run on the window's axis, a failed one in full ink | C5 spans | `$slice \| where kind = block \| runs \| show started, ended, outcome, did \| as spans` |
| C notes, folded | what starts it, `on:` as written | C8 `fold` | `$slice \| where kind = block \| definition \| as document` |

The drawing names each event sampler by what starts it ("on issue.reported" above its switch).

### 2.5 A valve and a controller (`part-valve`, `part-controller`; `blk:`)

| box | shows | component | query |
|---|---|---|---|
| A head | "Valve, AI" or "Controller, AI", its name, its agent, who else the agent fills | C8 | `$slice \| where kind = block \| show name, rung, machine, shared as, now \| as document` |
| A′ its line | as 2.4 A′ | | |
| B (valve) what it moves | its flows' rates | C3 | `$slice \| where kind = flow \| as series` |
| B (controller) what it saw, what it did | r, y and e of the goal it serves, u as impulses | C3 `mode: response` | `$slice \| where kind = goal \| show r, y, e, u \| as series` |
| C its runs | as 2.4 B | C5 | as 2.4 B |
| D notes, folded | the block as written | C8 `fold` | `$slice \| where kind = block \| definition \| as document` |

### 2.6 A stock (`part-stock`; `out:` and the Dynamics view's stock), a flow (`part-flow`; `dist:` and a Dynamics valve), a sensor (`part-sensor`; `sen:`)

| page | boxes | queries |
|---|---|---|
| stock | head (level), its level (C3), its flows (C3), what moves it (C1), its objects now (C1) | as 2.1, `where kind = stock` |
| flow | head (rate), its rate (C3), what moves it (C1; empty: "No valve of ours: the world sets it, a disturbance.") | `$slice \| where kind = flow \| show name, rate \| as document`; `… \| as series`; 2.1 B |
| sensor | head (its latest reading, when read, its health), its readings as points (C3 `style: points`) | `$slice \| show name, latest, last read, measures, health \| as document`; `$slice \| as series` |

## 3. What is still code

- **A block's line** (Open its chat · Now · Its turns · Its page; `BlockLine` in PartDetail.tsx, story 14) is drawn
  under the head of a valve's, a controller's and a trigger's page. It is not a panel yet: the chat link opens the agent
  page's `chat` panel as a dialog, which a table column's `beside: chat` could also say, but a non-resident block has no
  chat and the column would point at nothing. Making it a panel (a C8 head with a `beside:` link shown only when its row
  says `history = turns`) is the next step either way.
- **Parts no page answers yet** (a system, a collector, a bus, a junction after a discrete controller, a cloud) keep the
  side panel's own code (`BlockPanel`, `SdPartPanel`).

## 4. The choice

| | the side panel (built) | a dialog (this mockup) |
|---|---|---|
| the figure | stays in view, narrowed by 420 px; the part marked | covered; the part marked under the cover |
| several parts | click one after another, the panel follows | close, click, reopen: one at a time |
| room | 420 px: one panel a row | 720 px: two charts a row |
| a chat from it | opens as the chat's dialog over the page | a dialog from a dialog: the chat replaces it (Back returns) |
| the address | none (a refresh loses it) | `dialog=part:…` (a refresh or a link reopens it) |

**Options for the owner:** (a) keep the side panel (built), (b) the dialog for every part, (c) the side panel on a click
and the dialog on a double click or an *Open larger* in the side panel's head (both, the same dashboard). The study's
P2 (the figure is never moved by a reveal) favours (a) or (c).
