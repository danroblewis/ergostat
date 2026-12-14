# Bible check: a resident's sessions, and Claude Code's subagents (configuration, no new component)

> **Status: built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
> For [docs/proposals/re-entrant-residents.md](../../proposals/re-entrant-residents.md) section 6 and
> [docs/proposals/claude-code-watch.md](../../proposals/claude-code-watch.md) section 4; the user story is
> [story 15](../../stories/15-which-session-holds-my-ticket.md). By the Bible's 4.4, step 1: what was tried for each new
> box, and why none needs a new component or a new shape. The new code is model-query readings, columns and one step
> (the Bible's 5.1a: ordinary reviewed code) and two relations on the built-in `session` materialization. Revised after two
> reviews (section 5).

## 1. What the page must show

A resident may now run several sessions at once (one per item, or per value of a field such as a topic), and the
watcher records Claude Code's own sessions and subagents. The owner asks of these pages:

1. Which sessions does this resident have now, what does each hold, and how full is each one's context?
2. Who worked on what, and when (and did one slow session hold the others up)?
3. What waits, and for which session (or for a session at all)?
4. What is this one session doing; what does it hold; can I talk to it?
5. Which subagents ran, under whom, how deep, for how long and at what cost?

## 2. Each box, the shape its data has, and the component that draws it

| Question | Shape | Component and options | Why it fits (and what else was tried) |
|---|---|---|---|
| 1. its sessions | S2 Table | **C1 Table**, `on: {click: link}` (B1), `quiet: true` | one row a session, plain columns (`id, key, state, holds, turns, context, cost, last turn`), all from the session's item. A Transcript beside the list was **not** used: the owner's rule of 2026-11-29 ("a table of a block's sessions opens that page, never a Transcript beside the list"). The first draft's *process* column (open or closed) is dropped: it lived only in the wrapper's live file, so the row would have been stitched from two stores |
| 2. who worked on what, when | S2, profile *spans* | **C5 Spans**: `lane: {column: key, link: session}`, `start: started`, `end: ended`, `label: items`, `range: window`, `quiet: true` | a Gantt of turns from the new `turns` step, one lane per session. C3 Time chart (a count of turns over time) loses which session; C6 Graph has no time |
| 3. what waits | S2 Table | **C1 Table** (the existing `queue` panel), one more column, `session` | unchanged component; the step's rows gain a column and two kinds (`seat`: waiting for a session; `put off`: its turn did not fit the run's reserve) |
| 4a. one session's conversation, and a message to it | S10, profile *transcript* | **C18 Transcript** with `send: {about: session, when: running}` | the option exists (built for story 13, [transcript-send.md](transcript-send.md) names `about: session`); the session page just does not configure it yet |
| 4b. what it holds | S2 Table | **C1 Table**, B1, `quiet: true` | rows of related items (`follow holds`): the same as story 10's related things |
| 4c. what it spawned | S2 Table | **C1 Table**, B1, `quiet: true` (`follow subagents`) | added with the watcher only |
| 5a. subagents, newest first | S2 Table | **C1 Table**, B1 | |
| 5b. spent under each session | S2 (category and measure) | **C4 Bars**, grouped by `parent_id` (a plain field) | |
| 5c. running now, and spent | S2 | **C1 Table** (or C2 Stat tiles from the same rows) | |
| the head and *Now* lines | S11 Document (fields) | **C8 Document**, as today, with three more readings | |
| one block, many sessions, in the Blocks view | (C10's block caption) | **C10**, its caption's text: `AI, resident, a session per topic, at most 3` | text the `resident` mark already carries; no new option |

The first draft's "when each subagent ran" (C5 from `stays`) is dropped: `stays` has no span profile and `spans` follows
one item; one subagent's own page already draws its states as spans (story 4).

No box needs an option a component lacks, and none needs a shape outside section 2. The hierarchy (a lead over the
desk) is drawn where it already is: the Blocks and Dynamics diagrams (C9, C10) show the two resident blocks and the flows
the lead's valve and the customers feed; a milestone's page shows its tickets through the group relation (story 10),
and its progress.

## 3. Considered and not proposed

- **A "sessions tree" (C6 Graph of sessions, parent to child).** It would draw the fan-out as a tree. Not proposed now:
  the session page's tables (what it holds, what it spawned) answer question 4 one level at a time, and the depth
  column answers question 5. If the owner wants the whole tree in one picture, it is C6 with `layout: down` fed by a
  model query `... | as graph` over the `parent` relation: a query step, not a component, and its own proposal then.
- **A chat panel per session on the agent page.** Refused by the owner's rule above; the session's own page has it.
- **Reading an observed transcript on demand** (without folding it into the record). It would need an endpoint a
  panel calls (4.2's stop); not proposed in this prototype.

## 4. Cost

Configuration in `ergostat/web/ui/src/lib/designs/current.json` (the agent page's two panels and the queue's column,
the session page's two panels, a third with the watcher), no `.tsx`. Code: the readings `sessions live`, `waiting for a
session`, `sessions by`; the `sessions` step's columns `state`, `key`, `holds`, `context`, `last turn`; the step
`turns`; `queue`'s `session` and kinds `seat`, `put off`; the relations `holds` (inverse `held_by`) and `parent`; the
resident mark's caption text. Tests: every page query asked of `/api/query` (tests/test_resident_fanout.py), the
example's dashboards (tests/test_resident_desk_example.py), the pages' smoke test (tests/test_react_pages.py).

## 5. Review

Two reviews of the first draft (commit c4e4961b0), 2026-12-04, by reviewers who did not write it; their points on the
page, and what changed:

- **Review A** would approve the Bible conclusion (no new component), subject to its finding 11 (rounds coupling the
  sessions' timing, which is not a page matter: answered in the main proposal, 4.1). Its finding 15 (one block, many
  sessions, should say so in the diagram) is taken: the C10 caption row above. Its finding 14 (the queries
  unverified; `state` not among the `sessions` columns): every query now parses at this commit except those using the
  new `turns` step; `state` is listed; the fan-out test asks each of `/api/query`.
- **Review B** would approve the page part once its finding 9 (wrong queries in the watch example) is fixed and its
  finding 8 (the *process* column stitched from two stores) is fixed or dropped. Both done: 9 in claude-code-watch.md
  (no `stays` spans, `parent_id`, `sort -started`), 8 dropped (row 1 above).
- Both asked for a user story (A17, B15): [story 15](../../stories/15-which-session-holds-my-ticket.md).

Verdict on the page part, as revised: approve as configuration of C1, C4, C5, C8, C10 and C18, no new component or
shape. The owner decides.

## 5a. As built (2026-12-04)

Built as configuration of C1, C5, C8, C10 and C18, no new component or shape; `npm run check` clean, the build
committed. Two boxes moved, because the agent page holds at most 24 panels (`check`'s limit) and already had 24: its
sessions are the existing *Its AI sessions* table (C1), extended with key, holds, context and last turn; *who worked on
what, when* (C5) is a panel of the model's own dashboard (examples/resident-desk's *Desk*), not of the agent page. The
session page's *What it holds* reads `field holds` (every session's page has it, and a `follow` of a relation the
materialization lacks is refused). Screenshots at 1280 wide, light and dark: the stand-in run and the live run of
examples/resident-desk.

After an independent check, the same day, still configuration only: the session page's send box (C18) reads the
page's `item` (it read a word no page sets and drew nothing); *who worked on what, when* (C5) is drawn over the turns'
own times (`range: spans`, `label_at: auto`: a bar's tickets beside it where they fit, else on hover), not the page's
window, where turns of seconds were slivers, with *Each turn* (C1) beside it as a table; the Desk's tickets are a plain
C1 table (its grouped heads printed a list as raw text). Two drawing fixes in components that exist: the Blocks view's
caption of a resident of many says its sessions, and a loop row moves its stock's sum right so the other loops'
valves' labels and the last actuator's caption never overlap.

## 6. The owner's decision

(Awaiting the owner.)
