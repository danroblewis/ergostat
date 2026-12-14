# Story 16: what happened since I last looked

Status: **built** (2026-12-05) as a prototype ahead of approval, at the owner's instruction of 2026-12-05 ("do plans
or spikes or just start implementing"); the owner decides. One of the four perspectives on a running system (stories
16 to 19), each a model-query step and a default dashboard.

**Pages removed** (the owner, 2026-12-06: "remove all of these pages: Since, Progress, Forecast, Focus. These were a
mistake, you thought i was asking you to make more dashboards, i was asking to use these as guidance in developing the
Query system"). The default dashboard this story describes, and its link in the nav bar, are gone; the step stays a step of
the model query, asked on the Query page (`$system | since 1h | happened`), and the old address `/since` opens the Query page on it. Read the "page" below
as that query's answer.
The page's `last look` (the viewer's previous visit, kept in the browser) went with it: on the Query page, `since` takes a
duration (`since 15m`) or a moment (`since 2026-12-05T09:00`).

Tests: tests/test_perspectives.py, tests/test_react_pages.py::test_a_removed_perspective_page_opens_the_query_page_on_its_step

**Who:** the owner, who checks the running system every fifteen minutes or so.
**When:** coming back to the page after a while away: a meeting, lunch, another window.
**In their words (2026-12-05):** "identify the different perspectives people have about a running system: ... a
timeline of what happened since I last looked (I check every 15 minutes)".

**Done when:** on one page, without choosing anything, the owner sees what happened since his previous look at that
page: which goals went off or came back, the alarms, the items that arrived, moved and finished, what he was asked,
which runs failed; grouped by the part it happened to, each part's in time; and can switch to the last 15 minutes, hour,
4 hours or day.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open Since in the nav bar | the page as of my previous look ("since: last look"), my first visit the last 15 minutes | What happened while I was away? |
| 2 | read *When it happened* | a bar each step, a shade each kind of happening, over just that time | Was it a burst, or steady? Where do I look first? |
| 3 | read *What happened, part by part* | a heading a part (a goal, a materialization, an agent), its happenings under it in time, each a link | What happened to each thing, in order? |
| 4 | click a happening | its page: the goal's, the moves on the Query page, the agent's runs, the Inbox entry | Why did it happen? |
| 5 | read *Goals, then and now* | each goal, its status and how far it moved since then ("further by 3 tasks, off by 9") | Is it better or worse than when I left? |
| 6 | choose 1h in *since* | the same page over the last hour | What about before that? |

## The mockup

```
since [last look ▾]                                            (a variable: last look, 15m, 1h, 4h, 1d)
┌ When it happened ─────────────────────────────────────── Time chart, bars ┐
│  $slice | since $looked | happened | sum count by time, kind | as time-chart│
│  (its axis the since window: range from a second query, count by time)    │
└────────────────────────────────────────────────────────────────────────────┘
┌ What happened, part by part ───────────────────────────── Table, grouped ──┐
│  $slice | since $looked | happened | as table                              │
│  ▾ goal tasks-running-held                                                 │
│     2m ago  decision  asked: model change: Raise stopper's pool to 2 …     │
│     5s ago  alarm     stuck for 15m, past its on-delay of 10m              │
│  ▾ materialization task                                                         │
│     4m ago  arrived   31 arrived                                           │
│     3m ago  finished  29 finished as stopped                               │
└────────────────────────────────────────────────────────────────────────────┘
┌ Goals, then and now ──────────────────────────────────────────── Table ────┐
│  $slice | since $looked | progress | show goal, state, setpoint, toward    │
└────────────────────────────────────────────────────────────────────────────┘
```

`last look` is the moment of the viewer's previous look at this address, kept in this browser alone
(state/variables.tsx): a convenience, never the record.

## What this asks of a model

For modelling agents (`ergostat help stories 16`), so the page keeps something to say:

- **Goals record their crossings** (a goal with a setpoint and a sensor: docs/MODELLING-WELL.md section 2, *One goal
  per loop, with a clear setpoint and tolerance*), so "went off" and "met again" are there.
- **Materializations declare their finished states** (docs/MODELLING-WELL.md section 3, *Declare the states*), so "finished"
  is told apart from "moved".
- **A decision names what it is about** (its `goal`, `block` or `subject`), so it is grouped under its part, not
  under the Inbox.
