# Story 16: designing a loop step by step, and seeing what each step does

Status: **built as a prototype ahead of approval** (2026-12-04), at the owner's instruction of that day;
the mockup is **pending the owner's approval**. The feature:
[docs/proposals/designing-loops-step-by-step.md](../proposals/designing-loops-step-by-step.md); its Design Bible
additions: [docs/bible/proposals/loop-design.md](../bible/proposals/loop-design.md).

Tests: tests/test_loop_design_moves.py, tests/test_loop_design_query.py, tests/test_loop_design_record.py, tests/test_loop_design_structure.py, tests/test_loop_design_test.py, tests/test_react_pages.py::test_a_loop_design_s_list_and_show_pages_draw_and_make_a_step

**Who:** the owner, at the CLI or on a loop design's page; an AI agent through MCP; ergostat's program designer when
the owner runs it.
**When:** they want to understand what a loop does and why, by building it up one part at a time: from the canonical
loop (a controller, a valve, a process, a sensor), or from one of their own loops reduced to that, then expanded again.
**In their words (2026-12-04):** "I want to be able to see the behaviour of the control system, step by step,
iteratively, as things are added to it."

**Done when:** a loop design is an object with a page and a history; each step is tried on the same test before and
after it is made, judged against the step before in plain words, and recorded with who made it and their rung; the
response (setpoint, level, error, command) of this step and the step before are on one chart of elapsed time; a step
can be made from the page, the CLI or MCP with the same verbs; truths of the world (a valve that starts late, has a
most, cannot change fast) are put in as reality and never judged as a worse design; nothing in the model or the world
changes until the owner adopts. No new component.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | `ergostat loop-design new tonight --goal queue-short` | the canonical loop: four parts, the reviewer a person; its test run: ends a phase 2 items over its ceiling | What does the simplest loop do? |
| 2 | open its page | the loop as a block diagram; the response over the test (ceiling lowered at 3 h, arrivals doubled at 6 h); the scores in words; the moves I could make, each already tried | Is it good enough, and what could I do? |
| 3 | make "raise the gain 2 → 8" | the new response, the old one beside it in a lighter ink; the verdict: better, settles within its tolerance | What did that change do? |
| 4 | put in "the reviewers take 15 minutes to start" | it keeps swinging; the verdict: the test got harder, not worse; a new epoch | What does the real world do to my design? |
| 5 | make "tune by SIMC", then "add integral action" | the swinging stops, the offset goes; the rule said with its numbers | What would a control engineer do here, and why? |
| 6 | click step 1 in the steps table | every panel as it was at step 1 | What did it look like then? |
| 7 | `ergostat loop-design new backlog --goal backlog-low --reduce`, then `expand` twice | my own backlog loop stripped to its controller and valve, then its limit and its delay put back, each step's effect seen | What does each part of my real loop do? |
| 8 | an AI agent designs `tonight-ai` through MCP | its steps on the page beside mine, each with its rung and why | Does an AI design as well as I do, and how? |
| 9 | `ergostat loop-design adopt tonight --print` | the blocks to put in the model, without the test or the reality; a warning when the valve must read its rate | How do I take this into my model? |

## What this asks of a model

For modelling agents (`ergostat help stories 16`), so a structural change keeps `--reduce` and `adopt` possible:

- **Each goal is held by one loop, with its setpoint and tolerance** (docs/MODELLING-WELL.md section 2, *One goal per
  loop, with a clear setpoint and tolerance*), so `loop-design new NAME --goal G --reduce` finds the loop it reduces
  and the test judges against the goal's own numbers.
- **The blocks between the controller and the valve are built-ins written in order** (a limit, a delay), each with
  `out:` (docs/MODELLING-WELL.md section 2, *Steps are actuators, each with `out:`*), so reduce takes them out and
  `expand` puts them back one step at a time, with the model's own values.
- **Each input flow has a declared `rate:`**, and a valve's flow its equation where it has one (docs/MODELLING-WELL.md
  section 1, *Every flow gets an equation*): reduce reads declared values only, and says it when it falls back to 1
  or to an ideal valve.
- **A block that both decides and acts has a declared `law:`** when it can, so the test can run it; otherwise it needs
  a stand-in, listed as one and never adopted (invariant 11).
