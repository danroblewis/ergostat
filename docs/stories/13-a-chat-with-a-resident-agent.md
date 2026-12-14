# Story 13: a chat with a resident agent

Status: **built** (2026-12-04) on the resident runtime (docs/proposals/resident-agents.md, SPEC §9.3). It is the first
instance of [story 14](14-what-a-block-is-doing-and-what-it-did-and-why.md) (every block's Now and History, at every
rung): its page is story 14's layout for a resident, not a view of its own. As built: the side panel's *Open its chat*
leads to the resident's page at its conversation (`/agents/NAME#chat`, scrolled to it); *Now* says its turn, its batch
and what waits; *Its conversation* is C18 with `send:` (the Bible proposal
[transcript-send.md](../bible/proposals/transcript-send.md), built minimal, awaiting its review); *Waiting for its next
turn* is the `queue` step; *What it knows* its state item; *Its turns, checked* its claims. **Since 2026-12-04 (the
dialogs proposal, [dialogs.md](../bible/proposals/dialogs.md), approved):** *Open its chat* opens the agent page's
`chat` as a dialog beside the Blocks diagram (and the Dynamics view's valve the resident fills), the diagram kept; Cmd
click and the dialog's *Open as a page* still go to `/agents/NAME#chat`. The conversation is a chat on both: oldest
first in a box of a fixed height, the box under it, a sent message grey at its bottom until it is a turn (the chat
panel's second query, `queue`), the harness's turn prompt folded to one line. Not built: a contradicted claim in red
(G8). The mockups below are as reviewed; where the build differs, this paragraph says so.

Tests: tests/test_react_block_chat.py, tests/test_react_block_history.py

**Who:** the owner, looking at a control diagram in which one controller is a resident agent: a long-lived Claude Code
session that holds a goal (the first: the integrator of a small factory's merge flow, examples/resident-integrator).
**When:** they want to know what it is doing and what it has waiting, check that what it said it did holds, and tell it
something, without leaving the system it sits in for a terminal.
**In their words (2026-12-04):** "It would be extra amazing if I could open a chat interface by clicking on an AI
agent controller node in a control diagram. It currently opens a side-panel; that would be a good button/link to add in
the side panel." And: "I do really like the idea of being able to open a chat with a resident agent, nestled in some
control system somewhere."

**Done when:** a click on a resident's block in the Blocks view opens the side panel with **Open its chat**; it leads
to the resident's own page (its agent page), where, on the first screen, it says busy or ready, what waits for its next
turn, and its conversation with a box under it; a message sent there shows first among what waits, then in the
conversation as its next turn. Below: the loop it holds, drawn live with where it stops; what it knows (its state
item); and its recent turns with each claim checked. An ad-hoc `ai` block's side panel says **Its sessions** instead.
No new component: the box is an option on C18 (the proposal). Every other panel is configuration.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | click the integrator's block on Blocks | its side panel as today, and *Open its chat* under its name | Can I talk to this one? |
| 2 | follow it | its page: busy for 4m on a batch of 3, 2 waiting, its conversation, a box | What is it doing right now? |
| 3 | type "hold merges to main until the flaky test is fixed" and send | the message first under *Waiting for its next turn*, "1 ahead of it" | Did it get my message? |
| 4 | wait for its turn | the message leaves the queue and is the newest user turn in the conversation, its answer under it | What did it say back? |
| 5 | read *Its turns, checked* | each turn's claims, a contradicted one said in red with what contradicts it | Does what it says it did hold? |
| 6 | read *What it holds* | its loop live, its stock against the setpoint, where the loop stops if stuck | What is it responsible for, and is that met? |
| 7 | click an ad-hoc `ai` block (route-ticket) | *Its sessions (12)* under its name, to its page's sessions | Where are its conversations? |

## Today (seen live, 2026-12-04)

A copy of examples/aws-sim, AI off, its own `ERGOSTAT_HOME` and VictoriaMetrics, Blocks view around
`block/route-ticket` (an ad-hoc `ai` block). A click on the block opens the side panel (components/diagram/PartDetail.tsx
`BlockPanel`):

```
 Actuator                                                               ×
 route-ticket
 an AI agent (on each helpdesk.webhook event): it drives tickets-routed.
 What it computes is its own: not a transfer function.

 In the model
 block        route-ticket (ai)
 runs         on each helpdesk.webhook event
 reads        router-gate
 drives       tickets-routed
 description  routes each new helpdesk ticket to a team's queue ...

 route-ticket                                  <- a bare link to its agent page
 In the control loop of
 router-budget
```

The agent page (`/agents/route-ticket`) is long: its head, ladder panels (quiet), summary, state timeline, what it is,
its definition, its place, what it did, what it made, its runs, its log, its AI sessions, fields, history. Nothing on
it says what waits for the block, and nothing on any page writes to a running session: `POST /api/message` exists
(the owner's messages, `ergostat message`, delivered to a running session as its next turn: ergostat/messages/), but
no page posts to it.

## Mockup 1: the side panel (Blocks view)

The bare name link becomes words saying where it goes, one line, links in the accent colour (interaction), nothing else
changed. Three cases, by the node:

```
 Controller                                                             ×
 integrator
 an AI agent, resident (holds merge-queue-age): it drives merges ...

 Open its chat · Its page                                        (A)
                                                                     (resident, busy: "busy 4m · 2 waiting" after it, grey)
 In the model
 block        integrator (ai, resident)
 ...
 In the control loop of
 merge-queue-age
```

```
 Actuator                                                               ×
 route-ticket
 an AI agent (on each helpdesk.webhook event): it drives tickets-routed. ...

 Its sessions (12) · Its page                                    (B)   an ad-hoc ai block
 In the model ...
```

```
 Controller                                                             ×
 router-gate
 ...
 Its page                                                        (C)   any other block (a program, a rule, a person)
```

| Box | What | Where it goes | Exists? |
|---|---|---|---|
| A | *Open its chat* when the node is a resident; after it, grey, its state and queue (`busy 4m · 2 waiting`, `ready`, `stopped`) | the agent page at `#chat` (the chat panel scrolled into view) | link code in `BlockPanel` (**G1**), `#ID` (**G2**), the node's `resident` and state (**G3**) |
| B | *Its sessions (N)* when the node's rung is AI and it is not resident; N its sessions in the window, none: the words left out | the agent page at `#sessions` | **G1**, **G2** |
| C | *Its page* on every block (today's bare name, said as what it is) | the agent page | yes (words only) |

The side panel is C10's click (no panel kind), so this is a change to `BlockPanel`: ordinary reviewed code, not a new
component. The Dynamics view's valve panel already says *filled by NAME*; it gets the same words after the name
(question 2).

## Mockup 2 (1280 wide): the resident's page

`/factory/agents/integrator`. The agent page as today, its resident panels after its head; each is `quiet: true` and its
query keeps only a resident (`where ... and resident`), so no other agent's page changes. Event, field and goal names
are the example's stand-ins until it lands.

```
ergostat  System factory v   Overview  Diagrams  Query  Inbox  Goals  Agents                        [last 1h v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 integrator                                                                                                     (A)
 AI agent, resident · factory · holds merge-queue-age · on merge.* events, batched while busy

 Now                                                                                                            (B)
 busy for 4m 12s, a batch of 3 · 2 waiting · its turn 41 · session s-9c1e, 3h 10m · $4.80 today
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Its conversation                                        (C) │ Waiting for its next turn                       (D)
 the session it runs in now; a message you send waits     │ newest last; each leaves as its turn starts
 beside, then is its next turn                            │
                                              turn  cost  │ arrived  what                         from
 events     merge.requested pr/212, pr/214      39  $0.12 │ 1m ago   merge.requested pr/219        repo-feed
 assistant  Both are green; queued pr/212 first.  39      │ 20s ago  "hold merges to main until    you
   Bash   git merge --no-ff pr/212                        │          the flaky test is fixed"
 events     ci.failed pr/212 test_sync                 40  $0.31 │
 assistant  test_sync failed on 2 of the last 5 runs ...  │ 2 waiting
   Read   tests/test_sync.py                              │
 you        what is holding pr/212?                    41 │
 assistant  It waits on test_sync, which is flaky ...  41 $0.09 │
 ┌────────────────────────────────────────────────────┐   │
 │ Say something to integrator                        │   │
 └────────────────────────────────────────────────────┘   │
 ⌘↵ sends                                        Send     │
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 What it holds                                                                                                 (E)
 merge-queue-age: correcting, 3 waiting longest 41m against ≤ 30m
   r ──►(+)─ e ─►[ integrator · AI agent ]─ u ─►[ 1/s merge queue ]──┬── y ►
          −▲                                                          │
           └─────────────────[ H  queue age sensor ]◄─────────────────┘
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 What it knows                                          (F) │ Its turns, checked                               (G)
 its state item, as it last handed it over (12m ago)      │ each claim it made, checked against the record
                                                          │
 working on   pr/212 (held: test_sync flaky)              │ turn 41, 2m ago
 next         pr/214, pr/219                              │   pr/212 is held for test_sync      verified
 promised     merge pr/207 by 15:00                       │ turn 40, 14m ago
 notes        test_sync fails 2 of 5 on main; asked ...   │   tests pass on pr/214             contradicted: ci.failed 14:02
                                                          │   merged pr/207 into main          verified
                                                          │ turn 39, 31m ago
                                                          │   pr/210 needs a rebase            unchecked
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ... the agent page as today: Summary, what it is, its definition, its place, what it did, its runs, Its AI sessions,
 fields, history
```

At 1280x900 the head, *Now*, and the conversation with its box and the queue fill the first screen (about 650 px of
panels): the answer to "what is it doing, and can I tell it something". The conversation is its own scroll box, newest
at the bottom, following while the session runs, so the box under it stays on the first screen.

`contradicted` is said in red with its word (invariant 13: off); `unchecked` grey; `verified` plain. *busy* and
*ready* are words, never a dot. The box is a plain textarea and a button in the page's tokens; no bubbles, no avatars,
no coloured user and assistant (C18 as it draws today: the role a word in the left column).

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| A head | C8 Document (the agent page's `agent`) | `all \| where kind = block and name = $agent \| show rung, system, serves, engaged, ... \| as document` | as built; the rung said "AI agent, resident" | yes; the word **G3** |
| B Now | C8 Document, `fields`, `layout: row`, `quiet` | `all \| where kind = block and name = $agent and resident \| show turn state, busy since, batch, queued, turn, session, spend today \| as document` | columns: `turn state` with `text: ["busy for {busy since\|ago}, a batch of {batch}", "{turn state}"]`, `session` `link to item` | **G3** (the readings) |
| C Its conversation | C18 Transcript, `live: true`, size `l` | `all \| where kind = block and name = $agent and resident \| sessions \| sort -started \| first 1 \| events \| as transcript` (answers today) | `order: oldest`, `controls: [expand, thinking, follow]`, `who: {user: you}`, **`send: {about: agent}`** | C18 yes; `send` **G5** (the proposal); a batch's events as a turn **G6** |
| D Waiting for its next turn | C1 Table, size `s`, `live: true`, `quiet` | `all \| where kind = block and name = $agent and resident \| queue \| as table` | columns `arrived` (ago), `what` (`text: ["\"{text}\"", "{type} {item}"]`), `from`; `empty: "Nothing waiting: its next event starts a turn."`; `says: "{#rows} waiting"` | **G4** (`queue`) |
| E What it holds | C10 Blocks, `diagram` | `all \| where kind = block and name = $agent \| loops \| as control` (answers today) | `layout: row`, `values: live`, `live: true`, `mark: {stops: off}`, `notes: stuck`; `says:` from `all \| where kind = block and name = $agent \| loops \| show goals ...` (the goal's `state`, `keeps`, `y`) | yes |
| F What it knows | C8 Document, `fields` | `all \| where kind = block and name = $agent and resident \| follow state item \| fields \| as document` | `says: "as it last handed it over {last\|ago}"`, `empty: "It has handed over nothing yet."` | **G7** (the state item's link) |
| G Its turns, checked | C1 Table, `group: turn` | `all \| materialization ergostat.claim \| items \| where block = $agent \| show turn, says, state, why, last \| sort -last \| first 30 \| as table` (answers today, `turn` aside) | columns `says`, `state` (`off: contradicted` beside a `why`), group heading `turn {turn}, {last\|ago}` | `off:` on a computed flag **G8**; `turn` **G6** |

The page as configuration, in `current.json`'s agent page after `agent` (the ids `now`, `chat`, `queue`, `holds`,
`knows`, `turns`; `chat` is where *Open its chat* scrolls):

```json
{"id": "chat", "name": "Its conversation", "size": "l", "live": true, "quiet": true,
 "note": "the session it runs in now; a message you send waits beside, then is its next turn",
 "query": {"model": "all | where kind = block and name = $agent and resident | sessions | sort -started | first 1 | events | as transcript"},
 "draw": {"order": "oldest", "controls": ["expand", "thinking", "follow"], "who": {"user": "you"},
          "send": {"about": "agent", "placeholder": "Say something to {agent}"}}},
{"id": "queue", "name": "Waiting for its next turn", "size": "s", "live": true, "quiet": true,
 "says": ["{#rows} waiting"],
 "query": {"model": "all | where kind = block and name = $agent and resident | queue | as table"},
 "draw": {"columns": [{"name": "arrived", "format": "ago"}, {"name": "what", "text": ["\"{text}\"", "{type} {item}"]},
                      {"name": "from"}],
          "empty": "Nothing waiting: its next event starts a turn."}}
```

## Mockup 3: an ad-hoc `ai` block's page

Unchanged but for the side panel's *Its sessions (N)*, which scrolls to the page's *Its AI sessions* (`#sessions`);
a row opens the session's page with its transcript (Bible C18, as today). No box: an ad-hoc run is over when its
session ends, so there is nothing waiting to read a message (question 5).

## What this asks of a model

For modelling agents (`ergostat help stories 13`), so a structural change keeps the page possible:

- **A resident is a block** (`type: ai`, resident), with a goal it holds (`goal:`) and the stock that goal keeps, so
  `loops` from it finds its loop and the Blocks row draws it (docs/MODELLING-WELL.md section 2, *One goal per loop,
  with a clear setpoint and tolerance* and *Steps are actuators, each with `out:`*).
- **What it said it did is claim lines** (`{"claim": {"says": ..., "about": ...}}`), each about something ergostat can
  check (an item, a part, a commit, a file), so its turns are checked, not trusted (docs/MODELLING-WELL.md section 3,
  *What caused what*: a claim is made in its run, as an event is).
- **Its state is an item**, handed over by an event naming it, linked from the block (not a file it keeps), so *What it
  knows* is a fold with a history.

## Gaps (what the build needs that is not on main)

From the resident build (docs/proposals/resident-agents.md, when it lands); the names here are this story's, to be
matched to that proposal's. The engine's names (2026-12-04, story 14's gaps) settle three: the block's `history` is
`turns` for a resident, its `now` and `now since` say its turn state, and each turn is a run (`agent.started` carrying
`session` and `turn`, its `did` `{session, turn}`), so G6 is theirs.

- **G3. The resident's readings**, on a block (model query 5.6): `resident` (true for a resident: `where ... and
  resident`), `turn state` (busy, ready, stopped), `busy since`, `batch` (events in the turn it is on), `queued` (how
  many wait), `turn` (its turn's number), `session` (the session it runs in now), `spend today`. The Blocks answer's
  node carries `resident`, `turn state` and `queued` for the side panel.
- **G4. `queue`**: an expand step from a resident block, a row a thing waiting for its next turn: `arrived`, `kind`
  (event or message), `type`, `item`, `text` (a message's), `from` (a source, or who sent it), `id` (a message's
  `ergostat.message/...`, a link).
- **G6. A turn is a run.** Each turn of the resident is recorded as an `ergostat.run` (as an ad-hoc block's run is), so
  its claims name it and a claim's `turn` is that run's number; the batch's events are the turn's user message in the
  transcript (said `events` in its left column, with their types and items).
- **G7. The state item's link**: the block's reading or relation `state item` that `follow` can take.

Not from the resident build:

- **G1.** `BlockPanel` (components/diagram/PartDetail.tsx) says *Open its chat*, *Its sessions (N)* and *Its page*:
  ordinary reviewed code.
- **G2.** An address's `#ID` scrolls the page to the panel of that id (`article[data-panel=ID]`) once it has drawn:
  ordinary reviewed code in the dashboard.
- **G5.** C18's `send:` option and the `message` action set: the Bible proposal
  [transcript-send.md](../bible/proposals/transcript-send.md).
- **G8.** A table column's `off:` reads a column of the row; a claim's `contradicted` needs a `contradicted` column
  (`show ..., state = contradicted as contradicted` is not in the grammar): a computed `off` reading on
  `ergostat.claim` items, or `off: {column: state, is: contradicted}` on C1 (an option; question 4).

## Questions for the owner

1. **Where the chat opens.** On the resident's page (above), or in the diagram's side panel itself, the conversation
   and the box in the panel, the diagram still in view? Recommended: the page first (the queue, the claims and the
   state need its width); a side-panel chat is C18 with `send` drawn in the side panel, later if wanted.
2. **The Dynamics view too.** A resident fills a valve there; say *Open its chat* after its *filled by* name?
   Recommended: yes, the same words.
3. **Where a message goes.** The box posts an `ergostat.message` about `block.NAME`, routed straight to it (no
   classifier), so it is in the record, measured, and on the Query page like any message. Recommended: yes; the
   message's own page then shows its delivery.
4. **A contradicted claim in red.** Recommended: yes, its word with what contradicts it (`contradicted: ci.failed
   14:02`); unchecked grey, never red (it is not broken, only not known).
5. **An ad-hoc `ai` block gets no box.** A message to it would go into its next run's context (what `ergostat message`
   does today); offer *Send a note for its next run* there? Recommended: not now; only *Its sessions*.
6. **Older sessions of a resident.** The conversation is the session it runs in now; when it restarts and hands over,
   the earlier one is a row of *Its AI sessions* below. Recommended: yes, with *Its conversation* saying "since
   14:03, after a handover from s-61c0" (a link) when there was one.
