# Finding: template ink, audited and cut (data-ink, measured)

The owner, 2026-12-06: "ideally, data density is like the 'data per ink' ratio that designers use. it means we need to
track which things on a panel are derived from data, and not include the 'template strings' that you've included a
lot of, those are bad ... those ruin the 'data to ink' ratio by including unnecessary ink as well as creating white
space around them." Invariant 13 (Tufte's data-ink, `docs/DESIGN.md` §8.1).

## 1. The measure

Every visual element (`ergostat/web/ui/src/lib/layout/elements/`) now carries `data: boolean`: its ink comes from the
answer's data, or it is the page's template. By role (`features.ts` `TEMPLATE_ROLES`): a panel's **title**, a
**note** written in its configuration, a **column's heading**, an **axis** and its **words**, a **field's label**
and a **button** are template; everything else drawn (a cell, a number and its unit, a line, a bar, a span, a node,
a series' name, a stat's label, the empty words that say there is nothing) is data. A component overrides the role
with `data-ink="data"|"template"` on the element or a box that holds it, and words filled from a template (a panel's
`says:`, a stat's `of:`) say how many of their characters the answer filled (`data-ink-data`, `lib/says.ts`
`fillParts`): only those count as data. A canvas's words are counted as template (its axes' and keys').

Ink is by area (`inkArea`): words their ink box; a stroke (a line, a sparkline, an edge, a threshold, an axis) its
length × its width; a node its outline; a bar, a span, a dot its box; containers none. Each element is cut to its
panel's box first (a cell's words run on under the ellipsis). **Data-ink = data ink / all ink**, per panel
(`panelDataInk`) and per page (`pageDataInk`, each panel weighing by its ink).

- **Measured** from the drawn page (`measure.ts`), and **predicted** before drawing (`predict.ts`, from the
  vocabulary's skeleton: a note's characters from `note_chars`/`note_data` in the panel's `PanelCfg`, set by
  `facts.ts vocabOf`; an empty panel's from `empty_chars`).
- **Outside the panels** (`measure.ts measureChrome`): the page's heads, its sections' heads and count lines (the
  Query page), its buttons, and each panel's head tools ("Open in Query"), as a pseudo-panel `page` of kind `chrome`:
  all template unless marked `data-ink="data"`.
- **For the solver**: `readers/eyes-elements.ts elementDataInk(g, byId)` (predicted, per page and panel), in the
  layout trace as `eyes.dataInk` and in the explain overlay's summary ("data-ink: N% of the page's ink is its answers'
  data, predicted"). Not yet a term the solver scores: adding it is a rule change, the owner's decision
  (`docs/SOLVER-RULES.md`).
- **In the explain overlay** (`localStorage ergostat.explain = "elements"`, or `?explain=elements`): template ink
  hatched, data ink clear, the page's own words outside its panels boxed dotted; the status line says the page's
  data-ink and its panels'. `window.ergostatElements.dataInk()` gives `page`, `measured` (panels), `chrome`,
  `predicted` and `measuredRegistered` (the same panels as predicted).
- Held by `tests/test_react_elements.py::test_each_element_says_whether_its_ink_is_data_and_the_page_its_data_ink`.

## 2. Before and after, on chirp

A copy of `examples/aws-sim` (chirp) with AI off, its own home and VictoriaMetrics, run ~15 minutes, then its engine
stopped and its record served still (`ergostat web`), so the two builds were measured on the same record: before
(github/main's pages with the measure added) and after (this change). 1280 × 900, light scheme; data-ink by area.
The screenshots (light and dark, the first screen) are in the session's scratchpad, `dataink/shots`
(`before-*.png`, `after-*.png`). The header says "Not running" because the engine was stopped to hold the record
still.

| page | page data-ink | its panels' | predicted (panels) | template ink, px² | outside the panels, px² |
|---|---|---|---|---|---|
| Overview | 0.500 → **0.532** | 0.593 → 0.641 | 0.602 → 0.629 | 78,943 → 68,641 | 24,908 → 24,908 |
| Goals | 0.773 → **0.806** | 0.845 → 0.856 | 0.843 → 0.855 | 56,655 → 45,375 | 21,225 → 13,620 |
| Query, `$system` | 0.716 → **0.759** | 0.973 → 0.976 | 0.928 → 0.921 | 213,103 → 183,388 | 197,899 → 169,005 |
| an item (ticket/10055) | 0.443 → **0.508** | 0.509 → 0.596 | 0.751 → 0.819 | 142,496 → 109,985 | 33,060 → 33,060 |

What the template ink left after is (share of the page's ink, after): Overview: titles 11.6%, axis words 6.3%,
column headings 5.4%, stat labels' template words 3.2%, axes 2.3%, field labels 1.4%, and outside the panels 17%
("Open in Query" on each panel, "Edit", "Draft a page with AI…", the page's name); Goals: titles 7.4%, headings 2.8%,
axis words 2.1%, outside the panels 6%; an item: titles 13.1%, axis words 9.9% (its spans' dated ticks), headings
7.1%, outside the panels 15%; the Query page: outside the panels 22% (section heads, their `| as ...` steps and
narrowing buttons). Notes went from 2.9% (Overview), 1.1% (Goals) and 12.7% (the item) of the page's ink to none.
What remains is titles, labels, units and interaction, which this audit keeps (section 4 names what would go further,
the owner's decision).

The predicted data-ink runs high on pages of spans and tables (the item: 0.82 predicted against 0.60 measured):
the predictor's spans draw four ticks of 8 characters where the page draws dated ticks of 23, and a table's cells
are estimated at 60% of their column. Calibrating the predictor's words is follow-up work (`compare.ts`).

## 3. The audit

Every template string in the default design (`ergostat/web/ui/src/lib/designs/current.json`), the base-query
candidates (`ergostat/modelquery/candidates.py`), the components' fixed captions and the page heads, with where it
appears, its ink, and a verdict: **remove** (it says nothing the data or the title does not), **shorten**, or **keep**
(only when it is the answer itself, as "Nothing waits for you." is the Inbox's, or a needed unit or label). Ink is
estimated where the string was not drawn on chirp: characters × the font's character (0.52 em) × its line (1.2 em),
12 px for a note, 14 px for an empty panel's words; a median panel on the four pages measured holds 18,301 px² of
ink. Every verdict below is applied in this change (current.json edited as text, each edit checked against the same
edit made to its parsed JSON, so nothing else moved).

### A1. Panel notes (`note:`), every one

| # | note | where (page/panel) | ink px² (at most one line: a note is cut by its ellipsis) | of a median panel's ink | verdict |
|---|---|---|---|---|---|
| 1 | Each agent and the blocks it fills, like a factory's roster beside its process: what each block is doing now, how busy it kept its agent over the window (the share of the window its runs ran), what waits for it, and what it cost. The busiest agent with work waiting is the bottleneck. A block can move down the ladder on its own; the agent's other blocks stay. | agents/roster | 17,971 | 98% | remove |
| 2 | What the runs cost over the page's window: dollars their AI sessions cost (as Claude Code reported them; est. where only tokens were known and a price table priced them), their tokens, the CPU time of each run's processes (user and system), and the most memory one run held. Open an agent for what it is and its history, run by run. | agents/agents | 17,971 | 98% | remove |
| 3 | what modelling assumed of the loop it observed (story 21): its law and how often it slips from it (the rung signal: about 0, a program could do this), the stock it watches and its setpoint; each settled, can't tell, open (asked in the Inbox) or answered, and by whom | part-controller/assumed | 17,971 | 98% | remove |
| 4 | In the window: its runs, how long they took, and what they cost (dollars as Claude Code reported them; est. where only tokens were known and a price table priced them), their tokens, CPU and the most memory one run held. | agent/what-it-did | 17,971 | 98% | remove |
| 5 | each AI role (where every role starts), and each role moving down the ladder or standing alone since a move: its rung, its candidate and phase, how often they agreed, what a decision costs, and its next step and when | ladder/roles | 17,971 | 98% | remove |
| 6 | on the move down the ladder: each run its candidate decided beside it, newest first: what each did, whether they agreed, and what differed (per item and field); compared: disagreed shows only those | agent/comparisons | 17,702 | 97% | remove |
| 7 | a row per field: the block (and its rung) whose event last set it, from which event and run, when, and why that block does it; the kinds of event its materialization declares to write it beside | item/lineage | 16,893 | 92% | remove |
| 8 | what in the model reads it now: the stocks that count it, the flows that counted its moves, the blocks that take or took it, the goals on those, the loops, the dashboards that ask of it | item/readers | 16,623 | 91% | remove |
| 9 | each choice modelling made about this materialization where the record could have read another way (an end, its key), and how sure it is: settled, can't tell, or answered, by whom (story 21) | materialization/assumed | 16,623 | 91% | remove |
| 10 | each goal on what counts it now: its value against its setpoint over the item's life; its moves marked, and the bad events (an alarm raised, the goal missed past its on-delay) in ink | item/goal | 16,354 | 89% | remove |
| 11 | Accept applies the edit shown (checked, else put back); a step test approved runs while ergostat runs; a dismissed one is not offered again until the loop changes in the model. | goal/proposals | 15,815 | 86% | remove |
| 12 | Long-lived processes the blocks' runs and the sensors' readings are handed to. Their CPU and memory are the process's, sampled; an item's run is charged its wall time only. | agents/daemons | 15,455 | 84% | remove |
| 13 | what each is and why it matters (its representative fields); filtered to a state, the oldest still open first, else the newest first, its finished behind the toggle | materialization/items | 14,736 | 81% | remove |
| 14 | each AI session it ran, live ones first: for a resident of many, its key, what it holds, how full its context is and its last turn; a row opens the session's page | agent/sessions | 14,557 | 80% | remove |
| 15 | Agents of the model that this system does not contain, each under its own system as the diagrams draw it (modelling, ergostat's upkeep of the model, is its own). | agents/elsewhere | 14,467 | 79% | remove |
| 16 | the role on the move (moving:), or standing alone since its last move: its phase, its candidate, and how often the candidate decided as it did, over the sampled | agent/move | 14,377 | 79% | remove |
| 17 | the items its runs' events landed on, newest first (a page drafter's questions, each with its state): what it produced, where its runs below are what it did | agent/what-it-made | 14,018 | 77% | remove |
| 18 | on the move down the ladder: the share of the last 50 compared where its candidate decided as it did, at each step of the window (a move begins it afresh) | agent/agreement | 13,838 | 76% | remove |
| 19 | by its rung: a program's output, a rule's conditions and branch, narrow AI's prediction, a controller's state before and after, an AI run's session | episode/did, run/did | 13,209 | 72% | remove |
| 20 | your words first, then its work; each leaves as its next turn takes it (a resident of many: the session it waits for, or a session at all) | agent/queue | 12,400 | 68% | remove |
| 21 | the things it is linked to, under each association: its role, the other kind, how many, its cardinality and where the links come from | item/related | 11,951 | 65% | remove |
| 22 | its lifecycle: its materialization's states and known moves, its own path in ink, where it is now ringed, the moves it has not made faint | item/where | 11,861 | 65% | remove |
| 23 | which events it reads and the object each is about; its kinds of event, tried in order: the first whose when holds takes the event | materialization/rules | 11,681 | 64% | remove |
| 24 | what it is doing now: its run now, else idle since its last (a resident: its turn, its batch, what waits); its runs in the window | agent/now | 11,591 | 63% | remove |
| 25 | what it is, and the agent it runs on: that agent's load over the window, the other blocks it fills, and this block's own share | agent/agent | 11,322 | 62% | remove |
| 26 | its kinds of thing and the links between them: a line's ends say how many of that kind one of the other has; dashed, inferred | diagrams/relate | 11,232 | 61% | remove |
| 27 | the unfinished items its stock counts, the one waiting longest first; choose one to see what its loop's blocks did with it | goal/items, inbox/items | 10,962 | 60% | remove |
| 28 | newest first; a run opens to its trace: what woke it, what it saw, what it did and produced, and its effect on its loop | agent/its-runs | 10,693 | 58% | remove |
| 29 | the sessions it spawned (Claude Code's subagents, a workflow's agents: ergostat/claude_watch.py); a row opens one | session/subagents | 10,154 | 55% | remove |
| 30 | a block that runs on and on: each switch, step, start, restart or stop, newest first; each opens to its trace | agent/episodes | 9,794 | 54% | remove |
| 31 | what this session asked the owner, the newest first: each waits in the Inbox until answered; a row opens it | session/asks | 9,615 | 53% | remove |
| 32 | the kinds of thing its items are linked to, and how many at each end; a role opens the items it links | materialization/associations | 9,075 | 50% | remove |
| 33 | its time in each state against its peers': the median solid, the 90th percentile lighter, it marked | item/compare | 8,896 | 49% | remove |
| 34 | the states its items move to from the state it is in, all time, each with its share of those moves | item/next | 8,806 | 48% | remove |
| 35 | proposed by the role's candidate (it is learning the role): each opens a page drafted to answer it | inbox/questions | 8,806 | 48% | remove |
| 36 | each role on the move: the share of its last 50 compared where its candidate decided as it did | ladder/agreement | 8,446 | 46% | remove |
| 37 | the candidate's own decision, recorded when the entry was opened, shown only after you answer | inbox/decide | 8,357 | 46% | remove |
| 38 | its state item: what it wrote at its last handoff, what stays unhandled and what it waits on | agent/knows | 8,267 | 45% | remove |
| 39 | what it said it did, each checked against the record: verified, contradicted or unchecked | agent/claims | 7,997 | 44% | remove |
| 40 | its representative fields: its materialization's show:, else the fields its objects differ in | item/what | 7,907 | 43% | remove |
| 41 | the events it caused, the flows it moved, its decisions and claims (each claim checked) | episode/produced, run/produced | 7,817 | 43% | remove |
| 42 | what holds most of the items its stock counts, followed to its root (ergostat held-up) | goal/cause, inbox/cause | 7,728 | 42% | remove |
| 43 | the runs of the blocks on its loop, on the same time axis; a failed run in full ink | goal/acted, inbox/acted | 7,458 | 41% | remove |
| 44 | the goal's value against its setpoint over the window, each time it missed marked | goal/off, inbox/off | 7,278 | 40% | remove |
| 45 | its loop, cut from the Blocks diagram: where it stops is marked with its word | goal/loop, inbox/loop | 6,919 | 38% | remove |
| 46 | its items by stage over the window, stacked: waiting, working, stopped, done | materialization/now | 6,829 | 37% | remove |
| 47 | how many items of each materialization its runs made; a heading opens its items | agent/what-it-made-by-materialization | 6,649 | 36% | remove |
| 48 | the chosen run's log, its last lines (while it is kept; else what it said) | goal/log, inbox/log | 6,649 | 36% | remove |
| 49 | its own events, its sessions' and the runs that touched it, newest first | episode/work-log, item/work-log, run/work-log | 6,470 | 35% | remove |
| 50 | In the window, alike when only their numbers differ, commonest first. | goal/decisions | 6,200 | 34% | remove |
| 51 | a goal on what counts it now that is stuck, and where its loop stops | item/stuck-goals | 6,110 | 33% | remove |
| 52 | a resident's session: the items it holds now; a row opens the item | session/holds | 5,930 | 32% | remove |
| 53 | the goal its block serves, as the run began and as it ended | episode/effect, run/effect | 5,302 | 29% | remove |
| 54 | the chosen item's own events, its moves and field changes | goal/its-events, inbox/its-events | 5,122 | 28% | remove |
| 55 | each block, collector or person whose events fold into it | item/writers | 5,122 | 28% | remove |
| 56 | the median stay solid, the 90th percentile lighter | agents/stays, goals/stays, materialization/stays | 4,493 | 25% | remove |
| 57 | Agents on each rung, most general → most specific. | agents/ladder | 4,493 | 25% | remove |
| 58 | the loops it is in, live: where a stuck loop stops | agent/loop | 4,493 | 25% | remove |
| 59 | each block's newest runs, as the index keeps them | overview/runs | 4,403 | 24% | remove |
| 60 | its fields furthest from its peers' | item/stands-out | 3,145 | 17% | remove |
| 61 | each state not finished, stacked | agents/states-over-time, goals/states-over-time, materialization/states-over-time | 2,875 | 16% | remove |
| 62 | its inputs as it read them | episode/saw, run/saw | 2,336 | 13% | remove |
| 63 | an hour | agents/arrivals, goals/arrivals, materialization/arrivals | 629 | 3% | remove |

### A2. Words filled from the answer (`says:`, a stat's `of:`, a column's `text:`, a schema's `caption:`, a model query's `say`)

| template | where | its own characters (template ink) | verdict |
|---|---|---|---|
| `{objects} objects, id {id pattern}` | agents/schema, goals/schema, materialization/schema | 13 of 34 | keep: a needed label (what the number counts) |
| `Modelling's drafting is off (ai: false): events are recorded but not sorted or drafted. Nothing counts the events no materialization takes, and no materialization is drafted from them; set ai: true under uses: modelling: with: to turn it on (it spends on AI, within ai-daily).` | overview/ai-off | 266 of 266 | shorten: `Drafting is off (ai: false): events are recorded, not sorted or drafted.` |
| `Stuck at {stuck at}.` | goal/head | 10 of 20 | keep: where its loop is stuck (CLAUDE.md) |
| `Stuck at {stuck at}. Who acts: {who acts}.` | goal/head | 22 of 42 | keep: where its loop is stuck (CLAUDE.md) |
| `{#rows} associations` | diagrams/associations | 13 of 20 | shorten: `{#rows}` |
| `{#rows} feedback loops` | diagrams/feedback-loops | 15 of 22 | shorten: `{#rows}` |
| `{#rows} items its runs made` | agent/what-it-made | 20 of 27 | shorten: `{#rows}` |
| `{#rows} items its runs made; the newest {last\|ago}` | agent/what-it-made | 33 of 50 | shorten: `{#rows}, the newest {last\|ago}` |
| `{#rows} materializations, the record read since {read since\|ago}` | diagrams/materializations | 36 of 59 | shorten: `{#rows}, read since {read since\|ago}` |
| `{#rows} materializations, the record read since {read since\|ago}, cut at the most it reads ({capped})` | diagrams/materializations | 65 of 96 | shorten: `{#rows}, read since {read since\|ago}, cut at {capped}` |
| `{#rows} waiting` | agent/queue | 8 of 15 | shorten: `{#rows}` |
| `{defined at}` | agent/its-definition | 0 of 12 | keep: all of it is the answer's |
| `{state}` | inbox/answered | 0 of 7 | keep: all of it is the answer's |
| `{state} by {by}, {answered\|time} ({answered\|ago})` | inbox/answered | 9 of 49 | shorten: `{state} by {by}, {answered\|ago}` |
| `{state} by {by}, {answered\|time} ({answered\|ago}) · note "{note}"` | inbox/answered | 19 of 65 | shorten: `{state} by {by}, {answered\|ago} · "{note}"` |
| `{state}: it keeps {keeps}.` | goal/head | 12 of 26 | shorten: `{state}: keeps {keeps}.` |
| `{what heading}` | agent/what-it-is | 0 of 14 | keep: all of it is the answer's |
| `runs in the window, {open} begun and not ended` (of:) | overview/health | 40 of 46 | shorten: `{open} not ended` |
| `No materialization is defined here yet, so none takes the {n} events {srcs} recorded in the window: each is on the Query page (its events source), and a materialization (the + in the nav bar) folds them into objects.` (an SQL `select '…' as says`) | overview/no-materialization | 170 of 182 | shorten: `No materialization takes the {n} events {srcs} recorded in the window.` |
| `unfinished of {objects}` (of:) | overview/glance, candidates (Modelling) | 13 of 23 | keep: a needed label (the number is the unfinished, of how many) |
| `Agents on each rung, most general → most specific.` (text:) | agents/ladder | 50 of 50 | remove |
| `This system's own agents on each rung, most general → most specific; {#rows} more, of the other systems ({system} first), are counted apart under Not counted here.` (text:) | agents/ladder | 148 of 163 | shorten: `{#rows} more in other systems ({system} first)` |
| `No state of it is finished: none is declared (finished:), and its items have left each one · [process map]({process map})` (text:) | materialization/now | 108 of 121 | shorten: `No finished state declared · [process map]({process map})` |
| `None reached {finished states} in the window · [process map]({process map})` (text:) | materialization/now | 45 of 75 | shorten: `None reached {finished states} · [process map]({process map})` |
| `{finished} reached {finished states} in the window, the median took {median took\|duration} · [process map]({process map})` (text:) | materialization/now | 59 of 121 | shorten: `{finished} reached {finished states}, median {median took\|duration} · [process map]({process map})` |
| `{state}: it keeps {keeps}` (text:) | ergostat.inbox/off, goal/off, item/goal | 11 of 25 | shorten: `{state}: keeps {keeps}` |
| `{state}: it keeps {keeps}; now {value\|number}` (text:) | ergostat.inbox/off, goal/off, item/goal | 17 of 45 | shorten: `{state}: keeps {keeps}; now {value\|number}` |
| `{state}: it keeps {keeps}; now {value\|number} · stuck at {stuck at}` (text:) | item/goal | 29 of 67 | shorten: `{state}: keeps {keeps}; now {value\|number} · stuck at {stuck at}` |
| `{state}: it keeps {keeps}; now {value\|number}, {how far}` (text:) | ergostat.inbox/off, goal/off | 19 of 56 | shorten: `{state}: keeps {keeps}; now {value\|number}, {how far}` |
| `{state}: it keeps {keeps}; now {value\|number}, {how far} · missed {times off} times in the window, off since {off since\|clock}` (text:) | ergostat.inbox/off, goal/off | 61 of 126 | shorten: `{state}: keeps {keeps}; now {value\|number}, {how far} · missed {times off} times, off since {off since\|clock}` |
| the other column `text:` and `aside:` templates (`{state}, entered {entered\|ago}`, `{latest}, {last\|ago}`, `in {from}`, `{outcome}: {error}` ...) | every table | 0 to 9 a template | keep: a cell's words are the row's own, joined |

### A3. Empty words (`empty:`): what a panel says when there is nothing

An empty panel's words ARE its answer (there is nothing), as "Nothing waits for you." is the Inbox's. Kept when they say only that; shortened to the answer when they go on to explain the panel or the model (after a colon, in brackets); kept whole when what follows is itself the answer: where a loop is stuck, who moves a stock ("No block of ours moves it: the world does."), what was checked and found clear ("No alarm, fault, failing sensor or daemon down.").

| empty words | where | ink px² | verdict |
|---|---|---|---|
| Choose a run above: its log is drawn here. | goal/log, inbox/log | 5,137 | shorten: Choose a run above. |
| Choose an item above. | goal/its-events, inbox/its-events | 2,568 | keep: the answer |
| Every goal here is met: nothing to focus on. | focus/loops | 5,381 | shorten: Every goal here is met. |
| Everything here was declared. | materialization/assumed | 3,547 | keep: the answer |
| It asked the owner nothing. | session/asks | 3,302 | keep: the answer |
| It has claimed nothing yet. | agent/claims | 3,302 | keep: the answer |
| It holds nothing now. | session/holds | 2,568 | keep: the answer |
| It is in no loop: nothing it moves is held to a setpoint (the goals it holds as items, if any, are under Its place). | agent/loop | 14,187 | shorten: It is in no loop. |
| It produced nothing recorded. | episode/produced, run/produced | 3,547 | keep: the answer |
| It reads no kind of event. | materialization/kinds | 3,180 | keep: the answer |
| It spawned none. | session/subagents | 1,957 | keep: the answer |
| It touched no part of the model then. | item/through | 4,525 | keep: the answer |
| Its block is in no loop. | episode/loop, run/loop | 2,935 | keep: the answer |
| Its block is not written in the model's YAML. | agent/its-definition | 5,504 | keep: the answer |
| Its loop has no parts the model names. | goal/parts, inbox/parts | 4,648 | keep: the answer |
| Its materialization declares no states: no process to place it in. | item/where | 7,461 | shorten: Its materialization declares no states. |
| Its materialization shows no fields, and none could be inferred. | item/what | 7,216 | keep: the answer |
| Modelling assumed nothing of it: it was declared, or modelling3 has not observed it. | part-controller/assumed | 10,274 | shorten: Modelling assumed nothing of it. |
| No AI cap here. | overview/costs-caps | 1,835 | keep: the answer |
| No agents in the model. | agents/agents, agents/roster | 2,813 | keep: the answer |
| No alarm, fault, failing sensor or daemon down. | overview/health | 5,748 | keep: the answer |
| No association between these kinds of thing: no materialization declares a relation. | diagrams/associations | 9,662 | shorten: No materialization declares a relation. |
| No association: nothing it declares names another kind of thing, and nothing names it. | materialization/associations | 10,518 | shorten: No association. |
| No block has run in the window. | overview/runs, overview/runs-blocks | 3,791 | keep: the answer |
| No block of its loop has run in this window. | goal/acted, inbox/acted | 5,381 | keep: the answer |
| No block of ours moves it: the world does. | part-process/movers, part-stock/movers, part-sum/movers | 5,137 | keep: the answer |
| No change recorded. | item/record | 2,324 | keep: the answer |
| No control loops in view. | diagrams/control-loops | 3,058 | keep: the answer |
| No decision of its controller recorded in the window: what its agents ran and proposed is told apart, with what acts on it. | goal/decisions | 15,043 | shorten: No decision of its controller in the window. |
| No feedback loops in view. | diagrams/feedback-loops | 3,180 | keep: the answer |
| No fields: its events carry no data. | agent/fields, goal/fields, session/fields | 4,403 | keep: the answer |
| No flow of its own here, or none known in the window. | overview/flows | 6,482 | keep: the answer |
| No goal here yet: progress is measured toward a goal's setpoint. | progress/goals | 7,827 | shorten: No goal here yet. |
| No goal here. | progress/values, since/goals | 1,590 | keep: the answer |
| No goal is held here: each system inside says its own below. | goals/goals, overview/goals | 7,338 | shorten: No goal is held here. |
| No item has left a state yet. | agents/stays, goals/stays, materialization/stays | 3,547 | keep: the answer |
| No other fields. | item/fields | 1,957 | keep: the answer |
| No materialization here: no kind of thing to relate. | diagrams/relate | 5,748 | shorten: No materialization here. |
| No materialization on this process map. | diagrams/materializations | 4,158 | keep: the answer |
| No readings in the window yet. | part-controller/acts, part-flow/rate, part-gap/level, part-process/flows, part-process/level, part-sensor/readings (+4) | 3,669 | keep: the answer |
| No role here: no AI role, and none moving down the ladder. | ladder/roles | 7,094 | shorten: No AI role, and none moving down the ladder. |
| No root traced: no unfinished item its stock counts is held. | goal/cause, inbox/cause | 7,338 | shorten: No unfinished item it counts is held. |
| No run of it is kept in the record. | agent/its-runs | 4,281 | keep: the answer |
| No run of its loop's blocks touched this item. | goal/runs, inbox/runs | 5,626 | keep: the answer |
| No runs in the window. | part-controller/runs, part-sampler/runs, part-valve/runs | 2,691 | keep: the answer |
| No session yet: what you say opens one for your words. | agent/chat | 6,604 | shorten: No session yet. |
| No stock here to forecast. | forecast/stocks | 3,180 | keep: the answer |
| No stock in it. | focus/ahead | 1,835 | keep: the answer |
| No stock of its own here, or none read in the window. | overview/stocks | 6,482 | keep: the answer |
| No unfinished item its stock counts. | goal/items, inbox/items | 4,403 | keep: the answer |
| No valve of ours: the world sets it, a disturbance. | part-flow/movers | 6,238 | keep: the answer |
| None in it now. | part-gap/objects, part-process/objects, part-stock/objects | 1,835 | keep: the answer |
| None of its items is in a state not finished, in the window. | agents/states-over-time, goals/states-over-time, materialization/states-over-time | 7,338 | shorten: None unfinished in the window. |
| None of its objects is in this state. | materialization/items | 4,525 | keep: the answer |
| None stands out: no last run failed, none never ran, none is behind its schedule. | agents/standing-out | 9,907 | shorten: No last run failed, none never ran, none is late. |
| Not measurable yet: the goal has no reading in the window. | goal/off | 7,094 | shorten: Not measurable yet: no reading in the window. |
| Not measurable yet: the goal has no reading in this window. | item/goal | 7,216 | shorten: Not measurable yet: no reading in the window. |
| Not measurable yet: what it is about has no reading in the window. | inbox/off | 8,072 | shorten: Not measurable yet: no reading in the window. |
| Nothing acts for it: no block serves it, and no valve of its loop has an agent. | goal/acting | 9,662 | keep: the answer |
| Nothing compared in this window. | agent/agreement, ladder/agreement | 3,914 | keep: the answer |
| Nothing compared yet. | agent/comparisons | 2,568 | keep: the answer |
| Nothing consumed anything in the window. | overview/costs-top | 4,892 | shorten: Nothing consumed in the window. |
| Nothing happened here since then: no goal moved, no item arrived or finished, nothing was asked, no run failed. | since/what | 13,576 | shorten: Nothing happened here since then. |
| Nothing happened to it in the window. | focus/happened | 4,525 | keep: the answer |
| Nothing has happened to it yet. | agent/episodes | 3,791 | keep: the answer |
| Nothing has set a field of it yet. | item/lineage | 4,158 | keep: the answer |
| Nothing in the model counts it now. | item/readers | 4,281 | keep: the answer |
| Nothing in the model counts these items. | materialization/model | 4,892 | keep: the answer |
| Nothing is folded into its objects yet. | agents/schema, goals/schema, materialization/schema | 4,770 | keep: the answer |
| Nothing is linked to it: no relation of its kind names another, and nothing names it. | item/related | 10,396 | shorten: Nothing is linked to it. |
| Nothing is on the record here in the window. | overview/glance | 5,381 | keep: the answer |
| Nothing is recorded about this item yet. | item/head | 4,892 | keep: the answer |
| Nothing it made is on the record: no event of its runs landed on an item (events before 2026-12-01 name no run). | agent/what-it-made | 13,698 | shorten: Nothing it made is on the record. |
| Nothing needs attention: no goal is stuck or correcting, nothing to tidy. | goals/attention | 8,928 | shorten: Nothing needs attention. |
| Nothing next: it is in a finished state, or its items have never moved on from this one. | item/next | 10,763 | shorten: Nothing next. |
| Nothing recorded about it yet. | agent/history, episode/work-log, goal/history, inbox/history, item/work-log, run/work-log (+1) | 3,669 | keep: the answer |
| Nothing recorded what it did. | episode/did, run/did | 3,547 | keep: the answer |
| Nothing recorded what it saw. | episode/saw, run/saw | 3,547 | keep: the answer |
| Nothing recorded what woke it (a run before its trace was kept). | episode/woke, run/woke | 7,827 | shorten: Nothing recorded what woke it. |
| Nothing spent in the window. | overview/costs-spend | 3,425 | keep: the answer |
| Nothing to focus on. | focus/ranked | 2,446 | keep: the answer |
| Nothing waiting. | agent/queue | 1,957 | keep: the answer |
| Nothing waits for you. | inbox/decisions | 2,691 | keep: the answer |
| Nothing written of what it is. | agent/what-it-is | 3,669 | keep: the answer |
| no item finished in the window | progress/finished | 3,669 | keep: the answer |
| no stock here is measured | forecast/levels | 3,058 | keep: the answer |
| nothing happened here in this time | since/when | 4,158 | keep: the answer |

### A4. A column's words for no value (`none:`)

| none | where | verdict |
|---|---|---|
| never | part-flow/unmeasured, part-process/unmeasured, part-stock/unmeasured | keep: the answer for a cell with none |
| no goal | agent/its-place | keep: the answer for a cell with none |
| no handoff yet | agent/knows | keep: the answer for a cell with none |
| no other block | agent/agent | keep: the answer for a cell with none |
| no materialization | agent/what-it-made | keep: the answer for a cell with none |
| no roles | agents/agents, agents/roster | keep: the answer for a cell with none |
| none | agent/its-runs, overview/runs-blocks | keep: the answer for a cell with none |
| none (no materialization matches this id) | agent/summary, goal/summary, session/summary | shorten: none |
| nothing | agent/its-place, agent/its-runs | keep: the answer for a cell with none |
| nothing compared yet | agent/move, inbox/decide | keep: the answer for a cell with none |
| nothing recorded yet | agent/now | keep: the answer for a cell with none |
| – | agent/its-runs | keep: the answer for a cell with none |

### B. The base-query candidates (`ergostat/modelquery/candidates.py`)

A candidate's `says` is the question it answers, drawn as its panel's title: kept (a title). Its `why` is a decisions
option (`root`), not words. Its empty words and its `of:` templates:

| string | where | verdict |
|---|---|---|
| `reached {finished states} in the window, {finished an hour} an hour; {not finished} still open` / `reached {finished states} in the window` (of:) | PURPOSE `purpose` ("Its work done"), SCOPED `purpose` | shorten: `{finished states}, {finished an hour} an hour; {not finished} open` / `{finished states}` |
| Nothing needs attention: no goal is stuck or correcting. | `attention` | shorten: Nothing needs attention. |
| Not measurable yet: the goal has no reading in the window. | the goal's `off` | shorten: Not measurable yet: no reading in the window. |
| Nothing consumed anything in the window. | `costs-top` | shorten: Nothing consumed in the window. |
| Every goal here is met: nothing to focus on. | `loops` (Focus) | shorten: Every goal here is met. |
| None of its work reached its end in the window. (×3); Nothing waits for you. (×2); No block has run in the window. (×2); Nothing spent in the window.; Nothing is on the record here in the window.; Nothing in the model counts these items.; Nothing in the model counts it now.; Nothing happened here in this time.; Nothing it made is on the record.; None stands out.; None of its stocks read in the window.; No unfinished item its stock counts.; No stock of its own here, or none read in the window.; No stock here is measured.; No run of its loop touched this item.; No run of it is kept in the record.; No item has left a state yet.; No item finished in the window.; No goal is held here.; No flow of its own here, or none known in the window.; No fields.; No change recorded.; No block of its loop has run in this window.; No block of it ran in the window.; No alarm raised.; No AI cap here.; It touched no part of the model then.; Choose an item above. | their questions | keep: each is the answer, that there is nothing |

### C. The components' fixed captions

| caption | where | ink | verdict |
|---|---|---|---|
| `counts · per minute`, `levels · items`, `rates · tickets/h` (a pane's head) | C3 Time chart (`components/general.tsx`, its panes) | ~1,100 px² a pane | shorten: the unit alone (`per minute`, `items`, `tickets/h`), the axis' label; the kind word only where there is no unit |
| `Left out, wired to nothing here: 10 collectors: …` | a diagram cut to its part (`lib/layout/split.ts looseLine`), Overview's Control loops | 4,900 px² (Overview) | shorten: `Wired to nothing: 10 collectors: …` (the names are the data) |
| `N more columns when wider` | C1 Table, narrow (`kinds/general.tsx`) | ~1,800 px² | keep: it says data is hidden (tests and the vocabulary's NARROW_NOTE hold it) |
| `50 of 9,249 shown` | C7 Log | ~1,500 px² | keep: both numbers are the answer's |
| `Nothing to show.` (a panel with no `empty:`) | C1, C2, C4 | ~2,000 px² | keep: the answer, there is nothing |
| `show it in the panels that read $X (click again to let it go)` | a graph's says, when it selects (`kinds/general.tsx`) | ~5,500 px² | not changed here: an instruction drawn only on a graph that sets a variable; proposed: remove (section 4) |
| the Query page's section count line, from the engine (`modelquery/answer.py _bounded`): `34 parts, all drawn`, `first 20 of 60 ticket items, newest first` | each section of a bare slice | ~2,000 px² a section | shorten: `34 parts`, `first 20 of 60 ticket items` (the counts are the data; "all drawn" is what not cutting means; the order is the table's) |

### D. Page heads and the page's own words (outside the panels)

| words | where | verdict |
|---|---|---|
| `The whole slice: 34 parts, each rendering it has data for, cut short.` | Query page, a bare slice's line (`pages/query/SliceView.tsx`) | shorten: `34 parts` |
| `A panel draws one rendering: choose a section's heading, or end the query with \| as and a shape.` | the same, its second line | remove from the page (kept as the disabled buttons' tooltip, no ink) |
| `first drawn 14 ms · all 435 ms` | the same | remove: a timing, not the answer; kept as data on the page (`data-first-ms`, `data-all-ms` on `[data-testid=slice-times]`) for the tests |
| `laid out by the solver: 2 of 10 sections (17 ms, 773 rows scored, converged)` | the same | remove: the explain view's, kept as data (`data-drawn`, `data-sections`, `data-ms`, `data-work`, `data-ended` on `[data-testid=slice-solved]`) |
| `Narrow:` | each section's narrowing steps | remove: the steps are buttons of query text, `\| stocks` |
| ` 3 materializations have items here.` | the Items section's count line | remove: the index says `Items (3)` already |
| `Left out by the layout (empty, or what they answer is above): …` | under the slice | shorten: `Left out: …` |
| `A model query: what to read \| what to keep \| as a shape (table, series, graph...).` and the SQL, PromQL and events lines | under the query editor (`pages/query/index.tsx`) | shorten: the variables alone (`:system, :since, :until`, `$window`), then `⌘↵ runs it.` and the guide's link |
| `Time off and back in: over the last 17m. Back in: typically, from going off to holding again.` | under the Goals page (`pages/goals/index.tsx`) | remove: the window is the header's, the columns say the rest |
| `chirp · Overview`, a page's name and kind | every page head | keep: the title |
| `More on this page 9 panels` | the solver's folded row | keep: a disclosure's label, its count the data |
| `Edit`, `Draft a page with AI…` | every page | keep: interaction |
| `Open in Query` | every panel's head | keep for now: interaction, but the largest template ink left (section 4) |

## 4. What would go further (the owner's decision, not done here)

- **`Open in Query` on every panel** is drawn once a panel, and with the page's name and its two buttons makes the ink outside the panels: 17% of
  the Overview's ink (24,908 px²), 15% of the item's, 6% of the Goals page's. Shorter (`Query`), shown on hover, or one per page section would each cut it; it is the panels' common
  affordance, so it is not changed without the owner.
- **Titles as questions** ("What happened to it, over its life?", "Which parts did it pass through then?") are the
  item page's largest template ink (13%). Titles are kept by this audit; shorter titles are a design decision.
- **Dated ticks** on spans ("2026-12-06 17:19:41 PST", 23 characters a tick) are the item page's next (10%): a
  component change (the first tick dated, the rest the clock) would halve them.
- **The data-ink as a solver term** (a rendering's template words priced before drawing): the measure is ready
  (`elementDataInk`), the rule is the owner's (`docs/SOLVER-RULES.md`).
- **The graph's select caption** (`show it in the panels that read $X (click again to let it go)`): an instruction;
  proposed: remove, its cursor and the picked mark say it.
