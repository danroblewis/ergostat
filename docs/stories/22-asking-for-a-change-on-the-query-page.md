# Story 22: asking for a change on the Query page, and seeing what it would do first

Status: **mockup, approved to build** (2026-12-06: the owner, "yes, man, come on, do that, work on it"). Its decisions below are open. It builds on story 2 (the Query
page), story 11 (the whole slice drawn there), story 12 (a dashboard built there), story 13 (a chat with a resident
agent: C18 with `send:`), docs/bible/proposals/ladder-moves.md (shadow runs and `compared`), the page solver
(invariant 14, docs/SOLVER-RULES.md) and what the model run already does (ergostat/numbers/simulate.py: the replay and
its fit; closedloop.py: the closed-loop projection and its Monte Carlo risk; replay.py: a recording run on a virtual
clock; sandbox/: the collectors' sandbox).

**Built in part (2026-12-06), on modelling's `assistant: ask`** (off by default; ergostat/query/assistant.py,
previews.py; pages/query/Assistant.tsx). What is built, and where it differs from the mockup:

- *Ask about this page* is under the answer (a link in the page's head scrolls to it): the conversation is a session
  (`session/page-assistant-CONV`) drawn by C18 as a configured transcript panel, and C18's own box (SendBox) posts to
  `POST /api/assistant/ask` with the page: its source and query, each section the slice view arranged (its query and
  size) and the arrangement in words as the trace. No new component.
- **The role "answer on the Query page", down the ladder** (not one AI block): the program `page-answers` (rung 4, agent
  `page-reader`) reads a goal's setpoint, a parameter, a declared law's parameter, a field's type, "show it as SHAPE"
  and "what is on this page" with no AI; with `ai: true` the AI agent `page-assistant` answers the rest, and a change it
  asks for is said in the program's words and carried out by the program in a run of its own. Not resident yet.
- **Its items**: `ergostat.query-ask` (not `ergostat.ask`, which is record-use's): asked, then answered, or previewed
  then applied or denied as its `ergostat.model-change` goes, or failed (with why). Stocks `asks-open` and
  `changes-asked-waiting`, their flows each declared on the block that moves them; goal `asks-answered-all`.
- **Previews, said in words in the conversation** (the `tentative` step and its C3/C1 panels are not built): a goal's
  setpoint exactly on its own readings (how often and how long it would have been off, the engine's hysteresis); a
  field's type by folding its objects again into a scratch copy (events refused, objects that differ, values that do
  not fit); a setpoint, parameter or law simulated with the loops running (closedloop.risk), before and after from one
  start with one seed, in four scenarios (as things are, arrivals x3, an outage of the blocks that take items, a cost
  spike x3; one the model cannot say says why it is left out), a goals table each, the model's honesty (its replay of
  the last week, scaled error) beside it. A shape change is the query run, with *Draw it here*.
- **Approve and deny**: a change is proposed through `improve.submit`, the owner's words (an `ergostat.message`) its
  evidence; the judge, then the Inbox or the accept policy, write it. Once the judge passed it, its Inbox entry (C12)
  is drawn on the page under the conversation.
- Not built: rows 5 to 8 (a new controller or loop, a rung's shadow, a collector in a sandbox, world actions held),
  the page drawn tentative and solved twice, the `tentative` / `runs before after` / `scenarios` model query steps,
  a claim's query with *Into the box*, the owner's decisions 1 to 7.

Tests: tests/test_query_assistant.py, tests/test_react_query_assistant.py

**Who:** the owner, on the Query page, looking at a query and the panels the page solver drew for it.
**When:** what they see raises a question ("why is this stuck?") or a wish ("type `priority`", "add a loop that holds
this queue under 20"), and they want to ask about what is on the screen, and, before saying yes to a change, see what
it would do.

**In their words (2026-12-06):** the Query page "can probably replace a lot of other pages". An AI session there that
knows the query and the panels he is looking at, so questions and change requests have rich context; a change made
live would show after the next refresh, maybe re-running the layout solver. Better, a **tentative** change: the page
shows what would happen if the change were made, so approving or denying it has real context. "Only certain changes
can be simulated... whatever would be possible to simulate would be a net benefit."

And later the same day, user-driven modelling from the Query page: add new collectors, programs and AI agents (maybe
through other loops, "too much for this agent"), add new feedback loops, see them in the diagrams and their effects;
improve "any"-typed materialization fields and see the effects; and above all a before-and-after of the simulation: "the
big benefit of having models and simulations is to test if there would be awful outcomes, or our intended outcomes."

**Done when:** on the Query page, *Ask about this* opens a session beside the answer that is given the page's query,
the panels drawn and why the solver drew each (its trace, in words); it answers questions with the queries it ran,
each runnable in the box; a change it is asked for becomes an item (asked, then previewed, then approved or denied,
then applied) whose **preview** is drawn on the page as a tentative version, by the preview its kind of change allows
(the table below), or says plainly that it cannot be previewed and why; Approve applies it through the assistant's
valve and the page is solved again; Deny records why. The assistant is in the model as a controller block with its
rung, so it is measured and bounded as every agent is (invariant 6).

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | on the Query page, `aws-sim \| goal queue-age \| as control`, click *Ask about this* | the session beside the answer, its first line saying what it was given: "the query, 4 panels, why each is here" | Does it see what I see? |
| 2 | ask "why is queue-age stuck?" | an answer naming the part where the loop stops, each claim with the query it ran under it; *Into the box* puts one in the query box | Why? And can I check it? |
| 3 | ask "show the queue's oldest items beside this" | a tentative page: the new panel drawn where the solver puts it, marked *tentative*; Approve / Deny under the session | What would the page look like? |
| 4 | ask "type `priority` on ticket; it is any today" | a tentative re-fold of the past week: 97% of values fit `low, normal, high, urgent`, 41 do not (listed), the two panels that read it redrawn | What would this break, and what would it make readable? |
| 5 | ask "add a controller that holds queue-age under 20 min by adding a responder" | the loop drawn before and after; the simulation's runs before and after from the same start with the same disturbances; a goals table per scenario (as now, ×3 arrivals, an outage, a cost spike); how honest the model was last week | Would it work, and would anything go awfully wrong? |
| 6 | ask "let a rule route the billing tickets instead of the AI" | the rule run in shadow over the last 200 tickets: agreed on 183, the 17 it differed on, what it would have cost | Would the cheaper rung do as well? |
| 7 | ask "collect the status page's incidents" | the collector run in a read-only sandbox into a scratch record: the events it would have recorded in the last hour, what folds them | What would come in? |
| 8 | ask "restart the payments service" | "not previewable: this acts on the world"; the request held for approval with what the model expects of it, nothing done | Will it act without me? |
| 9 | Approve the change of row 5 | the change applied through the assistant's valve; the page solved again; the item moves to applied | Did it happen? |
| 10 | open its block on the Blocks view | `query-assistant`, AI, a controller, its asks as a stock, what it costs | What is this agent, and what has it done? |

## What this asks of a model

For modelling agents (`ergostat help stories 22`):

Nothing of a model the owner writes: the assistant reads the model and the record as they are. It asks the model for
what every preview needs: goals with setpoints (a goals table is only as good as the goals), stocks with their flows
written as equations where they can be (a simulation is only as good as the model), and disturbances declared
(invariant 7), since the scenarios are the disturbances made worse. Where the model is thin, the preview says so
("the outage scenario changes nothing: no disturbance stands for the service being down"), and that is evidence for
modelling, as a page that does not make sense is (invariant 14).


The goals and loops it previews are only as good as docs/MODELLING-WELL.md asks of every loop (section 2) and materialization (section 3).

## The kinds of change, and the preview each gets

| Kind | Examples | Its preview | How exact |
|---|---|---|---|
| **Questions** | why is it stuck, what fed this stock, what did block X do yesterday | none needed: the answer, each claim with the query that shows it, runnable in the box | the queries are the evidence |
| **View** | a panel, the query, a filter, a dashboard to keep (story 12) | the page itself, tentative: the changed query or dashboard run and solved by the page solver beside the current one | exact |
| **Goals** | a setpoint, a new goal from a query, what a goal reads | its history recomputed over the window: met, correcting, stuck, before and after, on one time axis; a goal that a controller acts on is a control change too (below) | exact for the past |
| **Model understanding** | a materialization's states or end states, an item type, typing an `any` field, a new stock or flow from a materialization | the record re-folded in a scratch copy (never the real one): items, states and counts before and after; for a typed field the share of values that fit and those that do not; the panels that read it redrawn; the replay's fit before and after | exact for the past |
| **Control** | a controller, a gain, a new feedback loop, a valve's limit, a loop removed | the model run forward before and after from the same start, with the same disturbances (common random numbers), N runs each; a set of scenarios including awful ones (×3 arrivals, an outage, a cost spike); a goals table per scenario; and the honesty score: the model replayed over last week against what happened | as good as the model, and it says how good |
| **Rungs** | a role filled by a program, a rule, a narrow AI or another AI; a new program or AI agent | the candidate shadowing past items (ladder-moves.md `shadow`): run on the last N items' inputs, its decisions compared with what was decided, its cost; an AI candidate's shadow costs money, so its cost is said and asked before it runs | exact for those items |
| **Outside** | a new collector, a new source | the collector run once in a read-only sandbox (no writes outside, no valve), into a scratch record: what it would have recorded, what folds it; its schedule's load | exact for one run |
| **World actions** | anything a valve does outside: a restart, a merge, a message sent | **not previewable**, said in those words; at most what the model expects of it (as a control preview); always held for the owner (memory: no approvals; world actions are the one thing held) | none |

A change that is several kinds (a new loop with a new materialization and a new goal) gets each kind's preview, in the
order of the table. Adding collectors, programs and AI agents may be "too much for this agent" (the owner): the
assistant may pass the request on as an item to the loop that builds them (modelling, the factory), and its preview
is then that loop's, linked.

**Nothing tentative ever reaches the real record or the world.** Every preview runs in a scratch copy: its own
`ERGOSTAT_HOME` folder under the home's temp, its own record, metrics written to no store the page's other panels read.
A preview is an event on the change item (`change.previewed`, its results), so a preview is kept and seen again, and a
scratch copy is thrown away after.

## The assistant in the model

The assistant is a role filled by an agent (invariants 2 and 3), declared by the owner when they first open it (an
empty install has none: invariant 12):

- **its items** are the owner's asks, folded from events into the materialization `ergostat.ask`: `asked → previewed →
  approved | denied → applied` (and `answered` for a question, `not previewable` held as `previewed` with its reason).
  Each has a page, a history and a query, as every object does.
- **its block** `query-assistant` is a controller (it decides), rung *AI*, resident (story 13), holding the goal
  *asks answered* (asks waiting, setpoint 0); it acts only through one valve, `apply-change`, which the owner grants
  and which writes the model, a dashboard or a collector's definition, never the world. A world action it is asked
  for goes to the valve that already acts on the world, held.
- **its rung moves down** as every role's does (invariant 5): a question it answers often becomes a saved query; a
  kind of change approved every time becomes a rule (row 4's typing, say).

## Mockup (1280 wide): the Query page with the assistant open, a control change previewed

```
ergostat  System aws-sim v   Overview  Diagrams  Query  Inbox  Goals  Agents                        [last 7d v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Query                                                                                    [Run ⌘↵]  Ask about this
 ┌ Source: (•) model ( ) SQL ( ) PromQL ( ) events ─────────────────────────────────────┐
 │ aws-sim | goal queue-age | as control                                                │                       (A)
 └──────────────────────────────────────────────────────────────────────────────────────┘
 Change ask/12: "hold queue-age under 20 min by adding a responder"  tentative   Approve  Deny  Discard      (B)
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 The loop now                                   (C) │ The loop with the change                           (D)
 [Blocks diagram: queue-age's loop, ink]            │ [Blocks diagram: the same, the new controller and
                                                    │  its edges in the lighter tone, said "added"]
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 queue-age, as now: 20 runs before and after, the same start and disturbances                            (E)
 [Time chart: before (ink), after (dashed ink), each the median with a band of 10%–90%, the setpoint a hairline]
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Goals, by scenario (20 runs each)                                                                       (F)
 scenario        goal          met before  met after   worst after   says
 as now          queue-age        41%         96%        24 min
 as now          ai-daily        100%         88%        $54         over the cap in 12% of runs     (amber)
 ×3 arrivals     queue-age         0%         62%        71 min
 an outage 2h    queue-age        12%         58%        2h 10m
 a cost spike ×4 ai-daily         71%          9%        $190        off in 91% of runs              (red, with the word)
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 How honest the model is (last week, replayed)     (G) │ Ask about this                                   (H)
 queue-age  fit 0.82 · arrivals given · 1 residual │ given: the query, 4 panels, why each is here
 ai-daily   fit 0.64 · cost per run estimated      │ you   hold queue-age under 20 min by adding a responder
                                                   │ query-assistant  A responder controller reading queue-age,
                                                   │   gain 0.5/min, driving the responders valve. Previewed: ...
                                                   │   └ aws-sim | goal queue-age | as control       Into the box
                                                   │ ┌──────────────────────────────────────────────┐
                                                   │ │ Ask about what is shown, or for a change     │
                                                   │ └──────────────────────────────────────────────┘
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Its asks                                          (I) │ Not previewable, held                           (J)
 [Process map of ergostat.ask: asked 1 → previewed 2 → approved 9 / denied 3 → applied 9]  │  ask/14 restart
                                                                                   │  payments: acts on the world
```

The layout above is one the page solver might find, not a layout this story fixes (invariant 14: below).

| Box | What | Component | Query (model query first) | Exists? |
|---|---|---|---|---|
| A | the query box, as story 2 | the query editor | the owner's | yes |
| B | the change being previewed, its state, and its verbs | C12 Decisions (profile *actions*), one entry | `$system \| materialization ergostat.ask \| items \| where id = $ask \| as decisions` | C12 yes; the materialization **new** |
| C | the slice as it is | C10 Blocks diagram | the page's query, as is | yes |
| D | the slice with the change | C10, with an option marking added and removed parts in the lighter tone with their word | the page's query with a new step: `aws-sim \| tentative $ask \| goal queue-age \| as control` | **the `tentative` step is new** (a model query step, its own review); the marking is a new option on C9/C10 (ordinary reviewed code) |
| E | runs before and after | C3 Time chart, bands | `aws-sim \| tentative $ask \| goal queue-age \| runs before after \| show y, r \| as series` | **new expand step** `runs before after` over the change's `change.previewed` results; C3 bands exist |
| F | goals by scenario | C1 Table, `off:` on *met after* | `... \| tentative $ask \| scenarios \| show scenario, goal, met before, met after, worst after \| as table` | **new expand step** `scenarios`; C1 yes |
| G | how honest the model is | C1 Table (or C2 tiles) | `aws-sim \| goal queue-age \| show fit, residuals \| as table` (the replay's fit, which exists in numbers/simulate.py; whether the model query reads it yet is to check) | likely a new reading |
| H | the session | C18 Transcript with `send:` | `$system \| keep block.query-assistant \| sessions \| where id = $session \| events \| as log` | the `send:` proposal (transcript-send.md, awaiting review); a claim's query with *Into the box* is **new** (see below) |
| I | the assistant's asks | C11 Process map | `$system \| materialization ergostat.ask \| moves \| as graph` | yes, once the materialization exists |
| J | what is held, not previewable | C1 Table | `$system \| materialization ergostat.ask \| items \| where state = previewed and not previewable \| show id, name, why \| as table` | yes |

The other previews draw with the same components: a view change is the page itself solved twice (two `PanelBox`
sets, the tentative one marked); a goal change is C3 with `show r, y` before and after; a model-understanding change is
C1 of `states` or `fields` before and after (`tentative $ask \| materialization ticket \| fields`) and C4 Bars of the values
that do not fit; a rung change is C1 of `compared` (ladder-moves.md; exists); an outside change is C7 Log of the
scratch record's events (`tentative $ask \| keep block.status-feed \| events \| as log`).

### What needs a proposal

- **The model query's `tentative` step** (and `runs before after`, `scenarios`): a query read against the change's
  scratch copy and preview results. A proposal to the model query (docs/bible/proposals/model-query.md), not to the
  Bible: no new shape, the answers are S2, S1, S7 as now.
- **Marking added and removed parts on C9, C10 and C11**: a new option on existing components, ordinary reviewed code
  (Bible 4.2), drawn in the lighter tone with the word, never a hue (invariant 13).
- **A claim's query under a turn, with *Into the box*** on C18: a new option on C18; if it is more than an option (a
  turn linking to the page's query box), it is a Bible proposal alongside transcript-send.md. **Flagged for the Bible.**
- **A text diff of the YAML a change writes** (the change as the owner would read it in review): S11 Document has no
  diff profile today. **Flagged as a possible Bible proposal** (a *diff* profile of S11 on C8); until then the YAML
  after is shown as a document.
- No new component is needed for any other box.

## How it fits invariant 14

The assistant does not lay out the page and does not ask for places. Its boxes are candidates the page solver is
given facts about, as any panel: each one's data and how full it is, the forms and sizes it can take, its scope in the
model (the tentative slice's scope is the page's, plus the parts the change adds), and what a reader can do with it
(B and H take actions; a pending preview is something waiting on the reader). "Before beside after" is not pinned:
C and D have the same scope and the same shape, and the solver's existing objectives about related panels decide where
they go. If the solved page does not put them where they read well, that is traced to a missing fact or a rule, and a
new rule is a solver proposal (docs/solver/proposals/), off by default until decided, never a special case for this
page. The session's trace of why each panel is on the page (what the assistant is given in row 1) is the solver's own
account, read, not made up.

## The owner's decisions it needs

1. **Approve and deny, or policy.** The memory *no approvals* says the owner never wants to approve: only world
   actions are held. Should a previewed change apply on a policy (say: no goal worse in any scenario, the model's fit
   above a bar) and only the rest be asked, or is this page the place where he does want to approve? Recommended:
   world actions always held; the others by a policy he sets, default "ask", the policy itself a rung moving down.
2. **The scenario set.** Recommended: as now, ×3 arrivals, an outage of each declared disturbance's source, a cost
   spike ×4, 20 runs each; editable in the model as a `scenarios:` list. Which are his "awful ones"?
3. **The honesty bar.** Under what fit should a control preview say "this model cannot tell you" rather than show
   numbers? Recommended: say the fit always, and below 0.5 draw the after runs in the lighter tone with the words.
4. **One assistant, or one per system.** Recommended: one block, its sessions per page query (re-entrant, as
   residents are per item or topic).
5. **What it may do itself.** Recommended: questions and view changes without asking (a view change applied is undone
   by the dashboard's history); model, goal, control, rung and outside changes previewed and asked (or by policy, 1).
6. **Handing off.** New collectors, programs and AI agents: preview here, or pass to the loop that builds them?
   Recommended: preview the outside and rung kinds here (rows 6, 7); the building of a new AI agent passed on.
7. **The new model query steps and the C18 option** above: write them up as proposals now, or after this mockup is
   approved?
