# Bible check: a resident's sessions, and Claude Code's subagents (configuration, no new component)

> **Status: built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
> For [docs/proposals/re-entrant-residents.md](../../proposals/re-entrant-residents.md) section 6. By the Bible's 4.4,
> step 1: what was tried for each new box, and why none needs a new component or a new shape. The new code is
> model-query readings and steps (the Bible's 5.1a: ordinary reviewed code) and two relations on the built-in `session`
> projection. Review: below, by a reviewer who did not write it (section 5).

## 1. What the page must show

A resident may now run several sessions at once (one per item, per topic, or a pool), and the watcher records Claude
Code's own sessions and subagents. The owner asks of these pages:

1. Which sessions does this resident have now, what does each hold, and how full is each one's context?
2. Who worked on what, and when (and did one slow session hold the others up)?
3. What waits, and for which session (or for a session at all)?
4. What is this one session doing; what does it hold; what did it spawn; can I talk to it?
5. Which subagents ran, under whom, how deep, for how long and at what cost?

## 2. Each box, the shape its data has, and the component that draws it

| Question | Shape | Component and options | Why it fits (and what else was tried) |
|---|---|---|---|
| 1. its sessions now | S2 Table | **C1 Table**, `on: {click: link}` (B1), `quiet: true` | one row a session, plain columns. A Transcript beside the list was **not** used: the owner's rule of 2026-11-29 ("a table of a block's sessions opens that page, never a Transcript beside the list") |
| 2. who worked on what, when | S2, profile *spans* | **C5 Spans**: `lane: {column: key, link: session}`, `start: started`, `end: ended`, `label: items`, `range: window` | a Gantt of turns, one lane per session. C3 Time chart (a count of turns over time) loses which session; C6 Graph has no time |
| 3. what waits | S2 Table | **C1 Table** (the existing `queue` panel), one more column, `session` | unchanged component; the step's rows gain a column and a kind (`seat`: waiting for a session) |
| 4a. one session's conversation, and a message to it | S10, profile *transcript* | **C18 Transcript** with `send: {about: session, when: running}` | the option exists (built for story 13, [transcript-send.md](transcript-send.md) names `about: session`); the session page just does not configure it yet |
| 4b. what it holds; what it spawned | S2 Table | **C1 Table**, B1, `quiet: true` | rows of related items (`follow holds`, `follow subagents`): the same as story 10's related things |
| 5a. subagents, newest first | S2 Table | **C1 Table**, B1 | |
| 5b. when each ran | S2, profile *spans* | **C5 Spans** from `stays` (each item's states as spans) | as story 4's states as spans |
| 5c. spent by session | S2 (category and measure) | **C4 Bars** | |
| 5d. running now, and spent | S2 | **C1 Table** (or C2 Stat tiles from the same rows) | |
| the head and *Now* lines | S11 Document (fields) | **C8 Document**, as today, with three more readings | |

No box needs an option a component lacks, and none needs a shape outside section 2. The hierarchy (a lead over the
desk) is drawn where it already is: the Blocks and Dynamics diagrams (C9, C10) show the two resident blocks and the flow
the lead's valve feeds; a milestone's page shows its tickets through the group relation (story 10), and its progress.

## 3. Considered and not proposed

- **A "sessions tree" (C6 Graph of sessions, parent to child).** It would draw the fan-out as a tree. Not proposed now:
  the session page's two tables (what it holds, what it spawned) answer question 4 one level at a time, and the depth
  column answers question 5. If the owner wants the whole tree in one picture, it is C6 with `layout: down` fed by a
  model query `... | as graph` over the `parent` relation: a query step, not a component, and its own proposal then.
- **A chat panel per session on the agent page.** Refused by the owner's rule above; the session's own page has it.

## 4. Cost

Configuration in `ergostat/web/ui/src/lib/designs/current.json` (the agent page's three panels, the session page's
three), no `.tsx`. Code: the readings `sessions live`, `waiting for a session`, `sessions by`; the `sessions` step's
columns `key`, `holds`, `process`, `context`, `last turn`; the step `turns`; `queue`'s `session` and kind `seat`; the
relations `holds` and `parent`. Tests: the example's dashboards asked of `/api/query`
(tests/test_resident_desk_example.py), the pages' smoke test (tests/test_react_pages.py).

## 5. Review

(For a reviewer who did not write it: approve, reject, or "an option on C-N instead", with why.)

## 6. The owner's decision

(Awaiting the owner.)
