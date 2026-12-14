# Story 5: why is this item stuck

Status: **built** (2026-12-01). The owner approved the mockup (2026-12-01: "story 5 - i approve the mockup yes") and
answered its questions (*The owner's decisions*, below); its gaps G1 to G3 and its two checks are built, and the page is
configuration: `current`'s `item` page (every design's item page: v1 to v5 draw it), seen on the Story 1 fixture with
its goal stuck (held=True) and on a copy of examples/aws-sim.

Tests: tests/test_item_stuck.py, tests/test_model_query_item_spans_relations.py

**Who:** the owner, at work, with a goal stuck.
**When:** they open one item from a stuck goal (its Inbox entry, the goal's page, a table of items) to see where and why
it stopped.
**In their words (2026-12-01):** "When I open an item show page, it's usually because a goal is stuck. I want to see the
current values of the fields for that item, I want to see its progress through a process, and I definitely want to see
a timeline of the events and changes for it and the associated things that cause the stuck goals to be stuck ... Most
importantly I want to see a timeline, as in a time chart, a chart of the events and objects over time so that I can
clearly see where and why it is getting stuck. If the time chart could have some way of showing extra information,
like when something reaches a bad or unrecoverable state or when something bad happens that we can define in a query,
that would be good."

**Done when:** an item's page answers, in this order, without scrolling past the first screen for the first three:
which stuck goals it is part of; where it is in its process; and, on one time axis, its states, its related items'
states, each stuck goal's value against its setpoint, and the bad things, so the moment it stopped and what happened
around it are seen at a glance. Its fields now are beside, not at the bottom.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open an item | its name, state and for how long; the stuck goals it is part of, each a link | Which stuck goal brought me here? |
| 2 | look right | its fields as they are now | What is it, exactly? |
| 3 | read on | its materialization's process with its own path drawn in ink and where it is now | Where is it in the process? |
| 4 | read on | the timeline: its states and its related items' as lanes, each stuck goal's value and setpoint below on the same axis, bad states and bad events marked | When did it stop, and what happened around then? |
| 5 | hover a moment | the same time on every lane and chart | What else was going on at that minute? |
| 6 | read on | its work log, as Story 4 built it | What was done on it? |

## What this asks of a model

For modelling agents (`ergostat help stories 5`). A mockup, not built: what it will ask once built, and what a
structural change should already not take away:

- **The materialization's states declared in order, every move handled** (docs/MODELLING-WELL.md section 3, *Declare the
  states*), so the process map draws the item's own path and where it is now.
- **Its related items related** (`relations:`, as story 4's sessions), so their states are lanes on its timeline.
- **The goals on it counting its items** (`sensor: {materialization: P, state: S}`), so the stuck goals an item is part of
  are found (`counted`) and drawn against their setpoints.
- **Its lost states declared** (`lost:`, its finished states that are a loss; docs/SPEC.md section 5a), so a span in
  one is drawn as bad; and its failures recorded as events of their own, named so (`job.failed`, section 3, *Event
  types*), so a query of bad events finds them.

## The mockup

Every box is a component of the Design Bible and a model query; the page is configuration (`current`'s `item` page,
every design's). One shared time axis (`axis: share`) for 4a–4c. *Gap* names what does not exist yet.

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ task/2a08…  ·  running for 3h 12m                                                    [Edit]   │  1 Document
│ Part of 2 stuck goals:  tasks-running-held (stuck at keep-tasks-running-held)  ·  model-fits   │  1b Document
├──────────────────────────────────────────────────────────┬────────────────────────────────────┤
│ 3  WHERE IT IS                                           │ 2  ITS FIELDS NOW                  │
│  start → provisioning → pending → activating ━━▶ RUNNING │   cluster        prod              │
│                                    ╲                     │   group          service:api       │
│                                     → stopping → stopped │   launch_type    FARGATE           │
│  (its path in ink, the rest light; counts on edges)      │   cpu / memory   256 / 512         │
│                                                          │   requested_by   deploy-bot        │
├──────────────────────────────────────────────────────────┴────────────────────────────────────┤
│ 4  TIMELINE                                     its own life ▾  (range: series | window)      │
│ 4a lanes        09:00        10:00        11:00        12:00                                  │
│  this task      ▕prov▏pend▕activ▏━━━━━━━━━━━ running ━━━━━━━━━━━━━━━━━━━━━━━━━━▶ now          │  C5 Spans
│  session 7f3…            ▕━━━━ running ━━━━▏✕ failed                                          │  (gap G2)
│  ci-run 812                       ▕ queued ▏━ running ━▏ success                              │
│                                                                                               │
│ 4b tasks-running-held  (r ≤ 4, y = 9)          ┊           ┊ OOMKilled        ┊               │  C3 Time chart
│   9 ─                                   ┌──────┊───────────┊──────────────────┊─────          │  repeat by stuck
│   4 ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─│─ ─ ─ ┊ ─ ─ ─ ─ ─ ┊ setpoint ─ ─ ─ ─ ┊ ─ ─          │  goal, band = r,
│   0 ───────────────────────────────────┘      ┊ running    ┊                  ┊               │  marks = its moves
│                                         (marks: its moves, and bad events by a query)        │  + bad events
│ 4c its events   ▁ ▂ ▁ ▁ ▅ ▃ ▁ ▁ ▁ ▇ ▂ ▁ (by kind, bars)                                       │  C3 bars
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 5  WHY ISN'T THIS DONE?   waiting on stopper (failing: exited 1) · next: …  · evidence …      │  Document (today's)
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 6  ITS WORK LOG   (Story 4's, unchanged: events, sessions, runs; filter above)                │  C7 Log
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ ▸ More about it   (how it compares · its fields among its peers' · its numbers over time)     │  rows, folded
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Box | Component | Query | Exists? |
|---|---|---|---|
| 1 | Document | `all \| item $item \| items \| show id, materialization, name, state, entered \| as document` | yes (today's head) |
| 1b | Document | `all \| item $item \| counted \| where kind = goal and state = stuck \| show name, stuck at, link \| as document` | `counted` yes; `stuck at` on its rows: **check** |
| 2 | Document | `all \| item $item \| items \| fields \| as document` (moved up from "More") | yes |
| 3 | Process map | `all \| item $item \| as process`, its own path in ink, where it is now ringed | map yes; **gap G1**: the item's path |
| 4a | Spans, `axis: share`, `emphasis: bad` | the item's and its related items' spans, a lane an item, label its state, `bad` its state lost | **gap G2**: one query for both; **gap G3**: `bad` |
| 4b | Time chart, `repeat: {by: stuck goals}`, `band`, `marks` | `goal $row \| show r, y \| as series`; marks: its moves (`item $item \| items \| spans`) and bad events (an events query the page says) | yes, with `repeat` by a model query; **check** marks from a model query |
| 4c | Time chart, bars | `all \| item $item \| items \| buckets \| as series` | yes (moved up) |
| 5 | Document | today's "Why isn't this done?" | yes |
| 6 | Log | Story 4's work log | yes |

### The gaps
- **G1 — the item's path on its process map.** `item $item | as process` answers the materialization's map; its answer
  gains the item's own moves (nodes and edges it took, and where it is now), and the Process map draws them in ink, the
  rest in the lighter tone (the path is data in the answer, never a new component).
- **G2 — the spans of an item and its related items, a lane each.** An expand step after one item's row, e.g.
  `item $item | items | with relations | spans`, each row a span with `item` (the lane), `state` (the label), `start`,
  `end`; or `relations | spans`. Read from each item's fold, never the record.
- **G3 — what is bad.** A span's `bad` column: true while in one of its materialization's `lost:` states (declared:
  unrecoverable), so Spans' existing `emphasis` draws it in full ink and the rest lighter. Bad *events* need nothing new:
  the time chart's `marks` take any query; the item page says one by default (its events whose type names a failure,
  e.g. `failed`, `error`, `OOMKilled`, `Evicted`, `rolled_back`), and a materialization's own item page may say its own.

### The owner's decisions (2026-12-01)

1. **Bad events** are "the things ergostat calls a bad event, things you'd make an alert for, like a goal being stuck
   for a long time or a goal not meeting its setpoint for a long time. I think in control theory that's called a
   delay." Built as: a goal's **on-delay** (the persistence an alarm's condition must hold before it is raised,
   ISA-18.2; `on-delay:` on the goal, else its loop's measured response, the slowest it came back from a miss in the
   window, at least 5 minutes, else an hour): missed past it, `goal.delayed` is recorded once a spell (docs/SPEC.md
   section 8, *Its on-delay*). `goal G | alarms` answers those and the raisings of the alarm blocks watching its part
   (`alarm.raised`), each `bad`: 4b marks them in ink (`marks: {emphasis: bad}`), its moves muted. A span is `bad`
   in a `lost:` state, an alarm's raising while raised, and a goal's object past its on-delay until met (G3).
2. **4b with no stuck goal:** every goal on what counts its items is charted, met ones too, with its state said.
3. **4a's range:** its own life (first event to now: `range: spans`); 4b and 4c take the same rows' times
   (`range: {query: life}`), so all three share one axis.

As built, beside the mockup: 1b is a Document drawn once per stuck goal (`repeat: row`); 4a's lanes are the item and
the items `with relations` reaches (its sessions, the runs that took it); the summary (notes, expected done, its newest
events) stays under *Why isn't this done?*, drawn only when it has something to say; *Related* moved into *More about
it* (4a's lanes say the same).

### Questions for the owner (answered above)
1. **Bad events:** the default query above, and a materialization's own item page saying its own? Or a field on the
   materialization (`bad: <an events query>`) so every page and the diagram can use it?
2. **4b when nothing is stuck:** draw the goals it is part of anyway (met ones too), or only the stuck ones and say
   "no stuck goal counts this item"?
3. **4a's range:** its own life (first event to now) by default, or the page's window?
