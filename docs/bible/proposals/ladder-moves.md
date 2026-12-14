# Proposal: a role's moves down the ladder

> **Status: PROPOSED (2026-11-30).** The contract below is the coordinator's (shared with the builder of the first
> move, human + AI assist). Every **Recommended** line is a decision the coordinator made for the owner, pending the
> owner's review; none is settled until the owner says so and NOTES.md records it.

The owner, 2026-11-30: *"The goal is to get down as far as we can. If it needs an approval, yeah. ... The rest of the
ladder, we do want it ... If you can think of a way to do the full ladder, plan it out, implement it, and somehow test
it, that would be very nice."*

## 1. The contract

The rungs are unchanged (invariant 4): person, AI, narrow AI, (decision), program, rule, retired. A role's states as it
moves, each line who acts and who else is on the role (the owner's list):

    human alone · human + ai assist · ai + human approval · ai alone · ai + narrow ai assist ·
    narrow ai + ai approval · narrow ai alone · narrow ai + program assist · program + narrow ai approval ·
    program alone · program + rule assist · rule + program approval · rule alone · rule + retired check · retired

- A **role** is a block of the model and what it serves (its `out:`, the valves it moves, the blocks it commands, the
  goals it reads). Its name is the block's. The block filling it now is the **incumbent**.
- A **move** takes the role from its incumbent's rung to a **candidate**'s lower rung (one rung or more: skipping is
  allowed). While it moves it has a **phase**:
  - `assist`: the incumbent (a person) acts; the candidate decides without acting, and its help is shown.
  - `shadow`: the same without showing (a machine incumbent): the candidate's decisions are compared, never acted on.
  - `approval`: the candidate acts; the incumbent approves or corrects each action, or a `sample` of them.
  - then the candidate stands **alone** and becomes the incumbent for the next move.
  - `check` (only with `to: retired`): nothing runs for the role; was anything worse? (the **retired check**)
- **Agreement**: how often the candidate's decision matched the incumbent's, over the last N, said with N.
- Each phase change is an **Inbox decision** with its evidence. A drop **returns** the role a phase, said plainly.
  Nothing moves without the owner.

```yaml
blocks:
  triage:
    type: person            # the incumbent, as today
    moving:                 # a move under way (absent: the block stands alone)
      to: triage-ai         # the candidate: a block of a lower rung, or `retired`
      phase: assist         # assist | shadow | approval  (check, with to: retired)
      sample: 1             # approval: the share of the candidate's actions the incumbent checks (1: every one);
                            # shadow: the share of the incumbent's decisions the candidate also decides
      within: 0             # optional: how far two amounts may differ and still agree (a number, or a share: 10%)
```

`check` and `within` are this proposal's additions to the contract (**Recommended**).

The events (append-only, about the role's object `ergostat.ladder/ROLE`, a built-in materialization):

| Event | Data | When |
|---|---|---|
| `ladder.decided` | `role, by, phase, about, decision, run` (and `cost`, when known) | the candidate's decision (not acted on in assist and shadow) |
| `ladder.compared` | `role, about, agree, incumbent: {decision, by}` | once the incumbent's own decision is known |
| `ladder.skipped` | `role, about, phase, why, sampled` | a decision the sample or the budget left out (the owner's decision, section 3) |
| `ladder.approved` / `ladder.corrected` | `role, about, action` (a correction: the incumbent's `action` instead) | approval phase |
| `ladder.dismissed` | `role, to, why` | the owner said no to a proposed move: not asked again for the next N compared |
| `ladder.moved` / `ladder.returned` | `role, from: {rung, phase}, to: {rung, phase}, why` | the owner accepted a move, or a return |

No block may print a `ladder.` event: they are ergostat's own (as `loop.` and `valve.` are).

## 2. A decision, and what agreeing means

A role's **decision** on one input (`about`: the item it took, else the run's trigger) is what its run would do
through the role's outputs, normalised: `{"outs": {"flow.done": 3}, "verdict": "urgent"}`:

- `outs`: each output it would command, a flow moved, a block commanded, a goal's setpoint set, an auxiliary set, by
  its amount (amounts of zero dropped, so "did nothing" is `{}`);
- `verdict`: the word it decided: a controller's `decision` line, or the state an item-taking block moved its item to.

**What else a run makes** (2026-12-01, docs/proposals/role-decomposition.md §2, the owner's answers there): a shadow
also compares the run's events, drafts and asked actions (`ladder/effects.py`; SPEC §10, *What a shadow compares*):
the events folded onto each item as it stood before the run, agreeing per item and per field; a draft agreeing when it
passes the same checks as well; the actions by name and arguments. A decision with none of them is as below.

Two decisions **agree** when their verdicts are the same word (case and spaces aside; both none agrees) and they
command the same outputs, each amount within `within` (0 by default: equal; `10%` a share of the larger). Kinds of
agreement by pair of rungs:

| Incumbent → candidate | The decision compared | Agrees when |
|---|---|---|
| person → AI | what the person reported (`--done N`, the item's state they chose) | the same verdict; amounts within |
| AI → narrow AI | the AI run's output lines | the same verdict and outputs |
| narrow AI → program | the narrow AI's verdict (a classification, a routing) | the same verdict (programs are exact) |
| program → rule | the program's command | equal outputs (or within `within`, for a rule's threshold that rounds) |
| rule → retired | nothing to compare: the retired check (section 5) | its goal or stock no worse |

What "decides without acting" means per rung:

- **AI and narrow AI**: its block runs on the incumbent's input (the same stdin the incumbent was given), with no
  valve: its output lines are parsed into a decision and never taken (no `valve.opened`, no command, no event
  recorded but the `ladder.decided`), its session has no socket (no action can be asked), and it spends from
  `ai-daily` (the day's budget, SPEC §9.9) like any run; past it, no shadow run starts and the role says so.
- **Program**: the same, as a process with the role's input; bounded by its timeout.
- **Rule** (a built-in block): stepped once on the incumbent's inputs, as `numbers/closedloop.Shadow` steps the
  engine's own blocks without its machinery: its output is the decision.

## 3. How each phase runs

**Assist** (a person incumbent: the other builder's). The candidate decides when the person is asked; its decision is
shown only after the person answers; the person's answer is the incumbent's decision.

**Shadow** (a machine incumbent). The incumbent runs as before and acts. Beside its runs the candidate decides on the
same input; `ladder.decided` then `ladder.compared` (the incumbent's decision is its run's own lines).

**The owner's decision (2026-11-30):** *"the shadowing seems pretty safe, as long as we have AI budget available it's
probably always worth doing the shadow, or do shadowing in a sampling way, choose a few instances to do randomly."* So:

- `sample:` applies to shadow too: the share of the incumbent's decisions the candidate also decides, **chosen at
  random**. Each choice is recorded (`ladder.decided`'s `sampled: {draw, share}`, and a skipped one as
  `ladder.skipped` with its draw), so the sample is honest: anyone can see which were chosen and why.
- **A shadow spends only what is left.** It yields to the agents that act: a shadow run of an AI or narrow AI draws on
  the day's AI budget (`budget: daily`, SPEC §9.9) only while more than a reserve of it is left for real work (20%
  by default: `ladder/engine.py` RESERVE, to become a key when the owner wants it set); below it, and whenever the day's budget is tight, the shadow is
  **skipped and counted as skipped** (`ladder.skipped`, `why: budget`), never queued.
- Agreement is always said over the **sampled N**: "matched 47 of the 50 sampled".

**Approval**. The role's runs are given to the candidate, which decides; then:

- `sample` picks which decisions are checked, at random, the draw recorded (`sampled: {draw, share}`: checked when
  the draw is below the share). One not checked is acted on at once (`ladder.approved`, `by: sample`).
- **A person incumbent**: a checked decision is held in the Inbox (kind `ladder`): *Approve* acts on it (`ladder.approved`);
  *Correct* with the person's own action acts on that instead (`ladder.corrected`); both compare.
- **A machine incumbent**: it is asked with the candidate's proposed action (it decides on the same input, in
  shadow); agreeing, the candidate's action is taken (`ladder.approved`, by the incumbent); a mismatch is held for the
  owner, both decisions on the entry: *Approve* takes the candidate's, *Correct* the incumbent's.

Acting is the role's own output lines taken as any run's are (the valves the owner granted the role: invariant 2, 6);
nothing outside the role's outputs is ever changed.

**Alone**. The candidate is the role's block; nothing is compared. Its outcomes are still read (section 6), and a
drop proposes a return to approval.

## 4. Approval by a costlier agent, sampled

The incumbent is the costlier agent. **Recommended:** approval starts at `sample: 1`; once agreement holds at the
proposal threshold the next proposal lowers the sample (1 → 1/2 → 1/5 → 1/10), each its own Inbox decision, before
"let it stand alone". The sample is in the YAML so the owner sees it and edits it.

## 5. The retired check

`moving: {to: retired, phase: check}`: the role's runs are not started (each due run is `ladder.decided` with
`by: retired`, decision `{}`). Its outcomes over the check are compared with the same span before it began: the share
of time its goal (the goals it reads, else those of the stocks its flows touch) was met, and its stock's mean level.
**It passes** when, after at least the minimum span (**Recommended:** 20 would-be runs and one day), the goal was met
at least as often (within 5 points) and the stock is no higher (within 10%). Passed, the Inbox proposes retiring the
role: the block is removed from the model and its agent is shown retired, a success (invariant 4). Failed, it
proposes a return.

## 6. When to propose a move, and when to return one

Readings per role and phase, folded from its `ladder.*` events (never a scan: the role's own events, read once and
then from the last seq):

- **agreement**: agreed of compared, over the last N sampled (**Recommended:** N = 50, said with N: "matched 47 of
  the 50 sampled"); and how many were skipped (by the draw, or for the budget);
- **outcomes**: the share of the phase's span its goal was met, against the span before the move;
- **cost**: the candidate's mean cost a decision against the incumbent's (from the runs' `ai` usage; a program and a
  rule cost nothing but time).

**Recommended thresholds:**

- **Propose the next phase** when at least 20 have been compared in this phase (the minimum N), agreement over the
  last N is at least 90%, the outcomes are no worse (as in section 5) and the candidate costs no more. Shadow and assist
  → approval at `sample: 1`; approval → a lower sample, then alone. Alone (and a lower move offered when a candidate on
  a lower rung exists).
- **Return** when agreement over the last 20 falls below 75%, or the outcomes are worse: approval → shadow (assist
  for a person), alone → approval at `sample: 1`, a retired check → the rule alone. Said plainly: *"triage returned to
  shadow: matched 12 of the last 20 (it had 47 of 50)"*. A return is an Inbox decision too, asked at once; while it
  waits, a role in approval holds every action for its incumbent (as `sample: 1`): the candidate never acts unchecked
  on a role that is dropping.
- A move proposed and dismissed is not proposed again for the next N comparisons.

Each accepted move writes the YAML's `moving:` change (or, for alone, the candidate's definition in the role's place,
the candidate's own entry removed; for retired, the role's block removed) as a model change the owner accepted, and
records `ladder.moved` / `ladder.returned`.

## 7. Where a candidate comes from

- **The owner writes it**: a block like any other, named in `moving.to`.
- **The Supervisor or modelling drafts it** as a proposed model change, never written of its own accord
  (invariant 12): **a rule distilled from the decisions recorded** (the role's `ladder.compared` incumbent decisions
  against their inputs: a threshold on one input that reproduces at least 95% of them is drafted as a `compare` or
  `lookup` block, with the share it reproduces as its evidence); a program from the narrow AI's verdict table; a
  narrow AI's brief from the AI's transcripts. Drafting is a later step; this proposal builds the slot (`moving.to`)
  and the evidence.
- **Built (2026-12-01, docs/proposals/role-decomposition.md phases 1 and 2; the owner's decisions there).** With the
  modelling template's `ladder: draft` (off by default) its block `role-drafter` drafts for each AI role the owner
  wrote, from the role's own kept runs (`ladder/inputs.py`: what each run was given and what it made, the last 200):
  a **rule** with no AI (a lookup or threshold on one or two input fields, `ladder/draft/rule.py`, offered at 95%),
  else for a decision-like role a **program** the AI tier writes (`ladder/draft/program.py`, replayed sandboxed and
  offered at 90%). Each is offered in the Inbox (`ladder/ROLE:draft`), held for the owner (`drafted-programs: ask`;
  `accept: all` answers it by policy; `owner` keeps it the owner's), and approved it is a block marked `drafted:
  role-drafter` that shadows the role. Narrow AI and decision drafts are later (phase 3).

## 8. The page

- **A role's ladder** on its block's page and its agent's page: the role's rung and phase now, the candidate, and its
  readings (agreement k of N, outcomes, cost) as a `table` of the model query's readings, and agreement over time as a
  time series of the role's `ladder.compared` (both existing components, no new one: the Design Bible).
- **The agents' ladder** shows a role mid-move: its rung and, beside it, "moving to narrow AI: shadow, 47 of 50".
- **The Inbox** carries each move, return and held approval as a decision (kind `ladder`), its evidence on the card.

## 9. What is built (2026-11-30) and what is left

Built (`ergostat/ladder/`): `moving:` checked by `check` (`spec.py`); the `ergostat.ladder` materialization and its events
(`core.py`); deciding without acting, shadow, approval and the retired check in the engine (`engine.py`: a candidate
never runs on its own; its runs are recorded and charged; a shadow is sampled at random and yields below the budget's
reserve); the readings, folded from the role's own events (`readings.py`) and read as the model query's block readings
(`ladder`, `agreement share`, `agreement said`, `sampled`, `skipped`, `held`, `ladder phase`, `moving to`, `decision cost`,
`ladder outcomes`, `moves`); the moves and returns as Inbox decisions (kind `ladder`) and held actions answered there
(`moves.py`, `inbox.py`); each accepted move written as the owner's model change; a candidate alone whose goals are met less of
the time than in the same span before it stood alone (judged once it has stood a day; after a dismissal, a day later)
returned to approval at `sample: 1`, the incumbent it replaced written back from what its `ladder.moved` kept (`was`:
the candidate's name and the incumbent's lines; a move to alone made before that was kept is not asked about); the agents' ladder and an agent's
"Its place" show the role mid-move; agreement over time (`show agreement share | as series`, the share of the last N
compared at each step, from the role's own `ladder.compared`) drawn on the agent page beside its move; the
comparisons themselves (2026-12-01, the owner: the operator reviews shadow runs and ladder progression): the model
query step `compared` after a block (its own role's, or for a candidate the role it shadows), a row per
`ladder.compared` paired with the candidate's `ladder.decided` about the same item (when, the item, what the incumbent
did, what the candidate would have, agreed or disagreed, what differed per item and field, and both runs: the
candidate's own run is kept on its `ladder.decided` as `own_run`), newest first, the newest 200 by the role's item,
drawn on the agent page as *Its comparisons* and filtered to the disagreements by its variable `compared`; a role's
next step and when (`ladder next`, `ladder when`: `moves.next_step`: its next phase and what it waits for, more
compared, more agreeing, its goals, its cost, the owner, or for an AI role modelling drafts for, its draft), and
`ergostat.ladder`'s list page (design `current`'s `lists`) an overview of every AI role and every role on the ladder:
its rung, candidate, phase, agreement, cost a decision, next step and when; and a simulation of a whole walk (`scripts/ladder_sim.py`,
`tests/test_ladder_sim.py`), with the engine's own path tested in `tests/test_ladder_engine.py`.

Left:
- **assist** at run time is the other builder's (the first move); this side reads its events like any other.
- **drafting candidates** (section 7): rules and programs are drafted (2026-12-01); a narrow AI's brief and a
  decision are not yet.
- an action held for a person and answered in the Inbox is taken there for a flow or an auxiliary; a command to a block
  or a goal's setpoint held that way is refused (it needs the running engine to take it).
- an item-taking role's decision is its output lines; the state it moves its item to is compared when it moves it by
  an event line (`effects.py`, 2026-12-01), not when the lease's end moves it.
