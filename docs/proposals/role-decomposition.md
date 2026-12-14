# Replacing an AI, and taking it apart

Proposal, 2026-12-01. It changes no code. It answers the owner, 2026-12-01: *"it should draft a replacement for AI by
itself, and it should shadow. You have skipped 2 rungs in the ladder, narrow-ai and program. There is another concern
here: an AI might be doing several things; to replace it might mean using narrow-ai for one thing and a program for
another thing and a rule for another, and they combine in some sort of way. They probably combine by publishing events
that modify a projection (or several projections). So there is a step of 'replacing', but there is also an aspect of
'decomposition'. Decomposition would be about reducing the role of an AI block."*

It builds on the ladder moves (`docs/bible/proposals/ladder-moves.md`, built in `ergostat/ladder/`) and on NOTES.md's
refactor path: *"start with the universal agent, the AI agent, filling every role, then decompose and move each role
down the ladder."* The first half of that sentence is built. Decomposition is not.

## The owner's decisions (2026-12-01)

The owner answered section 6:

- **Modelling drafts replacements on its own: yes.** *"yes, absolutely. It should draft a replacement for AI by itself,
  and it should shadow."* Off for a new model (invariant 12: the modelling template's `ladder: draft`, off by default),
  on in `examples/aws-sim`.
- **Q1, a draft agrees when it passes the same checks as well: yes.** For events and actions: the same result on each
  item.
- **Q2, ergostat may add an AI-written Python program and run it as a block: yes, with human approval by default.**
  *"yes, with a configuration for human approval, default to human approval, `accept: all` removes human approval."*
  A drafted program is held for the owner's approval before it is added: an Inbox decision showing the program, its
  replay results and its sandbox. Under `accept: all` that decision is answered by policy (recorded as by policy,
  undoable as any answer). The setting is explicit in the modelling template: `drafted-programs: ask` (the default: held
  for you; `accept: all` answers it) or `owner` (held for you whatever `accept` says).
- **Q3, `accept: all` may write a split into several blocks: yes** (the parts shadow first).
- **Q4, how much work the AI does: not decided.** The owner: *"it should not be based on AI dollars, it should be
  measured in outputs, but the real question is how much work the AI does. It could be a combination of AI spend and
  CPU and mem and disk, but an AI block might be doing most of its work with RPC calls to other systems, so it's not
  easy to measure. If it affects several projection items, that's a hint; the amount of change might be different
  because of the external systems ... or it might be a high value change that is just one field. I think the only way
  to determine this is analyzing the context that it's used in."* **Open question:** a measure of the work a block
  does, read from the context it is used in (what its outputs feed, which goals they serve, what its calls to other
  systems change), not from dollars, items changed or fields alone. Phase 6 (the AI's share held by a goal) waits for a
  design of that measure; nothing of it is built.

## 1. The problem

**What is built.** A role (a block) moves down the ladder by naming one candidate (`moving: {to: B, phase: shadow}`).
The candidate decides on the same input, without acting, and its decision is compared with the incumbent's. A
**decision** is one thing: the outputs it commands (flows moved, blocks commanded) and one word (`verdict`)
(`ladder/core.py`, `decision`, `of_lines`). Three things are missing:

1. **Nothing drafts a candidate.** The owner writes it by hand (ladder-moves §7: "drafting is a later step").
2. **Agreement is blind to what most AI blocks make.** `of_lines` drops every `{"event": ...}` line and every
   `propose`/`draft` line. A block whose work is events that change items, or drafts, always "agrees" on `{}`.
3. **A move replaces the whole block with one block.** An AI that does five kinds of work in one run can only move
   when one cheaper block does all five. That rarely exists, so the role stays AI.

**What AI blocks actually do.** Each run of these is several kinds of work. The rung each part could reach is a guess
from reading the prompt and the code, which is exactly what the record should confirm or refute (section 3).

| Block | Its kinds of work in one run | Where each part could go |
|---|---|---|
| `answer-tickets-ai` (aws-sim, the ladder's assist demo) | read a ticket; sort it (refund, how-to, bug, outage); answer it; escalate some; count | sorting by the ticket's fields: **rule** (`lookup`). A how-to answer from kept answers: **program**. Escalate when the customer is on an open incident: **rule**. A free answer to an odd ticket: **narrow AI**. The rest: AI |
| `drafter` (modelling) | look at the events' shape; choose the `query:`; split into kinds; choose the key; map states; give each field a type; name it; review until explained; or say `cannot` | the query by source: **program** (`source == 'collector-x'`). The kinds: **program** (`events kinds` already suggests them). The types: **program** (`materialization try` already says the narrowest). The key: **narrow AI**, or a program that prefers a field named `id` unique per thing. States in order, the name and title: **narrow AI**. A shape nothing fits: AI |
| `improver` (modelling) | read fit and findings; recalibrate a parameter; fix bad practice; add a missing flow or delay; disagree with the code | recalibration: **program** (ergostat's calibrations already are one). Findings with one mechanical fix: **rule** (the fixer already does several). A flow the structure finder found: **narrow AI** (write the change, cite it). New structure from reading the code: AI |
| page designer (modelling) | answer a question with a page | **already decomposed by hand**: rule (`page-rule`), program (`page-finder`), narrow AI (`page-adapter`), AI (`page-drafter`), the lowest that can answer first |
| modelling's requests | answer what `check` finds | **already decomposed by hand**: the fixer (program) answers what it can, the modeller (AI) the rest |
| `groomer` (the factory, `dev/model/backlog.yaml`) | per gap: dependency links; value, size and risk; close as done or duplicate; split a large one | "done on main": **program** (the gap's branch merged, its files present). Size: **program** from the diff sizes of similar gaps. Value and risk: **narrow AI**. Duplicates: **narrow AI**. Links needing a quoted line: **narrow AI** (its program already refuses one without a quote). Splits: AI |
| `pipeline-manager` (the factory, `dev/model/manager.yaml`) | per situation: continue, reapprove, flake, measure, file a gap; once a day a review | its prompt lists the coordinator's patterns, most of them **rules** on the situation's kind and fields ("a queue failure on tests that fail on main too: reapprove", which a program already verifies). Unknown situations and the review: AI |

Two things to take from the table:

- **There are two ways to take a block apart.** By **output** (parts of the result: which fields, which event types,
  which kinds of proposal) and by **input** (which cases: a cheap block answers the cases it is sure of and passes the
  rest up). The page designer and modelling's request tiers are split by input. A drafted materialization is a case for
  splitting by output: its key, its types, its states and its name are different work.
- **Ergostat already does this by hand, twice.** Nothing observes a block's runs to find the split, proposes it,
  or checks that the parts together do what the whole did.

## 2. Drafting a candidate at every rung

### The evidence

Everything comes from the role's own record, never a scan:

- **its inputs**: what each run was given (its trigger, its item, the context). *Today a run's input is not kept*:
  the shadow decides on the live input only. Kept for a role with drafting on (bounded: the last 200 runs' inputs,
  a file each beside the run, forgotten as transcripts are).
- **what it made**: the events its runs caused (built 2026-12-01: every event names its run, `causedby`; the model
  query's `made`), and its output lines (commands, decisions, proposals).
- **how it worked**: its sessions' transcripts (the tools it called, in order; the files it read; its turns and cost).

### Who drafts

A **role drafter**, a block of the modelling template (on with a new key, off by default, within `ai-daily`), and a
program beside it for the rungs that need no AI. It proposes ordinary model changes: a new block (the candidate,
marked as drafted, section 4) and `moving: {to: CANDIDATE, phase: shadow}` on the role. The judge decides; `accept:`
says who writes it. Never written of its own accord (invariant 12).

| Rung | Drafted by | From | Its first test |
|---|---|---|---|
| **rule** | a program, no AI: for each output, the threshold or lookup on one or two input fields that reproduces the most of what the role did | (input fields, output) pairs | it reproduces 95% of the kept runs |
| **program** | the AI tier writes a short Python program (standard library, stdin to output lines), the role's prompt and 20 to 50 kept (input, output) pairs as its brief | the pairs, the prompt | run on every kept input; its outputs compared as in *Agreement* below |
| **decision** | a program: a short model call whose answers are the verdicts the role gave (`takes.to`, or the words it said) | the verdicts seen | as for program |
| **narrow AI** | the AI tier: the prompt cut to the steps the transcripts show it took; tools cut to those used in most runs; a smaller model (haiku for sonnet, sonnet for opus); a lower budget and fewer turns | transcripts, prompt | a sample of kept inputs (spends money: within `ai-daily`) |

### How it is tried

1. **Replay first.** The judge runs the candidate on the kept inputs and compares with what the role did. For a
   rule or a program this is free and exact; for a narrow AI it is a sample within budget. A candidate that fails
   replay is never shadowed. (This is the judge's way with model changes, applied to a block.)
2. **Then shadow, as built**: sampled at random, spending only above the reserve. A rule or program shadow costs
   nothing, so its sample is 1.
3. **Then approval and alone**, as built (ladder-moves §3, §6). Nothing new.

### Agreement for work that is not one decision

A run's output is compared as its **effects**, not its lines:

- **Events.** The incumbent's events and the candidate's would-be events are each folded onto the items as they
  stood before the run (a scratch fold, the one `materialization try` uses). Per item touched: the same state, and each
  field the role writes equal (text trimmed, numbers within `within`). Agreement for the run is the share of items that
  agree; an item only one of them touched disagrees. Kept **per field** too: "the key always agrees, the title agrees
  41 of 50", which is what decomposition reads (section 3).
- **Drafts and proposals** (a materialization, a model change, a page). "The same text" is the wrong test. A draft agrees
  when it **passes the same check as well**: the judge passes it, it explains the same events, its review numbers are
  no worse, the reviewer passes it. "As good as", not "the same as".
- **Commands, flows and a verdict**: as today.
- **Actions on the world** (an action the block asks through its socket): in shadow there is no socket, so the
  candidate's asked actions are recorded as would-be actions and compared by name and arguments, never taken.

The shadow must keep the candidate's event and draft lines for this (today `of_lines` drops them): in
`ladder.decided`, bounded, never folded into the real record.

## 3. Decomposition

### Seeing the kinds of work

Each run's outputs are grouped by **what they change**: an event's type with the materialization and the fields or state it
changes (`ticket: state → escalated`; `ticket: field answer`); a proposal's kind (`parameter`, `structure`); a flow; a
command. Each group is a **kind of work** of the role. The inputs are grouped too, by the trigger's type and the item's
state and fields, so "which cases" can be seen beside "which parts".

These are items of a built-in materialization, `ergostat.work` (key `ROLE/KIND`), **inferred** (invariant 11), folded from
the role's runs and what they caused. Each says: how many runs did it, the items it changed, its share of the role's
output, and its share of the role's cost (estimated from the transcript's steps before the output: said as an
estimate). Shown on the block's page with existing components (a `table`, and `bars` for the shares).

### Proposing a split

When a kind of work looks cheap (a rule or program reproduces it on replay, or a narrow AI agrees with it on its own
fields), the role drafter proposes a **split**: one model change of several edits, judged as a whole (as a redesign is).

- **Parts.** Each a block of its own with its own rung and its own ladder. Each declares what it owns with `emits:`
  (today the declared output set of a block started by an event, SPEC §9.1; extended to any block). A part that says
  something outside its `emits:` is refused, as a triggered block's is today.
- **The residual.** The original AI keeps everything no part owns. Its prompt is narrowed (the parts' outputs are
  named as done by others), and it may not write what a part owns. What is left to it is a residual in the invariant 7
  sense: the work the parts do not explain.
- **How they combine: through events into materializations.** Each part writes its own events about the same items; the
  materializations fold them by the event's own time. Two shapes:
  - **by output**: the parts run on the same trigger, cheapest first; each writes its own fields; the AI runs last
    on the item as the parts left it. A part that needs another's field is started by that part's event (`on:`).
  - **by input** (a cascade, as the page designer is): the cheap part answers the cases it is sure of and emits
    `ROLE.passed-up` for the rest; the AI is started by that event. The residual is the cases passed up.
- **Conflicts.** One writer per field of a materialization. `check` finds two blocks whose `emits:` write the same field
  (`field-two-writers`) and refuses the split. Order is the event's time; nothing is merged.
- **Rights.** The parts together hold only the valves and actions the original held, each part a subset (invariant 6).

### Judging a split

The parts and the narrowed AI shadow the original together: `moving: {to: [part-a, part-b, ticket-ai-rest], phase:
shadow}`. The combined effects of one input are compared with the original's, by *Agreement* above. A split passes
when:

- the combined output agrees as well as a single candidate must (ladder-moves §6: 90% over at least 20 sampled);
- it costs less;
- the AI's share of the role's output is smaller.

Then approval, then alone: the original block is replaced by the parts in the model. From then on each part moves
down its own ladder, and the narrowed AI is a role like any other, which can be split again.

### The AI's share, held by a goal

The work AI does is a stock that should go down, which is an ergostat loop like modelling's own:

- **stock** `ai-share`: the share of the outputs (items changed, drafts made, commands) made by AI rungs over the
  last 7 days, with the AI's dollars beside it;
- **flows**: work moved down (a part or candidate taking over), and work moved up (a return, a new kind of work
  the AI picked up);
- **goal** `ai-shrinks`, the owner's setpoint (never set by ergostat), with the role drafter as its controller: while
  the goal is off and there is room in `ai-daily`, it looks for the role with the largest AI share whose kinds of work
  include a cheap one, and drafts a candidate or a split.

## 4. How it fits what exists

- **The ladder**: unchanged. Each candidate and each part moves through shadow, approval and alone as built. New:
  `moving.to` may name several blocks (a split), and agreement reads effects.
- **Invariant 3** (adding a role is designing): a split adds roles, so it is a model change, proposed by modelling on
  the owner's behalf (the Supervisor's work), judged, and written as `accept:` says. Under `accept: all` it is written by
  policy and recorded so; the parts start in shadow, so nothing they decide acts until agreement holds. Actions on the
  world stay held as now.
- **Invariant 4**: every part shows its rung; the agents' ladder shows a role mid-split ("ticket answering: 3 parts in
  shadow, 44 of 50").
- **Invariant 5**: the path is visible: the role's kinds of work, which are AI, which moved.
- **Invariant 11**: the kinds of work are inferred; a drafted block says it was drafted (`drafted: role-drafter`) until
  the owner edits it, and an accepted one is part of the model like any other.
- **Invariant 12**: off by default. Nothing is drafted until the owner turns it on; the goal's setpoint is the owner's.
- **Costs**: drafting spends from `ai-daily`; replays of rules and programs cost nothing; AI replays and shadows are
  sampled and keep the reserve, as built. A drafted program runs as any program block does (sandboxed, its timeout).

## 5. Phases

Smallest useful first. Each a session or two of the factory; sizes are net lines, rough.

1. **Agreement on what a run makes** (about 450 lines). The shadow keeps the candidate's events, drafts and asked
   actions; the scratch fold compares items per field; drafts agree by passing the same checks; readings gain
   per-field agreement. Files: `ladder/core.py` (`of_lines` to effects), a new `ladder/effects.py`, `ladder/engine.py`,
   `ladder/readings.py`. Tests: `tests/test_ladder_effects.py` (an event-making role and a drafting role, agreeing and
   not), extended `tests/test_ladder_sim.py`.
2. **Rules and programs drafted for decision-like roles, shadowed** (about 600). Run inputs kept for roles with
   drafting on; the rule distiller (a program); the program drafter (AI tier, with replay as its test); proposed as a
   block plus `moving:`. Files: `ladder/inputs.py`, `ladder/draft/rule.py`, `ladder/draft/program.py`, the modelling
   template's `role-drafter` block and brief. Tests: `tests/test_ladder_draft_rule.py`, `tests/test_ladder_draft_program.py`
   (fake AI), a sim walk from AI to rule on a sorting role.
3. **Narrow AI and decision drafted** (about 300). From transcripts: the tools used, the steps taken, a smaller model.
   Tests: a drafted brief's tools are a subset of the incumbent's; replay sampled within budget.
4. **The kinds of work, seen** (about 400). `ergostat.work` folded from runs and what they caused; the block's page
   shows it (existing components). Tests: `tests/test_work_kinds.py` on aws-sim's ticket role and a fake drafter.
5. **Splitting** (about 700). `emits:` on any block as ownership; `field-two-writers` in `check`; `moving.to` a list;
   combined agreement; the split as one change set; the narrowed AI's brief. Tests: `tests/test_ladder_split.py` (by
   output and by input), a sim walk where the AI's share falls.
6. **The AI's share as a goal** (about 200). The stock, its flows and the goal in the template; the role drafter as
   its controller. Tests: the goal off starts a draft; within budget; nothing without the key on.

**Built (2026-12-01): phases 1 and 2** (`ladder/effects.py`, `ladder/inputs.py`, `ladder/draft/`; SPEC section 10,
*What a shadow compares* and *A replacement drafted, replayed and shadowed*). Phase 6 waits for the owner's measure of
the work an AI does (Q4, above).

Phases 1 and 2 alone give the owner what was asked first: an AI role gets a drafted program or rule, shadowed, with
honest agreement. Phase 4 can be built before 3 if seeing the kinds of work matters more than narrow AI.

## 6. Questions for the owner

1. **Should modelling draft cheaper replacements for your AI blocks on its own, once you turn it on?** It would look at
   each AI block's past runs, write a rule, a program or a smaller AI that does the same, and start it shadowing.
   *Recommended:* yes, behind one switch in the modelling template (`ladder: draft`), off by default, paid from
   `ai-daily`.
2. **When the work is a draft (a materialization, a page, a model change), is "passes the same checks as well" good enough
   to count as agreeing?** Two drafts are rarely word for word the same, but both can pass the judge equally well.
   *Recommended:* yes; for events and commands, keep "the same result on each item".
3. **May ergostat add a Python program the AI wrote to your project, and run it as a block?** It would be tested on
   your role's past runs before it ever shadows, and run sandboxed like any program. *Recommended:* yes, kept as a
   file in the project (`drafted/ROLE.py`) where you can read and edit it.
4. **When modelling proposes splitting one AI block into several smaller blocks, should `accept: all` write that without
   asking?** The new blocks only shadow at first, so nothing changes in the world until they agree with the original.
   *Recommended:* yes, as a redesign is under `accept: all`, recorded as by policy and shown in the Inbox's answered
   history.
5. **How should "how much work AI does" be measured, for a goal that it goes down?** By the share of the outputs (items
   changed, drafts made) that AI blocks made, or by AI dollars a day. *Recommended:* the share of outputs, with dollars
   shown beside it; the setpoint is yours to set.
