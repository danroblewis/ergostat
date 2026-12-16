# Story 17: what progress has been made

Status: **built** (2026-12-05) as a prototype ahead of approval, at the owner's instruction of 2026-12-05; the owner
decides. One of the four perspectives (stories 16 to 19).

**Pages removed** (the owner, 2026-12-06: "remove all of these pages: Since, Progress, Forecast, Focus. These were a
mistake, you thought i was asking you to make more dashboards, i was asking to use these as guidance in developing the
Query system"). The default dashboard this story describes, and its link in the nav bar, are gone; the step stays a step of
the model query, asked on the Query page (`$system | progress`), and the old address `/progress` opens the Query page on it. Read the "page" below
as that query's answer.

Tests: tests/test_perspectives.py, tests/test_react_pages.py::test_a_removed_perspective_page_opens_the_query_page_on_its_step

**Who:** the owner, judging whether the system is getting its work done.
**When:** at a check-in, or before saying how things are going.
**In their words (2026-12-05):** "what progress has been made".

**Done when:** the Progress page says, for each goal, how far it is from its setpoint now and at the window's start,
whether it closed or opened, how fast, when it would be met at that speed, and how many items finished; with each
goal's path over the window and the items finished each step.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open Progress in the nav bar | a row a goal: status, what it keeps, its value now, "closer by 3 tasks (of 12)" or "met all 1h" | Which goals moved toward their setpoint, and which away? |
| 2 | read *closing an hour* and *met in* | the gap's speed (negative: opening) and when it would close at it | How fast, and when will it be done? |
| 3 | read *items finished* | the items of what each goal's stock counts that finished in the window | How much work got done? |
| 4 | read *Items finished, a bar each step* | a bar a step, a shade a materialization | Is the work getting done steadily? |
| 5 | read *Each goal's value over the window* | a sparkline a goal, its allowed band shaded | What path did each goal take? |

## The mockup

```
┌ Each goal: how far, and how fast ───────────────────────────────── Table ──┐
│  $slice | progress | as table                                              │
│  goal                 status keeps  now  over the window        closing/h  met in  items finished │
│  tasks-running-held   stuck  <= 10   19  further by 3, off by 9    −25.5            936           │
└────────────────────────────────────────────────────────────────────────────┘
┌ Items finished, a bar each step ── Time chart ┐┌ Each goal's value over the window ─ Table ┐
│ $slice | materializations | moved                   ││ $slice | goals | show name, y over window, │
│  | where finished = 1 | count by time,         ││   allowed lo, allowed hi | as table        │
│  materialization | as time-chart  (bars)            ││ (a sparkline each, its band shaded)        │
└────────────────────────────────────────────────┘└────────────────────────────────────────────┘
```

## What this asks of a model

For modelling agents (`ergostat help stories 17`):

- **Every goal has a setpoint and a sensor reading its stock** (docs/MODELLING-WELL.md section 2, *One goal per loop,
  with a clear setpoint and tolerance*): progress is measured toward a setpoint, from the stock's level over the window.
- **The stock is counted by a materialization that declares its finished states** (docs/MODELLING-WELL.md section 3,
  *Declare the states*), so a goal's done counts are known.
