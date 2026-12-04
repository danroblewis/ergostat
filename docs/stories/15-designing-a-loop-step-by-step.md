# Story 15: designing a loop step by step, and seeing what each step does

Status: **proposed** (2026-12-04), to be built as a prototype ahead of approval at the owner's instruction of that day;
the mockup is **pending the owner's approval**. The feature:
[docs/proposals/designing-loops-step-by-step.md](../proposals/designing-loops-step-by-step.md); its Design Bible
additions: [docs/bible/proposals/loop-design.md](../bible/proposals/loop-design.md).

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
| 1 | `ergostat loop-design new tonight --goal queue-short` | the canonical loop: four parts, the reviewer a person; its test run: settles 2 items over its ceiling | What does the simplest loop do? |
| 2 | open its page | the loop as a block diagram; the response over the test (ceiling lowered at 3 h, arrivals doubled at 6 h); the scores in words; the moves I could make, each already tried | Is it good enough, and what could I do? |
| 3 | make "raise the gain 2 → 8" | the new response, the old one beside it in a lighter ink; the verdict: better, settles within its tolerance | What did that change do? |
| 4 | put in "the reviewers take 15 minutes to start" | it keeps swinging; the verdict: the test got harder, not worse; a new epoch | What does the real world do to my design? |
| 5 | make "tune by SIMC", then "add integral action" | the swinging stops, the offset goes; the rule said with its numbers | What would a control engineer do here, and why? |
| 6 | click step 1 in the steps table | every panel as it was at step 1 | What did it look like then? |
| 7 | `ergostat loop-design new backlog --goal backlog-low --reduce`, then `expand` twice | my own backlog loop stripped to its controller and valve, then its limit and its delay put back, each step's effect seen | What does each part of my real loop do? |
| 8 | an AI agent designs `tonight-ai` through MCP | its steps on the page beside mine, each with its rung and why | Does an AI design as well as I do, and how? |
| 9 | `ergostat loop-design adopt tonight --print` | the blocks to put in the model, without the test or the reality; a warning when the valve must read its rate | How do I take this into my model? |
