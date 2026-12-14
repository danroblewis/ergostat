# Story 19: what matters now

Status: **built** (2026-12-05) as a prototype ahead of approval, at the owner's instruction of 2026-12-05; the owner
decides. One of the four perspectives (stories 16 to 19).

**Pages removed** (the owner, 2026-12-06: "remove all of these pages: Since, Progress, Forecast, Focus. These were a
mistake, you thought i was asking you to make more dashboards, i was asking to use these as guidance in developing the
Query system"). The default dashboard this story describes, and its link in the nav bar, are gone; the step stays a step of
the model query, asked on the Query page (`$system | focus on ($system | goals stuck, correcting)`), and the old address `/focus` opens the Query page on it. Read the "page" below
as that query's answer.

Tests: tests/test_perspectives.py, tests/test_react_pages.py::test_a_removed_perspective_page_opens_the_query_page_on_its_step

**Who:** the owner, with too much on the page to read it all.
**When:** something is off and he wants only what bears on it.
**In their words (2026-12-05):** "what is important — maybe a focus query like `all | focus on (all | materialization
bottle)`".

**Done when:** the Focus page narrows the system to its goals that are not met and what matters around them (their
loops, the flows feeding and draining their stocks, the goals on those stocks), draws their loops, says what happened
to them and where they are heading, and lists the parts kept, each with why; and `focus on (Q)` does the same for any
query on the Query page.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open Focus in the nav bar | the block diagram of the loops of the goals that are off, and "focus on: 1 named, 8 on its loops, 2 feeds or drains it" | What should I look at? |
| 2 | read *What happened to it* | the timeline of only those parts, grouped by part | What happened to what matters? |
| 3 | read *Where it is heading* | the forecast of only its stocks | Will it get better on its own? |
| 4 | read *What it holds, ranked* | the parts under "named", "on its loops", "feeds or drains it", "a goal on it" | Why is each of these here? |
| 5 | write `all \| focus on (all \| materialization task) \| as control` on the Query page | that materialization's loops and what feeds them | Can I focus on something else? |

## The mockup

```
┌ The loops of the goals that are off ─────────────────────────── Diagram ───┐
│  $slice | focus on ($slice | goals stuck, correcting) | as control         │
│  (empty: "Every goal here is met: nothing to focus on.")                   │
└────────────────────────────────────────────────────────────────────────────┘
┌ What happened to it ─── Table, grouped ┐┌ Where it is heading ──── Table ───┐
│ F | happened | as table                ││ F | forecast | show name, says    │
└────────────────────────────────────────┘└───────────────────────────────────┘
┌ What it holds, ranked ─────────────────────────────── Table, grouped by via ┐
│ F | show via, kind, name, state | as table                                 │
└────────────────────────────────────────────────────────────────────────────┘
F = $slice | focus on ($slice | goals stuck, correcting)
```

## What this asks of a model

For modelling agents (`ergostat help stories 19`):

- **Goals close their loops** (docs/MODELLING-WELL.md section 2, *One goal per loop, with a clear setpoint and
  tolerance*): focus follows a goal's loop, so a goal with no controller, sensor or valve brings only itself.
- **Flows connect stocks** (docs/MODELLING-WELL.md section 1, *Material links and information links*): "feeds or
  drains it" follows flow edges, one stock away.
