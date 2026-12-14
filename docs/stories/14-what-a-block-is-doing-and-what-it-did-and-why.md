# Story 14: what a block is doing, and what it did and why, at every rung

Status: **built** (2026-12-04) on the engine's run traces (SPEC §9.1) and the resident runtime, but for mockup 4 (an
item's value to the run that set it: lineage's `set in`, not yet on a page). It generalises
[story 13](13-a-chat-with-a-resident-agent.md) (the resident's chat), which is now its first instance: one layout for
every block, not a view for AI and another for the rest. As built: every block's side panel says *Now · Its runs (N)*
(*Its history* for a continuous block, a link once it has an episode; *Its turns* for a resident) *· Its page*, and its
`now` in a grey line, each link to a panel its page draws (`#now`, `#its-runs`, `#episodes`, `#chat`); its page opens
with Now, its log, its runs (woken by, did), its episodes, its loop live; a run's and an episode's page is its trace
(woken by, saw, did, its conditions, its output, produced, effect on its loop, its loop, its work log). Its runs'
timeline was left out (the agent page's 24 panels). Its questions for the owner are at the end.

Tests: tests/test_react_block_history.py, tests/test_react_block_chat.py

**Who:** the owner, on a control diagram or a block's page, for any block: a program, a rule, a daemon, a stateful
controller, narrow AI, an ad-hoc AI run, a resident AI.
**When:** they want to know what it is doing now; what it did, and why (what woke it, what it saw, what it did with
it, what came of that for the loop it serves); and, for one value on the page, which run set it and what that run saw.
**In their words (2026-12-04):** "this isn't just an AI feature." (On the resident's chat, story 13: "It would be extra
amazing if I could open a chat interface by clicking on an AI agent controller node in a control diagram.")

**Done when:** every block's side panel says, under its name, *Now · Its runs* (or *Its history*) *· Its page* (and
*Open its chat* for a resident); every block's page answers **Now** and **History** in the same place, whatever its
rung; each run or episode of its history opens to **one trace**, the same five parts at every rung (woken by, saw, did,
produced, effect on its loop), only *did* drawn by the rung; a value an item holds links to the run that set it; and
where a role is moving down the ladder, a run's trace shows its candidate's decision on the same input beside it. No
new component: the rung's *did* is an existing component chosen by which answer is there.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | click any block on Blocks | under its name: *Now · Its runs · Its page* (a daemon, a controller, a resident: *Its history*), and one grey line of what it is doing | What is it doing, and where do I see more? |
| 2 | open a program block's page (`train`) | Now: running for 2m, or idle since its last run; History: its runs on a timeline and a list, each with what woke it and what it produced | What did it do, and when? |
| 3 | open one run | its trace: woken by `block.keep-good` turning on; saw 7 flowers wrong; did: its stdout's last lines; produced 7 `flower.corrected`; effect: model-good back to met 4m later | Why did it run, and did it help? |
| 4 | open a rule's run (`train-when`) | did: its expression with each input's value and the branch taken | Why did the rule say 1? |
| 5 | open a daemon's page (`ec2-feed`) | Now: running since 09:12, its log's tail live; History: its episodes (started, backfill 6h, error, restarted) | Is the collector well, and what happened to it? |
| 6 | open a stateful controller's page (`keep-good`) | Now: on since 14:02 (min-on holds it 6m more), its output and input over the window; History: its switches, each why | Why is it on? |
| 7 | open the resident's page (`integrator`) | Now: busy, the queue, its conversation and box; History: its turns, each a trace with its claims checked | What is it doing, and what did it do? (story 13) |
| 8 | on an item's page, click its state | the run that set it, and its trace | Why does it think this? |
| 9 | open a run of a role on the move (`route-ticket`, candidate a rule) | beside its *did*, what its candidate decided on the same input, agreed or not, and what differed | Would the cheaper rung have done the same, and why not? |

## The idea: one layout, the unit of history by kind

Every block has two questions, Now and History. What a unit of its history is depends on how the block works, not
its rung:

| | Episodic | Continuous |
|---|---|---|
| Blocks | a program run per event or item; an ad-hoc `ai` run; a rule (`expr`, `compare`, `select`, ...) evaluated when its inputs change; narrow AI's prediction | a daemon and its collectors; a stateful controller (`onoff`'s on or off, `integral`'s and a PI's setting, `cusum`, `alarm`, `timer`, `counter`, `delay`); the resident AI |
| Now | running for N (its run now), else idle since its last run, and what it waits for | its state now, and a live tail (a daemon's log, a controller's output and state, a resident's conversation) |
| History | its **runs** | its **episodes**: a span with a reason (a daemon's start, backfill, error, restart; a controller's switch or step; a resident's turn) |
| Side panel | *Its runs* | *Its history* |

**The resident is the hybrid**: continuous (one long session, Now is its state, its queue and its conversation) with
episodic turns (each turn a run with a trace). So its History is its turns, opened as runs are.

**One trace, every rung.** A run or a episode opens to its trace page, five parts in one order:

1. **Woken by**: what started it (the event, the change of an input, the schedule, the restart's reason), a link each.
2. **Saw**: its inputs as it read them (their values, the items it read, the context it was given).
3. **Did**: by rung, the only part that differs:
   - AI (ad-hoc or a resident's turn): the transcript (C18);
   - program: its stdout and stderr, the last N lines, bounded (C8 `log-tail`);
   - rule: its conditions, each with the values it read, and the branch taken (C1);
   - narrow AI: its prediction, its confidence, and the features it used with their weights (C8 fields, C4 bars);
   - controller: its state before and after (on/off, the setting, the integral, the timer), and the law that moved it
     (C8 fields, `diff`);
   - a daemon's episode: its log over the episode (C8 `log-tail`).
4. **Produced**: the events it caused, the actions it asked, the flows it moved, and its claims, each checked
   (verified, contradicted, unchecked).
5. **Effect on its loop**: the goal it serves, its response over a window around the run with the run marked, and
   whether the loop is met, correcting or stuck since.

And, when its role is on the move down the ladder, **Compared**: what the other rung decided on the same input,
agreed or not, and what differed (the agent page's *Its comparisons*, one row).

## What this asks of a model

For modelling agents (`ergostat help stories 14`), so a structural change keeps the page possible:

- **Every block says what wakes it** (`on:` an event, `in:` an input, `every:`), so *woken by* is never blank
  (docs/MODELLING-WELL.md section 2, *Steps are actuators, each with `out:`*).
- **Every block serves a goal through a loop** (its `out:` moving a flow of the goal's stock), so *effect on its loop*
  is found by `loops` from it, not guessed (docs/MODELLING-WELL.md section 2, *One goal per loop, with a clear
  setpoint and tolerance*).
- **What a run made is events naming their items**, caused by the run, so *produced* and an item's *set by* are folds,
  not text (docs/MODELLING-WELL.md section 3, *What caused what*).
- **What a block says it did is a claim line**, about something ergostat can check, so it is checked, not trusted.

## Mockup 1: the side panel, every block

The same line under every block's name; then one grey line of its *Now* (the block's `now` reading); nothing else of
today's panel changes. The links go to its page, scrolled to that panel (`#now`, `#history`).

```
 Controller                                                              ×
 keep-good                                                                       an onoff controller (continuous)
 On when model-good is above 6 wrong, off at 2 or fewer; min-on 10m.
 Now · Its history · Its page
 on since 14:02, 4m ago; min-on holds it until 14:12                               (grey: its Now)
 In the model ...

 Actuator                                                                ×
 train                                                                           a program (episodic)
 Now · Its runs (14) · Its page
 running for 2m 10s (since 14:03), woken by keep-good on

 Controller                                                              ×
 train-when                                                                      a rule (episodic)
 Now · Its runs (212) · Its page
 1 since 14:02: max(fb = 1, min(1, arriving = 3))

 Collector                                                               ×
 ec2-feed                                                                        a daemon (continuous)
 Now · Its history · Its page
 running since 09:12, last line 4s ago; 1 restart today (exited 1, 11:40)

 Actuator                                                                ×
 route-ticket                                                                    ad-hoc AI (episodic)
 Now · Its runs (12) · Its page
 idle since its last run 3m ago (ran, $0.002); moving down: a rule in shadow, agrees 47 of 50

 Controller                                                              ×
 integrator                                                                      the resident AI (hybrid)
 Open its chat · Now · Its history · Its page
 busy 4m on a batch of 3; 2 waiting
```

| Box | What | Exists? |
|---|---|---|
| the line | *Now*, *Its runs (N)* or *Its history*, *Its page*; *Open its chat* first for a resident | link code in `BlockPanel` (**G1**), `#ID` scrolling (**G2**), the node's `history` and `now` (**G3**) |
| the grey line | the block's `now` reading, one sentence (as the side panel says it, no colour; red with its word only when failing: "failing: its last 3 runs exited 1") | **G3** |

The Dynamics view's valve panel (*filled by NAME*) gets the same line after the name.

## Mockup 2: one page layout, every block (the agent page)

The agent page as today, with its first panels replaced by two that every block has, in the same place: **Now** and
**History**. What fills each is chosen by the block's kind through configuration: each of the alternatives below is a
panel of the page that is `quiet` unless its query answers, and each query keeps only the blocks it is for
(`where ... and history = runs`, `... and daemon`, `... and resident`). One page design, no per-kind pages.

```
 BLOCK NAME                                                                                                    (A)
 RUNG WORD · system · serves GOAL · woken by ...

 Now                                                                                                          (B)
 ONE SENTENCE OF ITS STATE                                       its numbers in a row (runs today, spend, restarts...)
 [the live tail: by kind, below]                                                                              (C)

 History                                                                                                      (D)
 [a timeline over the window: a span a run or episode, failed ones in full ink, the open one outlined]
 [a list, newest first: when, took, woken by, what it did in a line, produced, outcome; a row opens its trace]  (E)

 Its loop                                                                                                     (F)
 [the loops it serves, live, where they stop]

 ... the agent page as today: what it is, its definition, its place, what it made, its sessions, fields, history
```

| Box | Component | Query | Exists? |
|---|---|---|---|
| A head | C8 Document (today's `agent`) | as today, with `history` (runs, episodes or turns) said beside the rung | **G3** (`history`) |
| B Now | C8 Document, `fields`, `layout: row` | `all \| where kind = block and name = $agent \| show now, now since, runs today, failed today, spend today, restarts today \| as document` | **G3** (`now`, `now since`) |
| C live tail | by kind (the mockups below) | | |
| D timeline | C5 Spans | episodic: `all \| where kind = block and name = $agent \| runs \| as spans` (answers today); continuous: `... \| episodes \| as spans` | runs yes; `episodes` **G4** |
| E list | C1 Table, `on: {click: link}` | `... \| runs \| show started, took, woke, did, produced, outcome \| sort -started \| as table`; continuous: `... \| episodes \| show started, ended, kind, why, woke, produced \| sort -started \| as table` | `woke`, `did`, `produced` columns **G5**; `episodes` **G4** |
| F its loop | C10 Blocks (`diagram`) | `all \| where kind = block and name = $agent \| loops \| as control` (answers today) | yes |

### 2a. A program block: `train` (episodic)

```
 train                                                                                     program · farm · serves model-good
 Now   running for 2m 10s (since 14:03), woken by keep-good on    runs today 14 · failed 1 · took p50 3m
       ── its stdout, live ────────────────────────────────────────────────────────────────────────────── (C: log-tail)
       epoch 3/5  loss 0.214
       corrected flower/f-117 (setosa -> versicolor)
 History   ▕█▏  ▕██▏    ▕█▏ ▕▒▒▒                                                         (D: spans; ▒ the open run)
   started   took  woken by           did                                     produced            outcome
   14:03     —     keep-good on       running                                 3 flower.corrected  running
   13:41     3m    keep-good on       "retrained on 7, wrong 7 -> 1"          7 flower.corrected  ran
   12:58     41s   keep-good on       "error: no flowers to train on"         0                   failed
```

C: `all | where kind = block and name = $agent and running | where log | show log | as document`, `draw: {format:
log-tail, column: log, lines: 15}`, `live: true` (today's *End of its log*, moved up). `did` for a program is its
`said` (its last line). `failed` in the outcome column is said in red (`off: failed`, as built).

### 2b. A rule: `train-when` (episodic, evaluated when its inputs change)

```
 train-when                                                                                  rule · farm · serves model-good
 Now   1 since 14:02 (2m ago): max(fb, min(1, arriving)) with fb = 1, arriving = 3      changes today 9
       ── its inputs and output over the window ───────────────────────────────────────────────── (C: time chart)
       fb        ▁▁▁▁▁▁▁████████
       arriving  ▂▃▂▁▁▂▃▅▃▂▃▄▃
       out       ▁▁▁▁▁▁▁████████
 History   (a run each change of its output, not each evaluation)
   at      woken by           did                                       produced
   14:02   fb 0 -> 1          max(1, min(1, 3)) = 1: took max's first     out 0 -> 1
   12:40   arriving 0 -> 0    max(0, min(1, 0)) = 0                       out 1 -> 0
```

C: `all | where kind = block and name = $agent | show in, out over window | as series`, `draw: {split: role,
style: step}`. A rule evaluated every step would make a run a step; its history is the **changes of its output**
(question 2), each with the evaluation that made it.

### 2c. A daemon: `ec2-feed` (continuous)

```
 ec2-feed                                                                   program, daemon · aws · collector for ec2 stocks
 Now   running since 09:12 (pid 4411), last line 4s ago, 3 in flight    restarts today 1 · cpu 0.4% · 38 MB
       ── its log, live ──────────────────────────────────────────────────────────────────────────── (C: log-tail)
       09:16:02 ec2.instance-state i-0a1 running
 History   ▕███████████████████▏▕███████████████████████████████                        (D: episodes as spans)
   from    to      episode                     why
   11:41   now     running                     restarted after its exit
   11:40   11:41   restarting (back-off 2s)    exited 1: "Traceback ... KeyError: 'State'"            (red: exited 1)
   09:13   11:40   running
   09:12   09:13   backfill, 6h of events      its first start: 1,840 events
```

C: today's *End of its log* (`log-tail`, `live`). A episode opens to its trace: woken by (start, restart and its
reason), did (its log over the episode), produced (its events in the episode, counted by type), effect (the stocks it
measures: read, or unmeasured while it was down).

### 2d. A stateful controller: `keep-good` (continuous, an onoff relay)

```
 keep-good                                                                      onoff controller · farm · holds model-good
 Now   on since 14:02 (4m); min-on holds it until 14:12; off at 2 or fewer wrong (now 5)      switches today 3
       ── its input against its points, and its output ─────────────────────────────────────── (C: time chart)
       wrong   ▁▂▃▅▆▇█▇▆▅      - - on above 6 - -   - - off at 2 - -
       on/off  ▁▁▁▁▁▁████
 History
   at      switched   why                                              state before -> after
   14:02   on         wrong 7 > 6                                      off -> on, min-on until 14:12
   12:40   off        wrong 2 <= 2, after 38m on                       on -> off
```

C: `all | where kind = block and name = $agent | show in, out over window | as series`, `band` its points (an
`integral`'s or a PI's: its setting and its integral term, a line each). Episodes are its switches (`onoff`) or its
steps (`integral`, `anneal`: `setting.stepped`), each a trace whose *did* is the state before and after and the law.

### 2e. The resident: `integrator` (the hybrid)

Story 13's mockup 2 is this page: *Now* is its turn state with its queue and its conversation with the box (C18 with
`send:`, [transcript-send.md](../bible/proposals/transcript-send.md)); *History* is its turns, each a run, each opening
to its trace (its *did* that turn's part of the transcript; its *produced* its claims, checked). *What it knows* (its
state item) sits beside *Now*.

## Mockup 3: the trace, every rung (a run's page)

A run is an object (`ergostat.run/BLOCK/ID`, SPEC §9.1); a episode is recorded as one too (**G4**, `ergostat.episode/BLOCK/EVENT-ID`). Its page is one
design page, the same panels for both (`items: {"ergostat.run": ..., "ergostat.episode": ...}`) for every rung: five panels in the same order, and one *did* panel per
rung, each `quiet` unless its answer has rows, so exactly one draws.

```
 run of train · 13:41, took 3m, ran                                                                  (head)
 program · woken by keep-good on · serves model-good · ← earlier run · later run →

 Woken by                                                     │ Saw
 keep-good switched on (14:02:00), wrong 7 > 6     [its trace]│ wrong        7 flowers (model-good's y)
                                                              │ flowers read flower/f-101 ... f-117 (7)
                                                              │ its input    block.keep-good = 1
 Did                                                     (by rung)
   program:   its stdout and stderr, last 40 lines, "Show all 212 lines"
   AI:        the transcript (C18), that run's session; a resident: that turn's part
   rule:      condition                     value         held
              max(fb, min(1, arriving))     max(1, 1)     1: its first argument
   narrow AI: predicted versicolor · confidence 0.82 · features: petal width 0.41, petal length 0.33, ... (bars)
   controller: before off · after on · min-on until 14:12 · law: on above 6, off at 2
 Produced                                                     │ Effect on its loop
 7 flower.corrected  flower/f-101, ...                         │ model-good: 7 wrong -> 1 in 4m, met since 13:45
 1 flow moved: flowers-corrected +7                            │ [its response, r y u, the run marked]
 claims: "corrected 7 flowers"   verified                      │
 Compared (on the move down the ladder)
 its candidate (rule train-rule) would have: run, 7 flowers     agreed
```

| Part | Component | Query | Exists? |
|---|---|---|---|
| head | C8 Document, `crumbs: address` | `all \| item $item \| items \| show block, rung, started, took, outcome, kind \| as document` (an episode: its `kind`) | `rung` **G5** |
| Woken by | C1 Table | `all \| item $item \| items \| field woke \| as table` (a row a cause: what, its value, its link) | `woke` **G5** |
| Saw | C8 Document, `fields` | `all \| item $item \| items \| field saw \| as document` | `saw` **G5** |
| Did, AI | C18 Transcript | `all \| item $item \| items \| sessions \| events \| as transcript` (`did.session`; a resident's turn cut to `did.turn`) | the run's session: yes (`runs` names it); a turn's part **G6** |
| Did, program | C8 Document, `log-tail` | `all \| item $item \| items \| field did.output \| as document` (`head`, `tail`, and `bytes`, `lines` in its `says:`); `log` while kept for *Show all* | **G5** (`log`, `said`: yes) |
| Did, rule | C1 Table | `all \| item $item \| items \| field did.conditions \| as table` (term, value), `says: "{branch}: {value}"` from `field did` | **G5** |
| Did, narrow AI | C8 fields + C4 Bars | `... \| field did.prediction \| as document`; `... \| field did.features \| as table`, `draw: {category: feature, value: weight}` | **G5** |
| Did, controller | C8 Document, `fields`, `diff: {against: before}` | `... \| field did \| show before, after, law, state \| as document` | **G5** |
| Produced | C1 Table, `group: kind` | `all \| item $item \| items \| field produced \| as table` (events by type, flows moved, actions, claims with their verdict, `off: contradicted`) | **G5**; claims yes (`ergostat.claim` with `run`) |
| Effect | C8 Document (`field effect`: goal, before, after, status) over C3 Time chart, `mode: response`, `marks` | `all \| item $item \| items \| field effect \| as document`; `all \| goal $goal \| show r, y, e, u \| as series` with `$goal` its `effect.goal`, its window around the run, the run marked | a run page binding `$goal` and `$agent` **G7** |
| Compared | C1 Table, `quiet` | `all \| where kind = block and name = $agent \| compared \| where incumbent run = $item or candidate run = $item \| as table` (answers today, on an agent page) | `$agent` on a run page **G7** |

Every one of these is an existing component; what is new is what the run records (**G5**) and what its page binds
(**G7**).

## Mockup 4: "why does it think this?" (an item's value to the run that set it)

On an item's page, its state, and each field in *Fields*, says what set it, a link to that run's trace:

```
 flower/f-117 · versicolor, set 13:43 by a run of train [its trace]          (the head's state: "set by")
 Fields
   species      versicolor      set 13:43 by train's run [trace]
   checked      true            set 13:44 by check-flowers' run [trace]
   petal width  1.4             from farm-feed's event 09:20 [event]
```

C1 Table of its fields, the value column's `aside` ("words said small and grey after the text's") the run, from
`all | item $item | items | fields | show field, value, set by, set at | as table`: `set by` is the run (or the event)
whose event last changed the field, folded already in the item's history (`changes`); **G8** is the `set by` column.

## Gaps (what the build needs that is not on main)

From the engine's run traces (another session's build), the names here this story's, to be matched to theirs:

- **G3. A block's readings** (engine names): `history` (`runs`, `episodes` or `turns`: a resident's), `now` (one
  sentence of what it is doing, as mockup 1's grey lines), `now since` (a time); and on the Blocks answer's node, for the side
  panel.
- **G4. Episodes**: a continuous block's history, `ergostat.episode/BLOCK/EVENT-ID`, a materialization of its own (not in
  `ergostat.run`), folded from `controller.decided` (switched on, switched off), `setting.stepped` (stepped) and
  `ergostat.daemon.started`, `.restarted`, `.failed`, `.stopped` (started, restarted, given up, stopped); fields
  `block`, `kind`, `start`, `rung` and the trace's; its end is the next episode's start. The step `... | episodes`
  from blocks, answered as `runs` is: id, block, started, ended, kind, why, woke, did, produced, rung. (A daemon's
  backfill and error, in mockup 2c, are not episode kinds yet: its started episode says the backfill in `produced`,
  its restarted one the error in `why`.)
- **G5. The trace fields, on a run and an episode alike**, read with `field PATH`: `woke` (a list of {what, value,
  link}), `saw` (a bounded map), `did` by rung (program `{output: {head, tail, bytes, lines}}`; rule, `expr`,
  `compare` `{conditions: [{term, value}], branch, value}`; narrow AI `{prediction, confidence, features: [{feature,
  weight}]}`; controller `{before, after, law, state}`; AI `{session, turn}`), `produced` (a list of {kind, what,
  count, link, verdict}), `effect` ({goal, before, after, status}) and `rung`.
- **G6. A resident's turn** is a run (`agent.started` and `agent.ran` about the block, `agent.started` carrying its
  `session` and `turn`), its `did` `{session, turn}`: the Transcript of that session, cut to that turn (story 13, G6).

Not from the engine:

- **G1.** `BlockPanel` (components/diagram/PartDetail.tsx) and the Dynamics valve panel say the line: ordinary
  reviewed code.
- **G2.** An address's `#ID` scrolls to the panel of that id (`article[data-panel=ID]`): ordinary reviewed code.
- **G7.** A run's page binds `$agent` (its block) and `$goal` (the goal its block serves, the first), as an agent's
  page binds `$item`: ordinary reviewed code in the page's words.
- **G8.** `item I | items | fields` answers `set by` (the run or episode that set it, a link; else the event's id) and
  `set at`; `lineage`'s `run` column names the episode when one set it (engine names).
- **The box** (*Open its chat*): C18's `send:`, [transcript-send.md](../bible/proposals/transcript-send.md), for the
  resident only (story 13).

## Questions for the owner

1. **The words on the page.** The engine names a continuous block's unit an episode (`ergostat.episode`). Say
   "episode" on the page, or *Its history* with each row its own word (switched on, stepped, restarted, given up)?
   Recommended: *Its history* as the heading and the side panel's link, each row its `kind`; "episode" on the trace
   page's head ("an episode of keep-good: switched on"), where the object needs a noun.
2. **A rule's history.** A rule is evaluated every step its inputs change; a run each evaluation would bury the rest.
   Recommended: a run each change of its output, its trace that evaluation; the evaluations in between counted in the
   row ("held 1 over 38 evaluations").
3. **One page, quiet alternatives.** The kinds' live tails and *did* panels are quiet alternatives on one design page,
   so every block's page is configuration of one layout. Recommended: yes; the owner's per-block dashboard still wins.
4. **Effect on its loop, the window.** Around a run: from a little before it to when its goal next settled, or a fixed
   window (the run's took, times 10)? Recommended: from 5 minutes before to the goal's next met, at most an hour.
5. **Compared, on every run.** Show *Compared* only while the role is on the move (shadow, approval), or always when
   any comparison names the run? Recommended: whenever one names it (the comparison is kept with the run).
6. **Why does it think this, on a derived value of a materialization** (a state set by a fold rule, not a run): link to the
   event that set it and the fold rule that took it? Recommended: yes, *from EVENT* with the rule's name, as mockup 4's
   last row.
