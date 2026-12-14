# Story 3: why am I asked

Status: approved and built (2026-11-30). The four parts were agreed with the owner; the mockup, its gaps and every
open question were approved as recommended ("all as recommended, please do all of those"): the answers are under *Open
questions*, as the owner's decisions, and in NOTES.md. Seen on the fixture with `scripts/story1_serve.py --held`.

Tests: tests/test_why_am_i_asked.py, tests/test_react_why_am_i_asked.py

**Who:** the owner, running ergostat at work on a small job system, opening the Inbox (a decision waits) or a
goal that is stuck.
**When:** the header says "1 for you", or the Goals page shows a goal stuck, and they want to know what to do
before they answer or act.
**In their words (2026-11-30):** "The inbox messages look better, but it's hard to figure out what I'm supposed to
do, same with stuck goals. What I'm looking for are charts and diagrams and lists of things that clearly show what
the reason was for sending me the inbox message, what is connected to what and what's broken, what the likely cause
is, how to investigate the block logs for the relevant items, so like an item-based filter to see AI agent logs and
program logs (whatever logs are relevant to the block)."

**Done when:** from one page, without the terminal, the owner can say what is asked of them, what is off, where on
its loop it stops, what most likely caused it, and has read the run logs and AI transcripts of the blocks on that
loop for one item of it; and their answer stays on the page after they give it.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open an Inbox entry, or a stuck goal | at the top, in one sentence, what I am asked to do (or, for a goal, where its loop stops and who must act); the buttons if it is mine to answer | What am I supposed to do? |
| 2 | read part 1 | the goal's stock against its setpoint over the window, the moment it missed marked | What is off, and since when? |
| 3 | read part 2 | its loop, cut from the Blocks diagram, the step where it stops marked with its word; the parts along it, each with its last reading | What is it connected to, and what's broken? |
| 4 | read part 3 | the cause followed to its root (what `ergostat why` says), who must act and how, the evidence, each a link | What is the likely cause? |
| 5 | choose an item in part 4 | the runs of the loop's blocks that touched that item; a run chosen, its log's end and its AI sessions' transcript | What did the blocks actually do with it? |
| 6 | answer (Accept, Dismiss, Done) | the answer, by whom, when and with what note, where the buttons were; the rest of the page as it was | Did it take, and can I see later why I answered so? |

## What this asks of a model

For modelling agents (`ergostat help stories 3`). The page follows a goal's loop to where it stops; a model on which
that loop is not drawn can only say "nothing acts for it" or "it cannot close". For the story to be possible:

- **Each goal one controlled variable on a stock**, with its setpoint and tolerance (docs/MODELLING-WELL.md section 2,
  *One goal per loop*), its stock read by a named sensor on the feedback path (*A named collector and sensor on every
  feedback path*).
- **Something acts for it**: a block naming the goal (`goal:`) whose `out:` names the flow its work moves (*Steps are
  actuators, each with `out:`*), so its loop closes and its steps (sensor, controller, valve) can each say where it
  stops (failed, never ran, capped, nothing produced, waiting for you).
- **Its stock counts a materialization's items** (`sensor: {materialization: P, state: S}`), so part 4 lists the items holding
  the goal off (`items | where counted`); a stock measured from outside has no items to look closer at.
- **The blocks on the loop take the items they work** (`takes: {materialization: P, at: S, to: [...]}`), so each run names
  the item it took (`ergostat.run`'s relation `item`) and an item's runs, logs and an AI block's transcripts are found
  (nothing to declare for the sessions: a run names its own).

## Where the page is

Two pages, one layout; each is configuration only.

- **An Inbox entry's page** is the item page of the materialization `ergostat.inbox` (a design's `items:
  {ergostat.inbox: ...}`, binding `$item`), at `/ergostat.inbox/KIND/KEY`. The Inbox list (its `decisions` panel)
  links each entry's title to it. The goal the entry is about is found by the model query's new select step
  `about $item` (gap 1).
- **A goal's page** (`pages.goal`, binding `$goal` and `$item`) puts the same four parts first, its runbook, fields
  and history after them, folded in a row ("More about this goal"). Its queries say `goal $goal` where the entry's
  say `about $item`.

An entry about no goal (a modelling request about a materialization, a breaker on a block) has no part 1: the panel is
`quiet`, and parts 2 to 4 are of the parts it names (`about $item` selects them: a block's loops, a materialization's
items).

## Mockup (1280 wide): an Inbox entry about a goal

```
ergostat  System jobs v   1 for you   Overview  Diagrams  Query  Inbox 1  Goals  Agents          [last 6h v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 jobs / inbox entry / change c9d2e1                                                                   Up to Inbox
 Goal queue-held: keeps queued ≤ 4 (suggested from the record)                     from fixer · program · 4m ago
 ┌ A ─ What you are asked ──────────────────────────────────────────────────────────────────────────────────────┐
 │ Accept a new goal on queued: nothing holds it now, and it ran to 9 three times today.                        │
 │ change   + queue-held: {stock: queued, hold: "<= 4", tolerance: 0, system: jobs}        (6 lines, diff ▸)    │
 │ evidence the judge: passed · the fit: none recorded · nothing would act on it yet (2 more ▸)                 │
 │ [Accept the change]  [Dismiss it]                                                                            │
 └──────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
   after it is answered, in the same place:  accepted by owner, 18:42 (12m ago) · note "hold it; add a valve"

 1  What's off                                                                                              (B)
    queued: now 7, it should be ≤ 4 · missed at 14:05, 3 times today · widening by 2 an hour
    9 ┤                                         ╷missed 14:05              ╷missed 17:20
      │           ┌─┐                           │  ┌──┐   ┌───┐            │ ┌──────
    4 ┤╌╌╌╌╌╌╌╌╌╌╌│╌│╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌┼──┘╌╌└───┘╌╌╌└────────────┼─┘╌╌╌╌╌╌   setpoint ≤ 4 (shaded under)
    0 ┼───────────┘ └───────────────────────────┘──────────────────────────────┘
      12:00            13:00            14:00            15:00            16:00            17:00            18:00
    What acted   dispatcher  ▬  ▬    ▬▬   ▬                                     ▬  ▬                          (C)
                 runner      ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬╳ failed 14:02 ··· no run since ···········

 2  What it's connected to                                                                                  (D)
    r ─→ Σ ─→ [ decide  dispatcher ] ─→ [ start  runner ] ─→ Σ ←─ d ─→ [ queued ] ─→ y
              program block              AI block                          7
                 ↑                        STOPS HERE: failed 14:02,               │
                 └──────── [ count  queued-count ]  ←─────────────────────────────┘
                            program sensor · read 7, 1m ago
    stuck at runner: its last run failed (exit 1: "no slot free"), and nothing has run it since.

    part         name            filled by     rung      last                                                  (E)
    sensor       queued-count    queued-count  program   read 7, 1m ago
    controller   queue-held      dispatcher    program   decided "start 2", 4m ago
    valve        start-job       runner        AI        failed 14:02: exit 1, "no slot free"   ← in red, its word

 3  Likely cause                                                                                            (F)
    root       a block failing: runner (AI block) has failed 4 runs in a row since 14:02
    who acts   you: look at its last run's log, then retry it, or lower its seats
    how        ergostat block runner --retry
    holds      7 jobs in queued, waiting 3.1 h in all
    evidence   runner's run 14:02 failed: "no slot free" ▸ · pool slots: 4 of 4 taken since 13:58 ▸ ·
               job/812 in queued 4h, its peers' p90 40m ▸

    where its loop stops, step by step                                                                      (G)
    the sensor read 7, 1m ago                                            ok
    dispatcher decided "start 2", 4m ago                                 ok
    runner has failed 4 runs in a row since 14:02                        it stops here

 4  Look closer: its items                                                                                  (H)
    item       name                 state    in it for   why it is not done
    job/812    nightly-export       queued   4h 02m      held by runner: failing since 14:02          ◀ chosen
    job/815    image-resize         queued   3h 10m      held by runner: failing since 14:02
    job/820    report-weekly        queued   1h 45m      held by runner: failing since 14:02
    … 4 more · show

    runs of its loop's blocks that touched job/812                                                         (I)
    when            block        rung      outcome                     took    cost       said
    14:02 (4h ago)  runner       AI        failed: exit 1              41s     0.08 USD   no slot free     ◀ chosen
    13:58 (4h ago)  dispatcher   program   ran                         1s      –          start 2
    13:31 (5h ago)  runner       AI        ran                         2m 10s  0.21 USD   started job/798

    its log, the last 15 lines (run 14:02 of runner)                                                       (J)
    14:02:03  claiming slot for job/812
    14:02:41  error: no slot free (4 of 4 taken)                                          Show all 212 lines

    its AI session's transcript (session/runner-7f2a)                                                      (K)
    user      Start job/812 (nightly-export) on a free slot. …
    assistant I'll check the pool first.
      › Bash  ergostat pool slots --json                                                     turn 1 · 2.1k in
      ‹ 4 of 4 taken: job/790, job/791, job/798, job/801                                      …  Show all 8 lines
    assistant No slot is free. I'll stop and say so.                                         turn 2 · 0.3k out

    its events (job/812)                                                                                    (L)
    18:20  job.reminded     by dispatcher
    14:02  job.claimed      by runner       queued → queued (claim refused)
    13:58  job.queued       by intake       → queued
```

The goal's page draws the same from (B) down, and in (A)'s place a line, not a card: "Stuck at runner: its last run
failed (exit 1), and nothing has run it since. You: look at its last run's log, then retry it." (a Document of the
goal's `stuck at` and its root's `who acts`, gap 2). It shows no buttons, since a stuck goal asks no decision; a
proposal for its loop is an Inbox entry of its own, linked from that line when there is one.

## Each box: component and query

`$item` is the entry (`ergostat.inbox/change/c9d2e1`); `about $item` selects what it is about (gap 1). Two
dashboard variables: `look` (an item chosen in H) and `run` (a run chosen in I), each `{values: none, default:
none}`, set by a click (B2).

| Box | Component | Query | Options |
|---|---|---|---|
| head | C8 Document, fields | model: `all \| item $item \| items \| show name, subject, from, asked \| as document` | `crumbs: address, kind: inbox entry, trail: true` |
| A, waiting | C12 Decisions | model: `all \| inbox \| where id = $item \| as table` (gap 3) | `answer: inbox`; `repeat: row`; `quiet` once answered |
| A, answered | C8 Document, fields | model: `all \| item $item \| items \| where state != waiting \| show state, by, answered, note \| as document` | `layout: row`, `says: "{state} by {by}, {answered\|time} ({answered\|ago}) · note \"{note}\""`, `quiet` while waiting |
| B, the chart | C3 Time chart, response mode | id `y`: model `all \| about $item \| where kind = goal \| show r, y \| as series`; id `x`: model `all \| about $item \| where kind = goal \| crossings \| as table` | `mode: response`, `marks: {query: x, label: crossing}`, `axis: share`, `on: {drag: window}`; `says:` from `show state, keeps, value, how far, trend, times off, off since` |
| C, what acted | C5 Spans | model: `all \| about $item \| where kind = block \| runs \| as table` | `lane: block, start: started, end: ended, label: outcome, emphasis: failed (gap 6), still_open: outline, now: true, range: window`, `axis: share` |
| D, its loop | C10 Blocks | model: `all \| about $item \| as control` | `layout: row, values: live, mark: true, notes: stuck`, the stop in red with its word (gap 4) |
| E, its parts | C1 Table | model: `all \| about $item \| where kind = goal \| parts \| as table` | columns part, name, filled by (`link to agent`), rung (`rung`), last (`text: "{reading} {last\|ago}"`); `emphasis: stops` (gap 5) |
| F, likely cause | C8 Document, fields | model: `all \| about $item \| where kind = goal \| show root, who acts, how, holds, root evidence \| as document` (gap 2) | `format: fields`, evidence a list of link pairs, a line each |
| G, step by step | C1 Table | model: `all \| about $item \| where kind = goal \| steps \| as table` (built: the goal page's "Its correction, step by step") | columns `link` (`to: path, text: "{says}"`), `stops`; `quiet` |
| H, its items | C1 Table | model: `all \| about $item \| where kind = goal \| items \| where counted \| show id, name, state, entered, why \| sort entered \| first 25 \| as table` | id (`link to item`, `text: "{id}"`), name, state, entered (`ago`, titled "in it for"), why; `on: {click: {set: look, from: id}}`; `emphasis` on the chosen |
| I, runs on it | C1 Table | model: `all \| about $item \| where kind = block \| runs \| where item = $look \| sort -started \| as table` (built: `runs` carries `item`; with no `look` chosen, every run) | when (`link to item`, `text: "{started\|ago}"`), block, rung, outcome (`text: ["{outcome}: {error}", "{outcome}"]`), took, cost, said; `on: {click: {set: run, from: id}}`; `page: 10` |
| J, its log | C8 Document, log-tail | model: `all \| item $run \| items \| show log \| as document` (gap 7) | `format: log-tail, column: log, lines: 15`; `empty: "Choose a run above."` |
| K, transcript | C18 Transcript | model: `all \| item $run \| sessions \| events \| as log` (built: `sessions` follows a run's object to the sessions it started) | `fold: {tools: line, thinking: folded}`, `cut: 6`, `controls: [expand, thinking, raw]`; `quiet`: a program's run has none |
| L, its events | C7 Log | model: `all \| item $look \| items \| events \| where not type ~ claude.* \| as log` | `changes: true, compact: true, page: 25`; waits "Choose an item above." while `look` is none |

No SQL, PromQL or events-language query is needed. One existing SQL use goes: the Inbox's `inbox-decisions` preset
(SQL over `item_list` and `item_fields`) is what A would have used; gap 3 lets the model query say it, so A asks for
one entry by its id.

## The gaps

Each is ordinary reviewed code (a model query step or reading, a component option); none is a new component. Each
says how it is kept without reading the record.

1. **A select step `about ITEM`.** The parts an Inbox entry (an `ergostat.inbox` item) is about, and the loops of
   the goals they are on: its `subject` (`goal.queue-held, stock.queued`), each part's goal when the part is a goal
   or is on a goal's loop (a stock it holds, a block that serves it), so `about $item | as control` draws the loop
   and `about $item | where kind = goal` is the goal. An entry naming no part selects nothing, and each panel says
   its `empty:` words. *Kept:* the entry's `subject` is one field of one item (`item_fields`, by its id); the rest is
   the model graph, never the record.
2. **A goal's root readings:** `root` (what holds it, in words: "a block failing: runner"), `who acts` ("you",
   "runner", a person block's name) and `how` (the command, or the button), `holds` (its items held, and how long in
   all), `root evidence` (a list of link pairs, as an item's `evidence` is). These are `ergostat held-up`'s fold of a
   goal that missed to the root that holds most of the items its stock counts (why/held.py `fold`), read as a goal's
   reading where today only `held-up --json` and `/api/held-up` say it. *Kept:* held-up's answer already reads only
   the item index and the model, and is cached (`FRESH`, 30 s, or until the record moves). The goals off are read by
   one indexed lookup each (`loop.*`, n=1). Computed, never from the record.
3. **The `inbox` step's rows carry the card's fields** (`title`, `waits`, `change`, `evidence`, `buttons`, as
   `entries.shaped` makes them), so C12 draws one entry from a model query (`where id = $item`) and the
   `inbox-decisions` preset can become a model query. *Kept:* `ergostat.inbox`'s items and their fields, by id, from
   the item index (as the preset's SQL reads them today).
4. **C10 `mark: {stops: off}`:** the part where a stuck loop stops drawn with the word for what stopped ("failed",
   "never ran", "capped") in red, and a quiet step ("waiting for you", "nothing produced") in amber. Today C10 is
   monochrome by rule (status by weight and words). Invariant 13 allows red with the word for off, so this is
   allowed, but it changes the Bible's word on C10. It is question 1. *Kept:* the goal's `steps`, already
   computed with its loop.
5. **`parts` says where it stops:** a column `stops` (true on the part the loop stops at, its word in `reading`), so
   E's row is marked (C1's built `emphasis`) and the cell said in red with its word by the same rule as gap 4.
   *Kept:* from the goal's `steps`, as above.
6. **C5 `emphasis` from a value**, not only a true column: `emphasis: {column: outcome, is: failed}`. Otherwise
   `runs` gains a `failed` column, which is simpler: a computed true or false from `outcome`. The recommendation is
   the column; the option stays as it is. *Kept:* the run's own fields in the item index.
7. **A run's `log` as a column of `items`:** one run's (`ergostat.run/BLOCK/RUN`) log file's last 40 lines while it
   is kept (`storage: logs: runs:`), else its `said`, with the paths taken out, as a block's `log` reading is read
   today but for one run. *Kept:* the run's object names its log file (its `log` field), and only that file is
   read, by name. It is never read from the record.
8. **`items` after a goal says which its stock counts:** a column `counted`, true for an item in the states (and
   the `where`) its goal's stock counts now, so H lists the items holding the goal off and not the materialization's
   every item. *Kept:* compiled SQL over `item_list`'s `state`, with the stock's states bound (as the stock's own
   sensor counts them), and paged by the source.

## What is reused

- The goal page's panels as built: its response chart (C3 `mode: response`), `steps` ("Its correction, step by
  step"), `parts` ("Its parts along the loop"), `crossings`, and "What acted" (C5 of `runs`, DESIGNING-PAGES
  example 8).
- The Blocks diagram of one loop (C10 `layout: row, values: live, mark: true, notes: stuck`), as v2's Goals page
  draws it.
- C12 Decisions and the `answer: inbox` action set, unchanged.
- An item's `why` (computed, `ergostat why`'s answer) in H's column, and its history (C7, `changes: true`) in L.
- `sessions` after a run's object (round 7) and the Transcript (C18).
- Dashboard variables set by a click (B2), the shared axis (B5), the brush (B4), `quiet`, `says`.

## Open questions, answered (the owner, 2026-11-30: "all as recommended, please do all of those")

Each was decided as recommended:

1. **Yes**: the Blocks diagram shows where the loop stops in red with its word, on that one part only (`mark: {stops:
   off}`), a quiet step in amber; everything else stays ink.
2. **The entry's own page** (`/ergostat.inbox/KIND/KEY`), and a goal's page leads with the same four parts.
3. **The one waiting longest**: part 4 lists the unfinished items the goal's stock counts, the longest waiting first,
   and the first is chosen (a variable's default `first`).
4. **As now**, with the answer on top (by whom, when, the note).
5. **Yes**: each Inbox entry in the list gets a "why" line from its goal's root (C12 `why: root`).

The questions as they were asked:

1. **May the Blocks diagram (C10) show the stop in red with its word?** The Bible keeps C10 monochrome; invariant 13
   allows red only with its word, for off. *Recommend yes*: only the one part where the loop stops, only with its
   word ("failed 14:02"), amber for a quiet step. Everything else on the drawing stays ink.
2. **One page for the entry, or the goal's page with the entry on top?** *Recommend the entry's own page*
   (`/ergostat.inbox/...`), because the answer and its note belong to the entry, and an entry may be about no goal.
   The goal's page then leads with the same four parts.
3. **Which items does part 4 list by default?** *Recommend* the unfinished items the goal's stock counts, the
   longest waiting first, the first chosen (`look` defaults to the first row), so J, K and L are full on arrival.
   Today a variable's `default` is `all`, `latest`, `none` or a value, so `first` would be one more default, a
   small option.
4. **Do the answered entry's card and its four parts stay as they were when answered, or as they are now?** *Recommend
   as now*, with the answer on top ("accepted by owner 12m ago"). The window can be dragged back to the moment it was
   asked, and the record keeps the rest. Pinning the page to its moment (`--at`) is a later step, if asked.
5. **Should the Inbox list itself grow a line per entry from part 3 ("why: runner failing since 14:02")?**
   *Recommend yes*, as a `says:` on the `decisions` panel from the entry's goal's `root`, once gap 2 is built.
   Nothing else on the Inbox list changes.
