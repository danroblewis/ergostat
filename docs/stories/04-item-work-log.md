# Story 4: an item's work log

Status: **built** (2026-11-30). The direction was agreed with the owner (2026-11-30): Session stays its own materialization,
related to its Task by `relations:`; the item page leads with one timeline. Every open question was answered as
recommended (the owner, 2026-11-30: "all as recommended, please do all of those"; *The owner's decisions*, below), and
the mockup and its seven gaps are built: `current`'s `item` page (every design's item page: v1 to v5 draw it), with
the story1 fixture's own Session on a task and a fixer's run that took it (tests/test_item_work_log.py,
tests/test_react_item_work_log.py). How to relate a model's sessions to its items: docs/MODELLING-WELL.md section 4.

Tests: tests/test_item_work_log.py, tests/test_react_item_work_log.py

**Who:** the owner, at work on a small job system, where each item is nuanced and the work on it is spread over
its own events, the Claude Code sessions that worked on it, and the block runs that touched it.
**When:** they open one item (a Task, their own materialization `task`) to see what was done on it, by whom, and what was
said, in order.
**In their words (2026-11-30):** "I frequently want to know item-specific details ... each item is nuanced ... I
want to see something like a 'work history' for an item, including transcripts and logs. That might exist on the
item page, but it doesn't feel like a work log, and the history is only at the very bottom. Some of the 'work log'
things would be connected items: a Task would have its own history about the events that contribute to its state,
but I am looking for claude code session jsonl events, and those are in the Session projection ... Maybe we should
have relational projections?"

**Done when:** an item's page opens on a short summary and then its work log, one timeline of its own events, its
related items' events (its sessions, each transcript inline and folded) and the block runs that touched it (each
run's log a click away), in time order. Every event is stored once, in the record, and read through the relation,
never copied into the item.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open an item (a Task) | its name, state and how long, its related items in a line, its states as one band | What is this, and where is it? |
| 2 | read on | its work log right under that: its events, its sessions, the runs that touched it, newest first | What was done on it, and by whom? |
| 3 | open a session's row | the session's conversation in place, as the session's page draws it, tool calls folded | What did the AI say and do? |
| 4 | open a run's row | the run's log, its last lines, and its outcome | What did the program do with it? |
| 5 | choose "sessions" or "runs" above the log | only those rows | Show me just the AI's work, or just the programs'. |
| 6 | open "More about it" | how it compares, its fields among its peers', its numbers, its fields | The rest, when I want it. |

## What this asks of a model

For modelling agents (`ergostat help stories 4`). The work log reads an item's related items through relations, never
copies of their events. For the story to be possible (docs/MODELLING-WELL.md section 4, *Relate the work to the item it
is about*):

- **Sessions related to the items they worked on**: the materialization of AI sessions (a field shown as `claude-session`)
  declares the relation on the field naming the item, `relations: {task: {materialization: task, inverse: sessions}}`,
  folded from what the session's events carry (a hook's data, or a `functions:` entry reading the branch or folder).
  The item's materialization gains the inverse and declares nothing. Ergostat guesses nothing: a session naming no item is in
  no work log. A field that names the item but is not a relation (`task_id: text`) is migrated to one; a structural
  change never drops or renames this relation away. `check` notes a sessions materialization related to nothing
  (`sessions-unrelated`).
- **The blocks that work items take them** (`takes:`), so each run names the item it took (`ergostat.run`'s `item`,
  inverse `runs`); nothing else to declare.
- **The item's materialization declares its states** (section 3, *Declare the states*), for the head's band of its states.

## The model it reads

The owner's Session stays its own materialization (Claude Code's session lines, keyed by the session's id), and says which
Task each session worked on. That one relation is the whole link. The Task gains nothing: the inverse is derived.

```yaml
materializations:
  session:                         # the owner's own: Claude Code's session lines (claude.* events), a session each
    key: data.session_id
    fields:
      task: {type: text}           # folded from whatever names the task in the session's events (question 3)
    relations:
      task: {materialization: task, inverse: sessions}    # a session works on a task; a task's sessions, derived
```

A block's runs need the same, once, in ergostat's own `ergostat.run` (gap 3): a run already records the item it took
(`runs`' `item` column); declared as the relation `item`, its inverse `runs` is the runs that touched an item.

## Mockup (1280 wide): a Task's page

```
ergostat  System jobs v   Overview  Diagrams  Query  Inbox  Goals  Agents   task                     [last 7d v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 jobs / task / T-42                                                                                      Up to task
 task  T-42  Add retries to the nightly export                                                                 (A)
 state review, entered 2h ago · first 2d ago · latest session.ended, 2h ago · 3 sessions · 5 runs · 4.10 USD

 ┌──────────────────────────────────────────────────────────────────────┐ ┌──────────────────────────────────────┐
 │ Its states                                                       (B) │ │ Related                          (C) │
 │ todo ▕▏doing ▕█████████████████████▏review ▕██████▏                  │ │ parent     epic E-7     underway     │
 │ 2d ago                     1d ago                          now       │ │ blocked by T-40         done         │
 └──────────────────────────────────────────────────────────────────────┘ │ sessions   3 · runs 5                │
                                                                          └──────────────────────────────────────┘
 Its work log                                                                                                  (D)
 its own events, its sessions' and the runs that touched it, newest first
 show: (•) all  ( ) its own  ( ) sessions  ( ) runs      [ search its work log ]  1 to 50 of 214  Prev  Next
 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 18:20  task.moved          by reviewer-bot         doing → review
 18:19  ▸ AI session S-3    Claude Code · 14 turns · 38k tokens · 1.20 USD · 22m · ended                   session
 17:57  run of tester       program block · ran · 1m 40s · "41 passed"                       ▸ its log    run
 17:40  ▾ AI session S-2    Claude Code · 31 turns · 92k tokens · 2.70 USD · 48m · ended                   session
        │ user       Add retries to the export (T-42). The job fails on a 503 from the store.                turn 1
        │ assistant  I'll read the export job first.
        │   › Read  jobs/export.py                                                                  2.1k in
        │   › Bash  pytest tests/test_export.py -q                                                  0.4k out
        │   ‹ 1 failed: test_retry_on_503 …                                          Show all 24 lines
        │ ✻ thinking (412 tokens)
        │ assistant  The client never retries. I'll wrap the upload in a bounded retry …           turn 2
        │ … 29 more turns                                                   Open the session's page
 16:52  ▾ run of runner     AI block · failed: exit 1 · 41s · 0.08 USD                       its log ▾   run
        │ 16:52:03  claiming slot for T-42
        │ 16:52:41  error: no slot free (4 of 4 taken)                              Show all 212 lines
 16:50  task.claimed        by runner               todo → doing     claimed_by set to runner
 …
 2d ago task.created        by intake               → todo           title, priority, parent set

 ▸ More about it   (how it compares · its fields among its peers' · its numbers · its fields)                 (E)
```

## Each box: component and query

| Box | Component | Query | Options |
|---|---|---|---|
| A, head | C8 Document, fields | model: `all \| item $item \| items \| show name, state, entered, first, latest, last, sessions n, runs n, cost \| as document` (gap 6 for the counts and cost) | `crumbs: address, kind: "{materialization}", trail: true, layout: row` |
| B, its states | C5 Spans | preset `item-state-timeline` (built: `item $item \| items \| spans`) | `size: l`, `fit: true`, `label_at: inside`, `range: spans` |
| C, related | C1 Table | model: `all \| item $item \| items \| relations \| as table` (built) | columns relation, other (`link to item`, `text: "{name}"`), state; `size: s`; `says: "Waiting on {waiting on}."` (built) |
| D, work log | C7 Log | model: `all \| item $item \| items \| with runs \| with sessions \| events \| where via = $show \| as log` (gaps 1, 2, 3, 4) | `changes: true, page: 50, filter: [query], open: {session: transcript, run: log}` (gap 5), `live: true`; `variables: show: {values: {sql: "select 'itself' union all select 'sessions' union all select 'runs'"}, default: all}` (gap 7) |
| E, more about it | a row, `collapsed: true` | the item page's panels as built: `compare` (C4), `placed` (C1), `numbers` (C3), `fields` (C8) | unchanged |

`with runs | with sessions` reads: the item, the runs that touched it, then the sessions of every row that has a
`sessions` relation. That covers the Task's own sessions (the inverse of Session's `task`) and each AI run's
sessions (`ergostat.run` already declares `sessions`). No query of the panels needs SQL, PromQL or the events
language. The one SQL is the `show` variable's three words: a variable's `values` is a query today and cannot be a
list written out (gap 7).

What leaves the item page: the `History` log and the `Its AI sessions' conversation` transcript at its foot. Both
are D now. The session's own page keeps its Transcript as its main panel.

## The gaps

Each is ordinary reviewed code; none is a new component (D's inline transcript is question 1). Every event stays
where it was recorded, read by its item's key through the record's index, never copied into the Task and never
read by scanning the record.

1. **`follow` by a relation's inverse name.** Today `follow FIELD` follows only a relation the materialization declares
   itself. A Task declares none, so `follow sessions` (Session's `task`, from the other side) is refused. *Kept:*
   the item index already keeps every link both ways, one row per link, indexed by the item and by the id it names
   (SPEC, *Relations*). The inverse is one indexed lookup, with no new column.
2. **An expand step `with REL, ...`:** the rows kept, and the items each row's relation `REL` names (or its inverse)
   added, one hop, rows of materializations without `REL` left as they are. The merged rows carry `via` (`itself`, or
   the relation they came by). It is `follow` that keeps where it came from, so one log reads an item and what is
   related to it. At most 200 items in all; past that it is cut, and the log's `read` line says so. *Kept:* one
   `item_links` lookup per row, as in 1.
3. **`ergostat.run` declares `item` a relation** (to any materialization, inverse `runs`), so an item's runs are one
   lookup. *Kept:* the index already derives a run's object from its `agent.started` as it arrives. Its link row is
   written with it. When the index drops a block's runs past its newest 200 (`runitems.KEPT`), the link rows are
   kept (one small row a run, pruned with the record), so an old item's runs are still found, and each run's two
   events are read by its id while the record keeps them (as its page reads them today). This also means
   `follow`/`with` reads a relation naming several materializations (today `follow` refuses one).
4. **Several items' events as one history:** `events` after more than one item answers each item's history (its
   events with each one's move and field changes, as one item's does today) merged by time, a page at a time, with
   `via` on each row. Today several items answer the plain event query, without `changes`. *Kept:* each item's
   history is its own fold (spec/items: one item's events by its key, indexed), kept until something new of it is
   recorded. A page reads the newest 50 of the merge, never the items' whole record at once.
5. **A C7 Log option `open`:** `{session: transcript, run: log}`. A session's `claude.*` lines are folded into one row
   with its turns, tokens, cost and time, opened in place and drawn as C18 draws turns (its `fold`, `cut`, `margin`).
   A run's row opens to its log's last 15 lines (Story 3, gap 7: a run's `log`). Today C7's `fold` folds runs of
   identical events, opened beside the page. *Kept:* a session's lines are its own events, by key; a run's log is the
   one file its object names. This reuses the Transcript's drawing inside the Log, which is why it is question 1.
6. **An item's counts by relation** (`sessions n`, `runs n`, and `cost`, the sum of its runs' and sessions' cost)
   for the head. *Kept:* the counts are `item_links` rows by relation for the one item. The cost is each linked
   item's `cost_usd` field (`item_fields`, by id). Neither is read from the record.
7. **A variable's `values` written out as a list** (`values: [itself, sessions, runs]`), a small option of
   `variables:`, so D's choice needs no SQL. *Kept:* nothing is read; the words are the configuration's.

## What is reused

- `relations:` as SPEC already defines them (field, `materialization`, `inverse`), and `item_links`, both ways.
- `follow` (approved 2026-11-29), extended. One item's history (C7 `changes: true`) and `item $item | items | spans`,
  `relations`, `compare`, `placed`, `numbers`, `fields`, as the item page has them.
- The Transcript's drawing (C18) and its turn margin. The session's own page as it is.
- `ergostat.run`'s `sessions` relation (a run's AI sessions), already declared.
- Rows (`collapsed: true`), dashboard variables, `live: true`, C7's `page` and `filter`.

## The owner's decisions (2026-11-30: "all as recommended, please do all of those")

1. **The inline transcript is a Log option** (`open: {session: transcript, run: log}`) that draws a session's turns
   with the Transcript's (C18) own code, opened in place; the panel asks the one session's events, never the component.
2. **The work log is newest first**, with an `order` option on C7 (`newest`, `oldest`) for one that reads as a diary.
3. **A session learns its task from the owner's own field on Session** (a hook's data naming the task, or a model's
   `functions:` entry reading its branch or folder), declared as a relation. Ergostat guesses nothing: a session naming
   no task is in no work log.
4. **`ergostat.run` names its item for every block** (the relation `item`, inverse `runs`), and those links are kept
   past the 200-run cap (the index's `run_links`, layout 20, pruned with the record).
5. **The work log leads every item page**; with no relations it is the item's own History, moved up under the summary.

## What was built

- Gap 1: `follow` by a relation's inverse name, and through a relation naming several materializations (or any).
- Gap 2: `with REL, ...`, each row's `via` and `from`, at most 200 items in all (cut, and said).
- Gap 3: `ergostat.run`'s `item`, a relation to any materialization; `run_links` in the item index (layout 19 to 20).
- Gap 4: several items' events as one history (the log's profile `work`), paged; `where via = X` asked before reading.
- Gap 5: C7 `open` and `order`; a session one row (turns, tokens, cost, how long, state), a run one row (block,
  rung, outcome, took, cost, its last line); a run opens to its `log` reading, Story 3's gap 7 (built there, reused
  here: its file's last lines while kept, else what it said).
- Gap 6: an item's `sessions n`, `runs n` and `cost` (its sessions' and runs' `cost_usd`), for the head.
- Gap 7: a variable's `values` written out as a list (`values: [itself, sessions, runs]`); and `usd`, a format of a
  column's words (`{cost|usd}`).

Screenshots at 1280 wide beside the mockup: `story4-head-{light,dark}.png` and `story4-work-log-{light,dark}.png`
(made by tests/test_react_item_work_log.py with `STORY_SHOTS=DIR`). Differences from the mockup: the `show` choice
is the dashboard's top row (a select), and a task with no name says its id as its name.

## Open questions (with a recommendation each; answered above)

1. **Is the inline transcript an option of the Log, or a composition of two components?** *Recommend an option
   (`open: {session: transcript}`)* that draws a session's turns with the Transcript's own code, opened in place.
   The fallback needs nothing new: a session's row opens its page beside this one (B3), which is less like a work
   log.
2. **Newest first or oldest first?** *Recommend newest first*, as History is, with an `order` option on C7 (C18 has
   one) for an owner who wants it to read like a diary.
3. **How does a session learn its Task?** *Recommend the owner's own fold*: a field of Session from whatever its
   events say (a hook's data naming the task, or one of the model's `functions:` reading its branch or folder).
   Ergostat guesses nothing (invariant 12). A session naming no task is simply not in any work log.
4. **Should `ergostat.run` name its item as a relation for every block, and keep those links past the 200-run
   cap?** *Recommend yes*: it is ergostat's own bookkeeping about runs, not a unit of work, and without it an old
   item's runs vanish from its log.
5. **Does every item page lead with the work log, or only where a materialization declares relations?** *Recommend
   every item page* (the `current` design's `item`). With no relations it is the item's own events, as History is
   now, only moved up under the summary.
