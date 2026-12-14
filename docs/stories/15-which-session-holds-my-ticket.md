# Story 15: which session holds my ticket, and what did it say last time

Status: **proposed** (2026-12-04), for [re-entrant-residents.md](../proposals/re-entrant-residents.md); its mockup is
that proposal's section 6, to go to the owner as a mockup. Built ahead of approval as a prototype, at the owner's
instruction of 2026-12-04; the owner decides. It extends [story 13](13-a-chat-with-a-resident-agent.md) (one resident,
one chat) to a resident with many sessions.

Tests: tests/test_resident_sessions.py, tests/test_resident_assign.py, tests/test_resident_fanout.py, tests/test_resident_desk_example.py, tests/test_react_pages.py::test_a_resident_of_many_sessions_agent_page_and_a_session_page_draw

**Who:** the owner, with a resident whose work is shared out between sessions: one per ticket, or per topic (the
example: a support desk with a login session, a billing session and a docs session, and a lead over it).
**When:** a ticket comes back, or the desk seems slow, or the lead's milestone is not closing.
**In their words (2026-12-04, condensed):** a resident bound to an item, which wakes when that item has news; the same
conversation picks it up again when it comes back; residents bound to bigger things that hand work out and gather what
was found.

**Done when:** on the resident's agent page, on the first screen, the owner can say

1. which sessions it has now, what each holds, how full each one's context is, and what each cost;
2. who worked on what, and when, and whether one session's turn held the others up;
3. what waits, and for which session, or for a session at all;

and from any row reach the session's own page, which shows its conversation with a box to say something to it, and
what it holds. On a ticket's page, the session that held it and its conversation about it, both visits if it came
back. On a milestone's page, its tickets and how many are done.

**Not:** a transcript beside the list of sessions (the owner's rule of 2026-11-29: a row opens the session's page).

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open the resident's agent page (`/agents/desk`) | its head: a session per topic, at most 3, how many hold items; Now: which session is busy and how many wait for a session | What is it doing now, and how is its work shared out? |
| 2 | read *Its sessions* | a row a session, live ones first: its key, state, what it holds, turns, context, cost, last turn | Which sessions does it have, what does each hold, how full is each, and what did each cost? |
| 3 | open the model's *Desk* page | who worked on what, when: a lane a session, a span a turn labelled with its items | Who worked on what, and did one session's turn hold the others up? |
| 4 | read the queue | what waits for its next round, each with its session's key, or waiting for a session | What waits, and for which session? |
| 5 | click a session's row | the session's page: its conversation with a box to say something to it, and what it holds | What did it say, and can I tell it something? |
| 6 | open ticket/3's page, after it came back | the session that held it, both visits, and its conversation about it in the work log | What did it say last time about my ticket? |
| 7 | open a milestone's page | its tickets and how many are done | Is the lead's milestone closing? |

## What this asks of a model

For modelling agents (`ergostat help stories 15`), so a structural change keeps the page possible:

- **The resident is one block** (`type: ai`, resident) with the goal it holds and its `out:` (docs/MODELLING-WELL.md
  section 2, *One goal per loop, with a clear setpoint and tolerance* and *Steps are actuators, each with `out:`*);
  its `resident:` `sessions:` say what a session is per (`by:` an item, or a field such as the topic) and at most how
  many (`most:`).
- **The items it shares out are a materialization's items**, each with the field its sessions are keyed by, and their
  members named by `items.with:`, so a session is given only what it holds.
- **The session kind keeps its relations** (`holds`, `held`, and their inverses `held_by`, `sessions`), so an item's
  page reaches the sessions that worked on it (docs/MODELLING-WELL.md section 4, *Relate the work to the item it is
  about*).
- **A fan-out names its parent** (a lead's tickets citing their milestone), so the milestone's page counts them
  (docs/MODELLING-WELL.md section 3, *What caused what: the fan-out and the join*).
