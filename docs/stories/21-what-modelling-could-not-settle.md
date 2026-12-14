# Story 21: what modelling could not settle

Status: **first part built** (2026-12-06; the owner: "modelling halfway wins - yes? i dont know, do something with
it"), on the recommended answers to *The owner's decisions* (one row word `assumptions` and one materialization
`ergostat.assumption`; at most 3 open, by value; policy answers structure the record leans to, the owner the rest; the
slip band's words as written). Built: the sensor question (Inbox kind `ask`, its answer kept by the next pass), and the
lines on the materialization page (*What modelling assumed*: ends, keys) and a controller's side panel (*Its loop, as
modelling found it*: law and slip band, sensor, an assumed setpoint), from `numbers/assumptions.py`; who answers is the
modelling3 setting `asks` (structure, owner, all). The setpoint question is `numbers/assumed.py`'s (the model-language
forms). Not yet: steps or mentions, identity, a typed field refusing events, clocks, the loop's two tests and re-check,
the reaction table, the item page's *What it is taken to be*, and the two options on Decisions: each needs modelling to
emit the hypothesis with a reading an answer can change.

Tests: tests/test_assumptions.py

It is written against what the modelling rebuild produces (the insight hunt's report, section 5: the object-centric
front end, per-object loop shapes and the reaction form, hazard-and-size scoring, falsifiable loops, the missing
language, AI labelling of program candidates). Most of that is not on main yet: the boxes below show only what
modelling writes. A part modelling never produced has no line, and no box is shown empty for it.

**Who:** the owner, or an AI agent acting for him under `accept: all`, with a model modelling drafted from his
record.
**When:** a draft is mostly right, but some of it is a choice modelling made between two readings the data supports
about equally: is this event a step in an agent's life or does it only name the agent; is `cancelled` an end; which
stock does the scaler watch; what number does the dispatcher hold. Today modelling settles each choice by a fixed rule
and says nothing about it. Each one answered closes a gap that searching longer does not close.
**In their words:** none for this story yet; it comes from the insight hunt (report section 4, *Halfway wins*). It
must keep to what he has said: "Building models by hand was too complicated" (2026-11-28, so the answers have to be a
few, not a form to fill in); "I don't want to approve anything, man" (2026-11-30, so `accept: all` answers what it
can); the Inbox holds only decisions (2026-11-28), with faults and status kept apart.

**Done when:** for a drafted model, the owner (or an AI by policy) can see what modelling assumed about each part, and
how sure it is. He is asked at most a few questions at a time, the ones whose answers change the most. An answer is
written as a declared fact (invariant 11) that the next modelling pass keeps. The rest are lines on the materialization,
item and block pages, never Inbox entries.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open the Inbox after a new source has run a day | at most 3 questions from modelling, each with its two readings side by side and what changes under each | What does modelling need from me? |
| 2 | answer one ("only mentions the agent") | it is answered and recorded as mine. One answer covers every event of that kind from that source, and the next question takes its place | Did one answer cover the whole group? |
| 3 | open a materialization's page | *What modelling assumed*: each type, end, key, relation and clock as a yes/no line, marked settled, can't tell, or answered (by whom) | What is this materialization built on, and what is shaky? |
| 4 | open a drafted controller's page | its loop's law, how often it slips from that law (the rung band), and its two tests: does it act, and does what it moves reach what it senses | Is this a real loop, and could a program do it? |
| 5 | open an item page | *What it is taken to be*: its key, the events read as its steps and the ones that only mention it, and the events its typed fields refused | Is this one object, and is everything about it here? |
| 6 | under `accept: all`, look at the Inbox's answered history | the structural questions an AI answered by policy (rung shown), and the setpoints and people's reactions still waiting for me | What did the AI decide for me, and what is still mine to answer? |

## What modelling leaves open: the thirteen kinds, and where each goes

Each one is a typed hypothesis about one part, with its readings. An **Inbox decision** is only for a hypothesis
whose answer changes the model and that the data cannot settle. The rest are **lines**: status on the part's own page
(decisions-not-noise).

| From section 4 | What it says | Where | Who may answer |
|---|---|---|---|
| Types, ends, relations | "cancelled: nothing has left it in 412: an end" | line, materialization page. Inbox only when *can't tell* (too few arrived) | AI by policy |
| Steps or mentions (askhuman's `own`) | "`item.started` names an agent under `data.agent`: a step in the agent's life, or only a mention?" | Inbox, one entry per (kind, source) group | AI by policy |
| Identity | "Key by `pull_request.id`?" "Is (repo, number) the key?" | Inbox when the readings disagree on how many objects there are; else a line | AI by policy |
| A clock per source | family, clock chosen, delay p10/p50/p90, candidates rejected | line, materialization page (its kinds) | none: a fact. Inbox only when two clocks invert order on more than a set share of pairs |
| A typed field refusing events | "`size` grew after it was typed a number: make it text?" | Inbox (it changes the materialization) | AI by policy |
| Writer refusals | "follows `waiting`, +1, lag 36 min, R² 0.98, no setpoint in range: write it with the median, 6?" | Inbox | the loop by policy; **the setpoint is the owner's** (below) |
| Convergence and law | "live Pods per ReplicaSet reach spec.replicas 34/34, chance 24%, median 14 s" | line, controller's page | none: a fact |
| Copy-lint | "equals currentReplicas 508/508: a copy, not a law" | line, beside the law it rejects | none: a program's check |
| Slip band (the rung signal, invariant 5) | about 0: a program could do this; 0.2 to 0.5: follows its law mostly; above 0.6: a relation, perhaps not a controller | line, controller's page | none: a measure |
| The loop's two tests | "acts: X follows within 840 s, 36% · closes: no: what it moves never reaches what it senses" | line. "Strong but does not close" is an Inbox question | AI by policy (unanimous and re-checked), else the owner |
| Program re-check | "senses: depth = queue.depth 100%" | line, under the two tests | none: a program |
| Families that look like decisions, and their reactions | "`pod.restarted` follows `probe.failed` on the same pod within 30 s, 41 of 44, against 3 in shuffled triggers" | one Inbox entry per system, a table of rows to label | AI by policy for rows a program runs; **the owner for rows a person does** (incident response) |
| Identifiability per part | settled, can't tell, or needs an excitation | line. "Needs an excitation" becomes a **step test**, an existing kind that acts on the world and is never answered by policy | the owner (invariants 2 and 6) |

The per-part punch list (pj, key, sts, ..., lsp) is the bench's grading against a truth; a real record has no truth.
On a page it becomes the count of each part's lines by state: declared, settled, can't tell, open. It is a column of
the parts table, not a list of its own.

## How many questions, and which (askhuman-1, askhuman-2)

On 9 drafts (7 dyngen cases and 2 live r13a drafts), 57 of 157 facts were wrong at the start (a grade of 0.64).
Questions ordered by value of information, computed from the draft alone, brought the grade to **0.755 after 3,
0.814 after 5 and 0.935 after 10**. Random questions brought it to 0.70 after 5. The median was **7 questions a
draft** (farm 2, workqueue 5, accounts 11, autoscale 17). aws-sim was not measured.

- **The value of a question** is the chance the draft is wrong there (states nothing leaves but not marked as an end;
  two states with the same successors; a thin R² margin between sensors; a missing setpoint) times the facts the
  answer moves. Per invariant 14 these are facts given to a solver, never a hand-kept order. Add the cost to answer it
  (a yes/no is cheap; a number takes thought), and whether the part is on a goal's loop (a part no goal reads is worth
  less to him).
- **Group before asking.** Inside a (kind, source) group, the truth gave the same answer for every family in it, so
  askhuman's 15 needed steps-or-mentions questions are 8. One answer covers its group.
- **Ask structure, fit numbers.** Lag and sign follow once the sensor is right (5 of 6 loops within 1.5×), so they
  are never asked; modelling refits them at the declared sensor. One is asked only when that refit fails.
- **Never ask** "is this a controller?" (2 useful of 16: decoys are as regular as real decisions) or "is this a new
  kind?" (0 of 2). The better test is whether a family's numbers come before changes in a valve's flow. That test is
  a line, not a question.
- **At most 3 open at a time**, the highest value first; when one is answered, the next takes its place. A question
  whose value falls below its cost is dropped, never shown.
- **Not reachable by questions:** hidden states (accounts' customer) and a quantity no stock holds (inventory's
  `on_hand`). Each is said as a line ("modelling cannot see this: declare a stock"), not as a question.

So a typical new system raises about **5 to 10 questions over its first days, 3 at a time, most of them yes/no**.
Under `accept: all`, an AI answers most of them, and **1 to 3 reach the owner** in askhuman's cases: the setpoints
(dyndraft left them empty in 5 of 9 drafted loops) and the reactions only a person carries out.

## Who answers

Every answer is recorded with who gave it and their rung (invariant 4), as declared (invariant 11), and can be undone.
If the record later contradicts it (a residual), that is evidence and the question is asked again (invariant 7). It
is never overridden silently.

- **AI by policy (under `accept: all`):** types, ends, steps or mentions, identity, a typed field's type, a loop's
  existence, and reaction rows a program carries out. The bar (wave2-5-3) is that the AI answers are unanimous **and**
  the program's re-check passes: on synthetic records that kept real claims 222 of 222 and let 7 of 41 false ones
  through. A split answer, or one the re-check refuses, goes to the owner and says why. The AI answers only from
  program-drafted candidates, never "find the loops".
- **The owner:** a setpoint (what he wants held is his intent; the median is offered and one click writes it); a
  reaction a person carries out (on-call, incident response, a canary rollback a person runs); "strong but does not
  close" when the AI is split; and anything that acts on the world (a step test for an excitation).
- **Nobody:** the lines: clocks, convergence, laws, copy-lint, slips, re-checks. They are measured, not decided.

## The mockup (1280 wide)

`$p`, `$item` and `$block` are the page's bound part. `assumptions` is a new row word (gap 1); every other step
exists.

### The Inbox: modelling's questions

```
┌ For you ────────────────────────────────────────────────── Decisions (C12), repeat: row ─────────────────┐
│  $slice | inbox | where kind = ask | sort value desc | first 3                                            │
│                                                                                                         │
│  question · queue: item.started, item.done, staff.agent.off                     modelling · program · 2h │
│  These 3 kinds name an agent under data.agent. Steps in the agent's life, or does an item only say which │
│  agent worked it?   steps: agent gets busy/idle states · mentions: item → agent relation, agent unchanged │
│  why asked: moves 9 facts · settles 3 kinds at once                                                      │
│  [Steps in the agent's life]  [Only mentions the agent]                                                  │
│ ─────────────────────────────────────────────────────────────────────────────────────────────────────── │
│  question · farm: dispatch.decision                                             modelling · program · 5h │
│  It holds job.started steady. At what number?   median of the record: 6 · range seen: 2 to 11            │
│  [Hold at 6]  [Another number: ___]  [Another controller decides this]                                    │
│ ─────────────────────────────────────────────────────────────────────────────────────────────────────── │
│  question · compute: scaler.desired                                             modelling · program · 5h │
│  Which does it watch?   job submitted (R² 0.38) · job started (0.80) · job running (0.71)                 │
│  why asked: these three move together, so the fit cannot tell them apart                                │
│  [job submitted]  [job started]  [job running]  [none of these]                                          │
└───────────────────────────────────────────────────────────────────────────────────────────────────────── ┘
  "3 more waiting, asked as these are answered" under the list when there are more (the panel's empty and
  folded counts, as today)
```

### The materialization page: *What modelling assumed* (under its kinds)

```
┌ What modelling assumed ────────────────────────────────────────── Table (C1), grouped by about ──────────┐
│  $slice | materialization $p | assumptions | show about, says, reading, sure, by | sort sure                    │
│                                                                                                         │
│  about        says                                                 reading   sure         by            │
│  key          key is data.job_id (every event carries it, 0 reused) yes      settled      program       │
│  end          cancelled: nothing has left it in 412                 yes      settled      program       │
│  end          failed: 3 left it again, to queued                    no       can't tell   (asked)       │
│  relation     job → instance by data.instance; job only mentions it mention  answered     AI · rung ai  │
│  type         size: a number                                        refused  open         (asked)       │
│  clock        job.* by data.at; delay p10/p50/p90 0.4/1.1/9 s       data.at  settled      program       │
│               rejected: arrival order (inverts 44% of pairs)                                            │
└──────────────────────────────────────────────────────────────────────────────────────────────────────── ┘
  empty: "Everything here was declared." (the `empty` option)
```

### A drafted controller's page: its loop

```
┌ Its loop, as modelling found it ───────────────────────────────── Table (C1), one row per loop ──────────┐
│  $slice | block $block | loops | show loop, law, copy, slips, band, acts, closes, recheck                │
│                                                                                                         │
│  B2  desired = ceil(prev × util / 60)   13/14 up-moves · best copy 14%                                   │
│      slips 0.004: a program could do this                                                               │
│      acts: replicas follow within 40 s, 92% · closes: yes, utilisation falls after                      │
│      re-check: senses util = hpa.currentUtilisation 100%                                                │
└──────────────────────────────────────────────────────────────────────────────────────────────────────── ┘
┌ How sure, part by part ───────────────────────────────────────── Table (C1) ────────────────────────────┐
│  $slice | block $block | assumptions | show about, says, sure                                            │
│  sensor    settled · setpoint  answered (owner, 6) · lag  fitted at the sensor · gain  needs an excitation │
└──────────────────────────────────────────────────────────────────────────────────────────────────────── ┘
```

`slips`, `band`, `law`, `copy`, `acts`, `closes` and `recheck` are new columns on `loops` (gap 2). The band's words
are the owner's to choose (decision 4).

### The item page: *What it is taken to be* (in its *Explore it* row, story 20)

```
┌ What it is taken to be ─────────────────────────── Table (C1) ┐┌ Refused ────────────────── Table (C1) ┐
│  $slice | item $item | assumptions | show about, says, sure   ││  all | item $item | items | refused    │
│  key       pull_request.id 88213 (also #412 in repo a/b)       ││  (exists: the events its typed fields  │
│  steps     opened, review.submitted, merged                    ││   refused, each with why)              │
│  mentions  check_run.completed names it (not its life)         ││                                        │
└────────────────────────────────────────────────────────────────┘└────────────────────────────────────────┘
```

### The reaction table: one Inbox entry per system

```
┌ question · aws: 6 kinds of event that look like decisions ─────── Decisions (C12), its detail a Table ───┐
│  item $item | assumptions | where about = reaction | show follows, then, on, within, n, shuffled, label  │
│  follows          then             on    within   n       shuffled   label                              │
│  probe.failed     pod.restarted    pod   30 s     41/44   3          a program (kubelet): AI · policy   │
│  node.tainted     pod.evicted      node  2 min    18/18   1          a program: AI · policy             │
│  alarm.fired      incident.opened  svc   9 min    7/9     0          [a person: their loop?] [no]        │
│  ...                                                                                                    │
└──────────────────────────────────────────────────────────────────────────────────────────────────────── ┘
```

## Gaps (what this needs that is not on main)

1. **`assumptions`, a row word** (model query), on any part: a row for each hypothesis modelling settled or left
   open. Columns: about (key, end, type, relation, steps, clock, sensor, setpoint, lag, gain, reaction, ...), says (in
   words), reading, alternatives (with what changes under each), sure (settled, can't tell, needs an excitation,
   answered, open), by (program, AI, owner, with rung), declared (bool), value. It is folded from modelling's events
   into a materialization, `ergostat.assumption` (CLAUDE.md: what the owner cares about is an object with a history and a
   page), never a JSON file of the run. One row word for all thirteen kinds, filtered by `where about = ...`, instead
   of a row word for each.
2. **New columns on `loops`:** law, copy, slips, band, acts, closes, recheck.
3. **An Inbox kind `ask`** (type `question`): made from the open assumptions with the highest value, 3 open at most,
   one per group. Its answers are written as declared facts the next modelling pass must keep.
4. **Two options on Decisions (C12):** a number field on an answer ("Another number: ___"), and a detail table for
   an entry whose answer is a row each (the reaction table). Each is a new option on an existing component, ordinary
   reviewed code; neither is a new component. If the owner would rather not have these, the setpoint becomes 3 buttons
   (median, p25, p75) and the reaction table becomes one entry per row.
5. **Modelling's side** (report section 5, steps 2 to 7): it must emit each hypothesis as an event with its readings
   and value, and keep declared answers as hard constraints. That is the modelling rebuild's work. This page only reads
   it.

## What this asks of a model

For modelling agents (`ergostat help stories 21`):

- **Say every choice that could have gone the other way**, as an assumption with its alternatives. Never settle it
  silently by a fixed rule (`heal.new_kind`, the joins envelope rule).
- **Keep what was answered.** A declared answer is a constraint, not a starting guess. Only a residual reopens it.
- **Ask structure, fit numbers.** Lag, sign and gain are refitted at the declared sensor, not asked. The structure
  asked about is what docs/MODELLING-WELL.md section 2 asks of every loop (*One goal per loop, with a clear setpoint
  and tolerance*; *A named collector and sensor on every feedback path*) and section 3 of every materialization (*Declare
  the states*).

## The owner's decisions

1. Is the mockup approved: the Inbox questions, *What modelling assumed* on the materialization page, the loop's lines on
   the controller's page, and *What it is taken to be* on the item page?
2. One row word `assumptions` and one materialization `ergostat.assumption` for all thirteen kinds (recommended), or a row
   word for each?
3. At most 3 questions open at a time, ordered by value of information (recommended), or another number?
4. Who answers under `accept: all`: AI by policy for structure (unanimous and re-checked), the owner for setpoints
   and for reactions a person carries out (recommended)? Should a setpoint also go to AI by policy, as the median,
   under `accept: {control: auto}`?
5. The slip band's words: "a program could do this", "follows its law mostly", "a relation, perhaps not a
   controller"?
6. The two options on Decisions (gap 4), or the fallbacks without them?
7. Hidden states and quantities that no question reaches: a line saying "declare a stock", or a form to declare one
   (a separate story)?
