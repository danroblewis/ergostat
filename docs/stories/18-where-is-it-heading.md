# Story 18: where is it heading

Status: **built** (2026-12-05) as a prototype ahead of approval, at the owner's instruction of 2026-12-05; the owner
decides. One of the four perspectives (stories 16 to 19).

**Pages removed** (the owner, 2026-12-06: "remove all of these pages: Since, Progress, Forecast, Focus. These were a
mistake, you thought i was asking you to make more dashboards, i was asking to use these as guidance in developing the
Query system"). The default dashboard this story describes, and its link in the nav bar, are gone; the step stays a step of
the model query, asked on the Query page (`$system | forecast`), and the old address `/forecast` opens the Query page on it. Read the "page" below
as that query's answer.

Tests: tests/test_perspectives.py, tests/test_react_pages.py::test_a_removed_perspective_page_opens_the_query_page_on_its_step

**Who:** the owner, deciding whether to act before something goes wrong.
**When:** a stock is rising or falling, or a goal looks close to its bound.
**In their words (2026-12-05):** "predictions of the system's future state".

**Done when:** the Forecast page carries each stock ahead from its recent flows: its net rate an hour with its band,
its level a window ahead, when it is back within (or off) its goal's bound, when it is empty; and says how plainly.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open Forecast in the nav bar | a row a stock: now, net an hour, ±, a window ahead, and in words ("rising 18 tasks an hour (± 6); tasks-running-held: not back within <= 10 at this rate") | Where is each stock heading, and how sure is that? |
| 2 | read a stock with a goal | when it crosses its goal's bound at this rate, either way | Will a goal go off, or come back, and when? |
| 3 | read *Levels over the window* | each stock's level over the window | What are the lines fitted to? |
| 4 | read *How it is worked out* | "a straight line through the last 1h's 58 levels (least squares: its slope the net flow), its band two standard errors of the slope, carried 1h ahead" | Can I trust it? |

## The mockup

```
┌ Where each stock is heading ────────────────────────────────────── Table ──┐
│  $slice | forecast | as table                                              │
│  stock          now       net an hour   ±     a window ahead               │
│  tasks-running  20 tasks  25.5          27.3  180   steady at 20 tasks; …  │
└────────────────────────────────────────────────────────────────────────────┘
┌ Levels over the window ── Time chart ┐┌ How it is worked out ───── Document ┐
│ $slice | stocks | as time-chart      ││ $slice | forecast | first 1 |        │
│                                      ││   show method | as document          │
└──────────────────────────────────────┘└──────────────────────────────────────┘
```

**Not yet:** the line drawn ahead of now on the time chart (the Time chart draws the window only); proposed for the
owner, not built.

## What this asks of a model

For modelling agents (`ergostat help stories 18`):

- **Stocks are measured** (docs/MODELLING-WELL.md section 2, *A named collector and sensor on every feedback path*):
  a stock with fewer than three readings in the window is not measurable yet.
- **Stocks are quantities and flows rates** (docs/MODELLING-WELL.md section 1, *Stocks are quantities; flows are
  rates*): a straight line through a level is its net flow only when the level is a stock's.
