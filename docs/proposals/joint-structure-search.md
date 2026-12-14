# Joint structure search: materializations, stocks, flows, loops and cascades judged together

> **Status: PROPOSAL, 2026-12-03; stages 1, 2 and 3 built (sections 14, 15 and 16).** The search is built as a library
> (`ergostat/numbers/dyninfer/search`, section 16); modelling3 does not call it yet (section 16 says what it must call).
> Stage 1, the layered baseline it must beat, is `ergostat/numbers/dyninfer` (section 14). Built before it, its ground truth: seven simulated
> systems with known dynamics and a scorer for them (research/materialization-inference/bench, `dyngen.py`, `dynscore.py`;
> README *Dynamics*), and a baseline row on it. Every stage below is measured there before it is kept.

## 1. The idea

Modelling today infers **materializations** from the raw event record (modelling2 and its 22 strategy templates), and one
template (modelling_least_squares, stage 2) then fits **stocks and flows** to each materialization's states, one materialization at
a time. Nothing infers a **control loop**. The owner wants all of it inferred from the record, and wants the layers to
judge one another, improved together by one search:

- the best materializations are ones that can be used as several stocks;
- the best stocks have flows between them;
- the best stocks and flows conserve quantity with the fewest cloud inflows and outflows;
- the best control loops are built on good stocks and materializations;
- the best stocks and materializations are those that support meaningful, verifiable control loops;
- the best loops stack as cascades. Those are also the likeliest to be there: systems that persist are regulated.

This proposal says how: one score over every layer (section 3), one current system changed a move at a time (section
2), the keys at the core (section 4), and the moves, their sizes and the valleys between them (sections 7 and 8). It is
expressed on ergostat's own primitives (section 9), stays cheap on a long record (section 11), and is built in stages,
each measured on the bench (section 12).

**What the bench says today** (README *Dynamics*, held-out seeds): stage 2 on modelling's materializations finds every stock
and flow of an object's states when the materialization is found (precision 1.0, conservation residual 0.00 to 0.03), but
no quantity stock (units on hand: a sum of `qty` fields), no loop, no cascade (depth 0 of 2), and it predicts worse than
persistence one bin ahead (skill -0.26 to 0.15). Given the true materializations it is no better at prediction (-0.40 to
0.18). The missing piece is not the materializations. It is the coupling between them: service runs as idle agents allow,
launches as the scaler decides, purchases as the review decides. Those couplings are the loops.

## 2. One current system, changed one move at a time

The search never proposes whole candidate systems to choose between, except in one place (challengers, section 8).

- **There is always exactly one current system**: the materializations, stocks, flows, loops and cascades the model has now,
  declared or inferred.
- **A candidate is the current system plus a change**, or a small set of changes made together (a compound move).
- **The feedback is the whole system's held-out score** with the change against without it. The proposal is local; the
  judgement is global. A split that makes the materializations worse is still taken when the system as a whole predicts the
  record better with it.
- **Each change re-scores only its dependency cone**: a materialization, then the stocks counted from it, then the flows
  touching those stocks, then the loops sensing or acting on them, then their cascade. Everything outside the cone keeps
  the score it had. Since the score is a sum of per-part terms (section 3), the system's new score is the old one minus
  the cone's old terms plus its new terms.

**A worked example** (illustrative numbers, in bits over the held-out windows; fewer is better). On `autoscale`, suppose
modelling first finds one materialization keyed by the instance id, which takes the instance events and also the jobs'
`started` and `finished` events (they carry the instance). The move: split the jobs' events into a materialization of their
own, keyed by the job id (the events stay about their instance too: membership in both, section 5).

| layer | what changes | bits |
|---|---|---:|
| materializations | one more materialization and its key to state (prior); the job events coded by job, the submitted events now explained | +140 |
| stocks | two new stocks to state: queued jobs, running jobs | +30 |
| flows | arrivals, start and finish coded as counts given the stocks; the jobs' conservation closes (queued + running only change by them); the arrivals' cloud is one flow, measured | -410 |
| loops | the scaler: its decisions coded from the queued jobs' error, lag 5 minutes, sign + | -380 |
| cascades | the group's launches coded from the desired count the scaler set | -220 |
| **the system** | | **-840** |

On materializations alone the split costs 140 bits and would be refused. Judged as a system it saves 840 and is taken.

## 3. One score across the layers

**The proposal: one code of the raw events, in bits, held out (prequential), plus the bits to state the structure.**
Fewer is better. This is minimum description length (MDL) with a prequential likelihood: every window is coded with
what was fitted before it, so the likelihood is held-out prediction by construction, and the prior (the structure's
description) is what each part costs to say. Each layer earns its place only by making the record cheaper to code by
more than it costs to state.

What each layer codes, always of the same raw events:

| layer | codes | from | exists today |
|---|---|---|---|
| materializations | which object an event is about, its kind given the object's state, its values given the object | `projinfer/score.judge` (one prequential code of every event, the blunt invariants, held-out prediction on fresh objects) | yes |
| stocks | nothing on their own: a stock is a count (or a sum of a field) over a materialization's objects in a state, a function of the events. It is stated (prior bits) and earns only through the flows and loops that use it | the count is `projflows`, the measured stock | the counts, yes |
| flows | how many events of each flow's kind fall in each bin (a count, coded by its law given the stocks before the bin); the stock's change then follows by conservation, and what does not is the residual, coded as a cloud flow of its own at its own cost | `lsqdynamics` (laws by least squares), `leastsq.Normal` (sums), `discovery.py` (kalman_lna: flows between stocks, hidden stocks, drivers, limits) | per materialization, yes; across materializations, no |
| loops | each decision of a controller (a valve's events, or a decision event's value) given the sensor's error, a lag and a sign | `blockmodels.py` (identified block models), `identify.py` (is the record informative enough), `closedloop.py` | for declared blocks, yes; inferred, no |
| cascades | the inner loop's setpoint (a field of the outer decisions) given the outer loop's error | | no |
| readings | a gauge's value given the stock it reads | `fit.py` (the replay's error) | yes |

The materialization layer already codes an event's timing by the time since its object's last event. Where a flow's law
codes the counts per bin, that timing code is replaced by the count code for the flow's kind of event, so no event's
time is coded twice.

**Why this and not separate scores per layer.** The owner's list says each layer is judged by the next one up. A
single code of the same events makes that literal: a materialization that can serve as several stocks is better because the
flows between those stocks shrink the code; a stock with flows is better because conservation makes its change free; a
loop on good stocks is better because the decisions become predictable. Weighting separate scores would need weights
nobody can defend; bits add.

**Why not something else.** Held-out skill against persistence (the bench's `skill`) is what an owner reads, and the
bench reports it, but it is not additive over parts and is undefined for a stock that never moves (section 6). BIC is
the same idea with a cruder price per parameter; the prequential code prices a parameter by what it actually costs
to learn, and `projinfer` already scores in it. A likelihood from a Kalman filter (kalman_lna) is one way to compute the
flows' code on continuous readings and fits inside this one.

**How it avoids circular reward.** A layer could invent structure that only explains itself: a stock defined so that it
is easy to predict, a loop whose "decisions" are its own sensor delayed. Three rules close that off:

1. **The data are fixed.** Every layer codes the same raw events. No layer can add an observation stream of its own
   making: a stock is a function of the events, so defining one adds no data to predict, only bits to state it.
2. **Each event is coded once**, at the layer that explains it best, never by two layers. A loop's decisions are events
   (the valve's events, or the decision events); they are coded by the loop or by their flow's law, not both.
3. **A loop's decisions must be events a valve made** (a flow's kind of event, or a decision event that names a
   setting), and its sensor must be a stock read before them (the lag at least one bin). A series that only echoes its
   sensor later (the `workqueue` decoy, dashboard views following the queue 30 minutes late, r 0.72) is not a
   decision and cannot be one: nothing flows from it.

**Survivorship as a prior.** Systems that persist are regulated, so a closed loop is likelier before any data than the
same parts open. In the prior, a stock and flow that close a loop are stated with a discount (their description bits
less `b_loop`), and a loop nested in a cascade with a further `b_cascade`. Open structure (a stock with no loop, a cloud
flow) is kept and scored at full price: worth less than closed loops, never removed for being open. Two more signs of
regulation steer where the search looks first, without scoring: a stock that stays bounded while its inflow is
disturbed (the queue through a surge), and decision events whose values move with a stock's distance from a constant.
`b_loop` and `b_cascade` are tuned on the bench's tuning suite only.

**Two terms beyond prediction** (section 6): dormant structure is exempt from removal, and the extreme-conditions tests
(`extremes.py`) are part of the score, each failure charged a fixed number of bits.

## 4. Keys are the core

The one thing ergostat asks of the owner's events is that they carry the keys that name their objects. So most of the
search is exploring and organising the **key space**, composite keys above all.

- **A key (a set of fields, on the kinds of event it is read from) is the key of at most one materialization.** Two
  exceptions: during a replacement (old and new side by side in shadow, section 8), and a split the key space justifies
  (the same value naming two kinds of object, each with its own kinds of event: a CI run and the rollout named by its
  number, `shared` in the bench).
- **A materialization is never split because it is large.** Whether two groups of events are one kind of object is decided
  by their keys (which events share key values, the inclusion dependencies `joins.py` finds), never by how many events
  there are or by an attribute that tells them apart.
- **Key moves** are the core moves: re-key a materialization (a field set for another), extend a key (one field to two: a
  ticket's number restarts in each org), shrink one, take a key from inside text (templates), join two materializations whose
  keys' values are contained one in the other.

**What modelling2's drafting does today** (read, not changed: projinfer is another agent's now):

- Stage 1 (`infer.split_classes`) splits a family of events (a source and a type) into classes by a low-cardinality
  field that explains which fields the events have (their shape). Its `min_part` (5 events a value) is a floor on a
  class's size, not a split by size.
- Drafting (`draft._conditions`) drops from a kind's condition any discriminator that is an attribute of the object (a
  ticket's priority), and `draft.py` line 333 then skips a kind whose remaining condition is one already drafted ("split
  only by an attribute"): it refuses to split a materialization by an attribute. The variant `main` ("its largest class
  alone") is one of the alternatives of one candidate, chosen between by the score, not a split.
- I found no split of a materialization by its size. One place to look at again under the rule: `prototypes.classer` (the
  knn, lvq and nearest-centroid templates) splits a family "by the field whose values tell its kinds apart best"
  (`AGREE` 0.8, `MIN_PART` 5). The kinds come from the events' shapes, but the field it splits by may be an attribute.
- The rule "one key, one materialization" is not enforced as a rule anywhere I found: two candidates keyed by the same field
  set can both be drafted when `joins.py` finds no inclusion between their classes. The judge picks between
  alternatives, but nothing refuses the pair.

## 5. Membership

An event may belong to several materializations (infer.py step 3 already makes one: an assignment is about its order, its
courier and its vehicle). The goal is that **every event is in at least one materialization**. An unexplained event
(`unexplained.why`: taken by none, or read but with no kind or no key) is the floor to get off, not a push toward one
materialization an event. The score never charges an event for being in several materializations: each materialization codes what it
explains of the event (its object, its state change), and the raw cost of an event is paid only when no materialization
explains it.

## 6. Good structure, layer by layer: measurable tests

Each heuristic is a test the search runs on a change's cone; most are already in ergostat.

| layer | test | measured by | exists |
|---|---|---|---|
| materialization | codes its events shorter than raw, held out; no blunt invariant broken (born mid-life, reborn, moves out of a finished state, an attribute changing) | `projinfer/score.judge` | yes |
| materialization | its key is the key of no other materialization (section 4) | a check over the candidates' keys | no |
| materialization | used by stocks: how many of its states are stocks with flows | the cone | no |
| stock | counts a materialization's objects in a state (or sums a field of them) | its definition | yes |
| stock | has an inflow and an outflow (one fed and never drained is a sink: the cloud) | the structure | partly (`craft`: `no-equation`) |
| stock | changes only by its flows: the conservation residual near 0 | `lsqdynamics.balance` (R², residual share), the bench's `conserv` | yes |
| flow | its law predicts its counts better than its mean, held out | `lsqdynamics.held_out`, `verify.py` | yes |
| flow | the cloud share: what the stock's flows leave unexplained, a cost, shown as a cloud flow, never dropped (invariant 7) | `balance`, `discovery.balances` (hidden stocks) | yes |
| loop | the action follows the error: a consistent sign and lag, on held-out time | an identified block model (`blockmodels.py`), `identify.py` (is the record informative) | for declared blocks |
| loop | rests on good stocks: its sensor passes the stock tests above | the cone | no |
| loop | not a decoy: its decisions are a valve's events, its sensor read before them | section 3, rule 3; the bench's `decoy` | no |
| loop | hysteresis, anti-windup and a stall held where the record shows them | `craft` notes (`onoff-no-hysteresis`, `process-not-identified`), CONTROL-PATTERNS | for declared blocks |
| cascade | the outer decisions predict the inner setpoint, held out | | no |
| cascade | the nesting holds out of sample: the inner loop's gain from its error, with the setpoint as the outer sets it, no worse than with it held | `closedloop.py` (the model run ahead with its loops) | partly |
| any | it behaves under extremes (section 6.1) | `extremes.py` | yes |
| any | parts drawn alike are one part | `craft` (`materializations-alike`), `scorecard.py` | yes |
| any | which loops drive behaviour, and when | `dominance.py` (Loops That Matter) | yes |

`scorecard.py` (a change set judged as a whole: findings, chain pieces, coherence, craft, fit) is the place these
come together for a change; the joint score is its fit term made to cover every layer.

### 6.1 Dormant stocks

The owner has stocks that sit at 0 for long stretches: backlogs that build only when a valve fails. Held-out prediction
gives them no credit (there is nothing to predict while they are 0), and MDL would charge them their description and
remove them. They must be kept.

- **Dormant structure is exempt from removal moves.** `exercised.py` already says it: a part the record has not
  exercised is never proposed for removal; it carries a `not-exercised` finding with the span it covers, and the finding
  clears when it moves. The search carries that rule: a removal move is never proposed for a part with that finding, and
  a part's score is not charged its description while it is unexercised (it is neither credited nor charged).
- **The extreme-conditions tests are part of the score.** `extremes.py` runs the closed-loop projection under one
  condition held (a valve failed, an input at 0 or at many times its rate) and finds what cannot happen in the world: a
  stock below empty, an outflow from nothing, a stock rising with nothing coming in. Each failure is charged a fixed
  number of bits. A model without the dormant backlog, with the downstream valve failed, has work vanish or a stock go
  negative; the model with it piles the work up. So the backlog earns its place by behaving right under the failure it
  exists for.

## 7. The search

**Moves at three sizes**, all judged on the whole system's held-out score:

1. **Part edits**: split, merge or re-key a materialization; extend or shrink a key; add or remove a stock (a state of a
   materialization, a sum of a field); add, remove or re-end a flow; refit a law's form (first order, a limit, order 2).
2. **Whole-loop moves**: add a loop (sensor, actuator, sign, lag, law), replace one, remove one.
3. **Structure moves**: nest two loops as a cascade (the outer's decisions as the inner's setpoint), un-nest them.

**Loops are named, first-class objects**: each an item, with its page and history like any object the owner cares
about, referencing shared parts (a stock may be in two loops; a cascade's middle loop is both an inner and an outer).
Removing a loop removes only the parts no other loop and no owner's part uses.

**Deletion is a move like any other**, through the same change pipeline (`changepipe.py`): its cost is the highest
(`COSTS["delete"]` 5); the dry run refuses a dangling reference before a byte is written; a deletion that regresses is
reverted by policy. **The owner's declared structure is never deleted by the search**: the proposal goes to the Inbox.
Only inferred structure (stamped `# inferred:`) is removed by policy (invariant 11).

**Replacement** ("loop B supersedes A") is one compound move, judged as the system with B instead of A. Each half alone
sits in a valley (remove A: worse; add B beside A: B's decisions are already coded by A). After it is accepted, A is
kept in shadow for a few windows, then removed; it comes back if B regresses. The history records the supersession, as
modelling2's retired-for-real records a superseded materialization today.

**Every move goes through the change pipeline as built** (`changepipe.py`, SPEC §12e3): tried by the judge (a
materialization change simulated on the record after it, `projsim.py`; stocks and flows replayed against persistence) → in
shadow for `shadow-windows` windows (3; additive changes 0) → the whole-model dry run (`dryrun.py`) → ready, written
within the churn budget → verified or regressed after `verify-windows` (3) → reverted. What the joint search adds is the
**score each step uses**: the cone's bits with and without the change, in place of each step's own measure.

**Valleys**: two changes that only pay off together (a split, then the flow between the two halves). Three ways over:

- **Compound moves** from proposers that know such pairs: split + flow, add stock + its inflow and outflow, add loop +
  its sensor stock, re-key + the flows that depended on the old key.
- **Tolerance held in shadow**: a change slightly worse is kept in shadow (never written) for a few windows, as
  annealing accepts a worse state at a temperature; the temperature cools while nothing better follows.
- **Shadow branches**: a change is accepted into a shadow branch, its follow-ups are tried on the branch, and the branch
  is accepted (written in steps) or dropped as a whole (section 8).

**Population methods** (genetic, evolution strategies, cross-entropy) hold several candidates at once. Each is stored
as a **change set against the current system**, never as a full copy; crossover is the union of two compatible change
sets; each is scored by its cone.

### 7.1 The 22 strategy families as proposers

Today each `modelling_*` template wraps modelling2 and tunes its knobs (thresholds, orders, what to validate first).
Here they become what proposes and schedules moves, all feeding one search and one score:

| family | role in the joint search |
|---|---|
| annealing | the tolerance in shadow: a temperature for accepting a worse change into a shadow branch, reheated on new data |
| oneplusone, evolution_strategies | the size of moves (how many parts a compound move changes, how far a law's parameter moves), stepped by the 1/5 rule |
| genetic | a population of change sets; crossover by union; its diversity held by a loop |
| crossentropy | a distribution over move types and targets, moved toward the moves that paid |
| halving | successive halving over candidate changes: all scored on a short span, the best half on a longer one, and so on (section 10) |
| active | scoring spent where the sign of a change's bits is least sure |
| kalman | each candidate's bits as an estimate with its variance, decided once the variance is small |
| least_squares | the flows' laws (stage 2) and a cheap surrogate of the judge's verdict, to screen moves before the judge |
| spsa, kiefer_wolfowitz, gradient, adaptive_gain | continuous parameters: a law's gains, a loop's lag and deadband, `b_loop` (as `param.X`) |
| knn, nearest_centroid, lvq, lda, naive_bayes, perceptron, passive_aggressive | classifiers that propose: which kinds of event are one kind of object, which field is a key, which (series, events) pair looks like a sensor and a valve (lagged sign, lead) |
| random_forest, adaboost | ensembles: the proposers' votes combined into one ranking of moves to try |

## 8. How large a change can be

**Explore big, write small.** What the search explores in shadow has no size limit and no churn cost; what it writes is
capped. Today's pipeline caps only writes (checked in `ergostat/numbers/changepipe.py`): `COSTS` additive 1, modify 2,
split, merge and re-key 3, delete 5; `DEFAULTS` churn 20 points a day, `shadow-windows` 3 (each the judge's hold-out,
ten minutes by default), `shadow-additive` 0, `verify-windows` 3.

**The wide valleys** a one-change search cannot cross, however it is tuned:

- **What the model is about**: organised around tickets vs around customers. Every stock, flow and loop hangs off the
  root materializations; changing the root changes all of them.
- **Re-keying a root materialization under a cascade**: the materialization's stocks are the cascade's sensors; re-keyed, every
  dependent must move in the same step or the dry run refuses it.
- **Time scale or level**: per event vs daily, per team vs per service. A stock at one level has no flows to a stock at
  another until both levels are in the model.
- **Dual descriptions**: which thing is the stock and which the flow (a backlog of requests, or a rate of requests and
  a latency). Each description is a local optimum.

**The remedies:**

- **Shadow branches.** A large restructuring is built over many unwritten steps in shadow, at no churn cost. The steps
  in between are scored (to see the way), never required to be good. The branch as a whole is judged against the
  current system.
- **Occasional challenger models.** Built from scratch with a different root choice (another root materialization, another
  level), run in shadow beside the current model on the same events, and compared whole. The `champion:` goal type is
  the primitive: a challenger replaces the champion only when both were scored on the same data and it scored better.
  This is the one place whole candidate systems belong.
- **Staged migration of a winner.** A challenger that wins is not written in one go. Its new structure is added beside
  the old, the dependents moved over one by one, then the old parts retired: each step a valid model through the dry
  run, spread over days by the churn budget.
- **Churn as a budget, not a wall.** A migration proven in shadow (its branch better than the current system over at
  least `verify-windows` windows on held-out time, and over two spans chosen apart, section 10) may get a larger budget
  than ordinary moves: the budget is the setting of an `adapt:` loop whose measure is the verified share of written
  changes. While written changes verify, the budget rises toward a ceiling the owner sets; a regression halves it.
  The owner's own ceiling is never exceeded, and a migration that touches declared structure goes to the Inbox.

## 9. Expressed on ergostat's primitives

The search is a control system like any other in ergostat, drawn on its diagrams:

- **The joint score is a goal**: `model-bits` held at a minimum, its measure the system's bits a window.
- **`champion:`** (goal type) holds the current system against challengers on the same data (section 8).
- **`anneal:`** holds the shadow tolerance's temperature, cooled per step, reheated on new data.
- **`adapt:`** steps the size of moves (the 1/5 rule) and the churn budget (section 8).
- **`drift:`** reopens a met search goal only on a sustained shift of its measure (CUSUM): the search rests while the
  record says nothing new.
- **`stall: {by, within}`** says a search whose bits have not improved in N runs is stuck, and where; that switches the
  proposer family (section 7.1).
- **`fresh: true`** makes verification wait for a reading newer than the change (no verdict on stale windows).
- **`until:`** gives a shadow branch hysteresis: kept until its bits are better by a margin, not on the first window.
- **`param.X`** exposes each inferred law's gains, lags and deadbands to the stochastic-approximation families.
- **CONTROL-PATTERNS.md**: the search is a cascade (the score's goal sets the inner loops' settings), with anti-windup
  and stall supervision; an inferred loop is drawn with the same patterns (hysteresis, a fresh reading, gain
  scheduling) when the record shows them.

**Invariant 11**: everything the search writes is stamped `# inferred:` with its evidence (the bits it saved, the span,
the run), and loops, stocks and flows it found are drawn as inferred. **Invariant 7**: the conservation residual is a
cloud flow of its own, measured and shown, never dropped; an event no materialization explains stays in `unexplained`; a
disturbance (an arrival nobody controls) is a measured input, never predicted away.

## 10. Re-evaluation over a chosen span

Any heuristic of section 6 should run over any chosen span of the record: the last week, busy days only, the hours the
queue was over 20.

**What exists.** Everything takes one contiguous span: `judge.compare(p, spec, after, since, until)` replays two models
over a span, `judge.windows(since, until)` cuts it into windows, `judge.slices(ev, spans)` cuts an evaluation into
spans; `projsim.simulate(..., since, until, most)` folds the newest `most` events before `until` through two sets of
materializations; `verify._nmse(p, spec, since, until)` is the forecast error over a span; `fit.history(p, since)` the fits
since.

**What is missing.**

- **Spans that are not one stretch**: a span set as a query (`every: day, where: max(stock.queued) > 20`), made with the
  model query language and returning `(since, until)` pairs.
- **One interface**: a heuristic is `h(model, spans) -> {value, n, evidence}`, and runs over any span set, so the
  search and the owner use the same tests over the same spans.
- **Results as objects**: each evaluation an event (`ergostat.evaluation.done`: the heuristic, the span set, the value),
  folded into a materialization, so an evaluation has a page and a history and is queryable on the Query page, never a log line.
- **The warm-up**: a prequential code over a span needs what was fitted before the span; each part keeps its sufficient
  statistics at window boundaries (section 11), so any span starts from the boundary before it.

## 11. Cost

The owner's ergostats already slow down after 10 hours; cost that grows with the record is a bug, here as anywhere.

- **Bounded windows.** Everything is scored on the newest windows (`projsim.EVENTS` 20,000 events; a grid of at most a
  few thousand bins), never the whole record.
- **Sufficient statistics.** Each law's fit is normal equations kept as sums (`leastsq.Normal`), each prequential code a
  table of counts; both are updated per bin in constant time and saved at window boundaries, so a change re-scores from
  the boundary before its span, not from the start.
- **The cone only.** A move re-scores the parts that depend on it (section 2); a typical move touches one materialization and
  a handful of stocks, flows and loops.
- **Cheap first.** Successive halving (section 7.1) scores many candidates on a short span and few on long ones; the
  least-squares surrogate screens moves before the judge.
- **Shadow is the sample.** Shadow branches and challengers fold the sample modelling already keeps (`store.py`: a
  bounded reservoir), not the live record.
- **Measured.** The bench's `us/ev` at `small`, `medium` and `large` (5k, 50k, 200k events a case) must be flat; a rise
  with the record is a failed stage.

## 12. Staged plan

Each stage is measured on the bench (`compare.py --suites dyn-tuning`; the held-out suite once, at the end of a stage),
beside the existing materialization suites, which must not get worse.

| stage | what | measured by | to beat |
|---|---|---|---|
| 0 (built) | the ground truth and scorer | `dynbench.py selfcheck`: all 1.0 | |
| 1 | **the layered baseline**: modelling2's materializations → stocks of states **and of quantities** (sums of a field) → flows with laws over **any** stocks (not only their own materialization's) → loops found from decision events and valve flows against lagged stock errors → cascades from a decision field predicted by an outer error | stocks R, flows R, loops R, depth, skill 1 | today's: stocks R 0.40 to 1.0, loops R 0, depth 0, skill 1 -0.26 to 0.15 |
| 2 | **the joint score**, computed for the stage-1 output, no search: its bits must order the oracle < the baseline < the baseline with a decoy loop added < the baseline with a stock removed | the ordering, on every dataset | |
| 3 | **the joint search**, one change at a time through the change pipeline, scored by the joint score | as stage 1, plus `decoy` 0 and conservation | stage 1 |
| 4 | compound moves, shadow branches, challengers (`champion:`), population methods | as stage 3, plus the wide-valley cases | stage 3 |

The bench needed more before stage 3, and has it now (README *Dynamics*): a case where the root choice is wrong at first
(`accounts`, a wide valley); a dormant backlog that fills only when a valve fails (`fulfil`, its `dormant` column); a
limit (`farm`, a pool held full); sensor lag beyond a bin (`lagged`); three seeds a case in each suite.

## 13. The owner's decisions (2026-12-03)

The open questions this section held, decided by the owner on 2026-12-03:

1. **Bits are the one score.** One code of the raw events, in bits (held-out code length plus structure), judges every
   layer. The value of acting on a loop (that it can be acted on) is shown, not scored.
2. **The survivorship prior** (`b_loop`) is tuned on the bench's tuning suite, with a per-system override.
3. **One key, one materialization.** The same field set may serve different kinds of event: a CI run and the rollout named
   by its number are two materializations, and that is allowed.
4. **Churn for migrations.** A migration proven in shadow gets a larger churn budget automatically, with a notice and
   an automatic undo, not an Inbox question.
5. **Challengers.** A challenger model is built on a stall, at most weekly.
6. **Quantity stocks.** A stock may be a sum of a field (units in minus out), not only a count of objects in a state.
7. **Loops on readings.** A loop's sensor may be a reading series, provided the reading tracks a stock.

The owner's rules beside them: keys are the core; a key is the key of at most one materialization; a materialization is never
split for size; an event may be in several materializations (at least one); dormant stocks are kept (never removed for not
varying, `ergostat/numbers/exercised.py`) and judged by the extreme-conditions tests.

## 14. Stage 1, built: the layered baseline (2026-12-03)

`ergostat/numbers/dyninfer` (standard library only) infers, one layer on the one below, from modelling2's materializations
and the event record: stocks, flows, loops, cascades, each flow's law and a predictor, and the joint score in bits. The
bench runs it as `methods_dynamics.py` (`compare.py --methods methods_dynamics:run`), and given the answer key's
materializations as `dynbench.py`'s `dyninfer-true` row. Everything it infers is marked `inferred: True` with its evidence.

**What each layer does** (each module's docstring has the rules):

- **Stocks** (`structure.py`): a materialization's states its objects leave (counts); a state no object leaves is the cloud;
  a state its objects pass through in under a minute is no stock (a request served in a second: its flows run cloud to
  cloud); **quantities** (decision 6): a gauge's change explained by signed sums of other events' fields (units
  received in, shipped and adjusted out, each weight rounded to +1 or -1, a drift of two units a day kept when it
  takes a fifth off the level's error), or a numeric attribute carried by a materialization's objects whose units pass into
  such a stock (units on open purchases, received into on hand: one flow between them); a gauge that is a sum of the
  other stocks (the reorder review's inventory position) is an auxiliary, not a stock; **dormant** (decision and rule:
  kept): at 0 nine tenths of the training time, filled three times at most.
- **Flows**: each transition and each quantity term, clouds explicit; the stocks conserve by construction; what a
  gauge says beyond its flows is its residual, measured.
- **Readings** (decision 7): every number of a family no materialization takes is a series; one that tracks a stock (r 0.95,
  slope near 1, at the delay that fits: a gauge delivered 30 minutes late) is that stock's reading.
- **Loops** (`loops.py`): a controller is a family its valves follow within 10 seconds (half their events, five times
  chance); its period the longest its records keep one phase of. Its decisions (valve counts, their net, the numbers
  its records carry that are neither readings nor constants nor handed to it) are fitted against every stock at lags
  from -1 minute (a record stamped before what it saw) to 4 hours, out of sample both ways round, on all decisions,
  those not capped by the valve's source, and those where it acted. A stock its own valves fill that follows the
  decisions is never the sensor; what its own records read is preferred; an integral controller's level is fitted as
  its change. The loop's lag is half the period, the sensor's lag and the valve's actuation delay (the time its
  objects spend in states they always leave one way). **Cascades**: a value one controller's records carry that
  another's set, equal and later (the desired count, the reorder target), makes the setter the outer loop; the outer
  never senses what its inner loop moves or holds.
- **Laws and prediction** (`laws.py`): each flow's law by forward selection (its source's level, any stock's level,
  its own last count and mean, its time-of-day profile, a loop's sensor at its lag), fitted on the training steps
  only; the stocks run forward with outflows capped by what is there; the forecast's weight against persistence
  calibrated per stock and step ahead on each half of the newest training steps, the smaller kept, 0 unless it beats
  persistence in both.
- **Bits** (`bits.py`, decision 1): flows coded by their laws (Poisson for counts, Gaussian for quantities), families no
  flow counts by their training rate, readings around the stock they track or by persistence, the conservation
  residual as a cloud flow; structure in prior bits less `b_loop` a loop and `b_cascade` a cascade (decision 2: a
  default, overridable per system by `infer(..., b_loop=...)`); the extreme-conditions failures of the laws (nothing
  coming in, each valve failed) at 32 bits each. Dormant stocks are not charged.

**Cost**: linear in the events read, with bounded state (the laws fit at most 4,000 steps, the score 1,500):
`dyninfer.infer` alone on the bench's generator at 5k, 20k and 50k events is 20, 21 and 21 µs an event on `farm`,
128, 132 and 128 on `workqueue`, 129, 158 and 119 on `inventory` (this Mac, other sessions running). A quadratic step
(the bits' reading resolution read once a value) was found by that measurement and removed.

**Measured** (README *Dynamics*, *Stage 1*; held-out seeds, 84 runs, names and blind scored alike): against stage 2's
baseline row, loops are found where the materializations hold their valves (`farm` 1.00, `autoscale` 0.92 with 10 of 12
cascades; given the true materializations every case's loops, `lagged`'s at its true lag), no decoy is ever used, quantity
stocks are found (`inventory` stocks R 0.83, 1.00 on the time split, where stage 2 reached 0.67 at best), conservation
stays exact, the dormant backlog is kept 12 of 12, and the forecast beats persistence six bins ahead on five of seven
cases (0.09 to 0.27) where stage 2 was below it on five.

**What a layered approach cannot do, with the numbers that say so** (the evidence for stages 3 and 4):

- **The wrong root** (`accounts`): on modelling2's materializations every layer above has nothing to stand on: stocks R 0.00,
  flows R 0.00, loops R 0.00, skill 0.00 on all 12 held-out runs; given the customers' materialization the same code finds
  stocks, flows and loop at 1.00. No edit above the materializations makes a customer out of a request; only a re-key the
  joint search scores by what it enables (customers' stocks, their flows, the onboarding loop) gets there.
- **Materializations fixed before their stocks are judged** (`workqueue`, `lagged`): modelling2 drops the agents and workers
  on the time split (12 and 30 objects: too few for its key search), so the loops that act on them are lost (loops R
  0.00 and 0.33, against 1.00 given the true materializations). The controller's records are there, and its decisions
  follow the queue (R² 0.65 to 0.98 out of sample), but with no materialization for what its valves move, nothing above can
  name what it acts on. A search scored on the whole system would find that a materialization of those few objects pays.
- **A loop seen in one regime** (`fulfil`'s retry): its decisions follow the held backlog only once the carrier is back;
  a fit of decisions on stock levels sees the backlog full while the controller does nothing (the outage) and finds no
  loop (loops R 0.50 on every run). It needs the failure as a state of the model (a valve out of action), which is a
  structure move, not a fit.
- **Few decisions** (`inventory`'s daily plan): about 12 decisions in the training record; found on some seeds only
  (cascades 0 of 12 on the held-out seeds, 4 of 12 on tuning). The survivorship prior (`b_loop`) is the joint score's
  answer to a loop seen a little; stage 1 accepts loops by out-of-sample fit alone.
- **Prediction across a regime change** (`inventory` one bin ahead, -0.12): laws fitted on 12 days with a promotion in
  them overreach after it; the calibration against persistence keeps that small but cannot remove it.

**The bits score, as built, does not yet order the structures** stage 2 asks for: on `workqueue-101` (true materializations)
removing an agents' stock lowered the bits (12,217 to 12,158), and removing the loops raised them by their prior alone
(the valves' laws never kept the loop's sensor as a feature at the grid's step). The readings layer is most of the code
(8,323 of 12,217 bits, decoys and every family's noise numbers in it). Stage 2's work is there: a stock must earn bits
through the laws that use it, and a loop through its valves' code at the controller's period.

**Drafting into the model: left for stage 3.** What exists: `lsqdynamics.proposal` already turns one materialization's
count stocks and flows into a structure change (stocks sensed `{materialization, state}`, flows `{materialization, entering}`,
outflows' laws as equations) submitted through `improve.submit` to the judge and the change pipeline; a flow's `sum:`
sensor (`spec/items.summed`) sums an item field over moves, which is what a carried quantity's flows need. What is
missing, exactly:

1. A modelling template, or a stage of one, that runs dyninfer on the project's bounded sample (projinfer's store) with
   the written materializations and submits its proposals; none runs it today, and adding one is the owner's decision.
2. Laws beyond `c + k·stock`: an inflow's time-of-day profile, a flow's own recent count and a loop's sensor at a lag
   have no equation form in the model; drafted, a law would lose them.
3. A gauge-read quantity stock's flows are sums of fields of events no materialization takes (stock adjustments, shipped
   quantities by event); no sensor sums a field of raw events of a family.
4. Loops of the owner's world: the model has no part for a controller ergostat observes but does not run. A valve
   flow's `driven-by: [-stock.X]` with `inferred:` (`structural.driven_text`) says the sign but not the lag, the
   period, the setpoint or which valves act together; section 7's named, first-class loops (items with a page and a
   history) do not exist, nor a setpoint set by another loop (the cascade).
5. A judge of a loop: the judge replays stocks and flows against persistence; nothing judges a loop's decisions (the
   bits' valve code would, once stage 2 makes it order).

## 15. Stage 2, built: the joint score, with no search (2026-12-03)

The score of section 3 now ranks the true structure above the known wrong ones on held-out time. It is
`ergostat/numbers/dyninfer/bits.py` (its docstring has every rule), measured by a trap test
(research/materialization-inference/bench/`dyntraps.py`, README *Dynamics*, *Stage 2*) as `score.judge`'s trap test was
measured for the materializations (64 of 184 traps scored better than the truth before it, 0 after).

**The trap test.** On each of the 21 datasets of a dynamics suite, the true structure is the answer key's materializations,
dyninfer's stocks and flows of them, and the answer key's loops and cascades mapped onto those by their series (names
never compared), each flow's drivers chosen and each loop's actions oriented on the training record. Each trap is
that structure with one known mistake (15 kinds, 528 trials a suite), scored on the time split's held-out time. A trap
*wins* when it scores at least as well as the truth. The stage-1 score (frozen in `dynbits1.py`) and the joint score
run on the same structures:

| trap | trials | stage 1 tuning | joint tuning | stage 1 held-out | joint held-out | joint margin, held-out (median bits) |
|---|---:|---:|---:|---:|---:|---:|
| remove a stock | 84 | 37 | 3 | 34 | 4 | +118 |
| remove a flow | 135 | 28 | 2 | 25 | 1 | +280 |
| remove a loop | 27 | 0 | 0 | 0 | 1 | +155 |
| add a decoy loop | 27 | 27 | 0 | 27 | 0 | +12 |
| flip a loop's sign | 27 | 27 | 0 | 27 | 0 | +101 |
| wrong lag | 27 | 25 | 4 | 23 | 2 | +73 |
| merge two stocks | 51 | 15 | 2 | 12 | 5 | +118 |
| split a stock | 78 | 3 | 2 | 1 | 2 | +47 |
| drop a cascade | 6 | 0 | 0 | 0 | 0 | +270 |
| remove a dormant stock | 3 | 3 | 0 | 3 | 0 | +73 |
| the wrong root | 3 | 3 | 0 | 3 | 0 | +226 |
| a materialization re-keyed | 18 | 3 | 0 | 3 | 0 | +86,827 |
| split by size | 21 | 0 | 0 | 0 | 1 | +343 |
| per object | 12 | 0 | 0 | 0 | 0 | +1,279 |
| wrong time scale | 9 | 9 | 5 | 9 | 3 | +2 |
| **all** | 528 | 180 | **18** | 167 | **19** | |

Tuned on `dyn-tuning`, run on `dyn-heldout` once at the end. *Per object* (the owner's, 2026-12-03: a pool's
aggregate count rewritten as one 0-or-1 stock per object, its flows and loops per object, a discrete-event model) and
*wrong time scale* (a trickle input read over one bin instead of four) were added on the owner's request. The dormant
backlog is the counter-case and holds: removing it loses on every seed (+51 to +78 bits), by the extreme-conditions
term, where the stage-1 score preferred its removal on every seed. A per-object stock is 0 or 1 and its flows a single
object's moves: the family's events are expected as well by the aggregate, so the per-object model pays for its many
states and laws and gains nothing (+976 and +1,279 median).

**What changed in the score, and why** (each fix found by a trap that won, and kept only where it is a rule of the code,
not a weight):

1. **Each event's bin is coded once, by its family.** Stage 1 coded each flow's counts per bin and the family's other
   events beside them, so a flow paid for which of its family's events were its own (information the materialization layer
   already codes), and removing a flow saved those bits (remove a flow won on 28). Now a family's count per bin is one
   Poisson of what its flows' laws and its own cloud flow expect. What its counted events do (the state each moves its
   object into) is coded by the flows' shares of that expectation in place of their training shares (what the
   materialization layer's frequency code pays for the same split). Flows into one state are one category: which of them it
   was says which object, not what the event did. A quantity flow's units are values the materialization layer codes: its
   law is fitted (for the extremes) and codes nothing.
2. **A law's terms are the structure's, never chosen by the score.** An input from outside: its recent amount over its
   window (its time scale) and its time of day, and no drivers (a disturbance is measured, driven by no stock). An
   outflow: the level of what it drains (a valve's is its controller's instead), the drivers the structure names, and
   its loop's error, held to the loop's sign and the valve's direction. What an outflow expects is never more than its
   stock held and took in. Stage 1 chose every law's terms by validation inside the score, so its bits moved with the
   choice's noise more than with the structure (removing a stock lowered them).
3. **Readings are coded given what they track** (a stock at its delay, the sum of two: a gauge of agents working, on and
   called; a gauge of a sum of stocks), with persistence as the floor for every series. A decoy costs the same in every
   structure, so the readings no longer swamp the comparison (stage 1: 8,323 of 12,217 bits).
4. **Loops are coded where they act.** A loop's decisions (the numbers its controller logs that its error moves, on the
   decisions not capped by what its valves' sources held) and its valves' counts are coded given its error: its sensor
   at its lag, or the gauge of a sum its controller logs (the reorder review's position: owner's decision 7), less a
   constant or the value an outer loop hands it. Each action's weight is held to the loop's sign and its orientation
   (structure: the valve that brings objects in leads, one that drains what another fills goes against it), so a loop
   flipped explains nothing. A cascade's handed value is coded by the outer loop's.
5. **The survivorship prior is for regulation.** `b_loop` discounts a loop whose action comes back to its sensor with the
   sign that pushes it back (`polarity`: along the flows and the drivers' fitted signs; an outer loop through its inner
   loops' valves), `b_cascade` a regulating loop whose outer loop regulates too. A flipped loop reinforces; a decoy's
   sensor is no stock, so it never comes back. A loop's path is part of its structure: when the drivers chosen miss
   it, the flow at its sensor takes the stock its valves reach as a driver unless the training record says that hurts
   (`laws._close`). Swept on `dyn-tuning` (the prior is linear in it): trap wins 26, 25, 18, 18, 19, 19, 22 at
   `b_loop` 0, 8, 16, 24, 32, 48, 64. It stays 24 (decision 2: overridable per system).
6. **The structure is what is chosen given the materializations.** A live state is a stock or not (a bit); the flows
   between stocks are their transitions (implied); each driver, link, delay, sensor, lag, sign, valve and decision is
   named. The parameters are not charged half `log2 n` each: they are fitted on what came before and the prequential
   code prices what they cost to learn (section 3). The held-out bins are coded in 20 windows, each by what was fitted
   on every bin before it.
7. **Extremes, as the textbook test.** The laws run on from the cut with nothing coming in, each valve failed, and each
   loop's setpoint at its limits; work the record holds (a state its objects stay in and leave) that a flow sends to the
   cloud is a failure, 32 bits. Without the held backlog, the orders a failed carrier leaves are sent to the cloud.
   Dormant structure, and a flow the held-out record never moves (a roster read once at the start), are neither
   charged nor credited and never a removal (`exercised.py`); a dormant loop is not judged by its sign or its lag.
8. **The materialization layer: an event in several materializations is never charged extra** (`projinfer.score.judge`). An event
   about several objects is coded once, under its most specific object (the kind whose objects have the fewest events
   each: a request before its customer), and its other objects are judged (their kinds' invariants and held-out
   prediction) but teach nothing the first's code reads. Before, the second object paid for naming itself, and the
   first was chosen by the kinds' names: the wrong root won by 7,925 to 14,643 bits in that layer alone. Re-checked:
   `traps.py` still 0 of 184 traps over the truth, and `compare.py` (modelling2, tuning and held-out, small, seed 0,
   names and blind, time split) identical on all 40 units (modelling2 calls `score.code` without the per-entry marks
   this reads); the judge-using strategies' tests pass.

**Delta scoring by the dependency cone.** Every part's bits are a function of its signature (the series it codes and
the series and settings its terms read), so `Scorer.delta(system, system + change)` re-scores only the parts whose
signature the change alters, and the prior and extremes (arithmetic and a short run) whole. It equalled the full
re-score on all 1,056 traps of both suites (to 0.001 bit); it re-scored 6,189 of 19,282 parts on `dyn-tuning`, 21 s
against 28 s for the full re-score (the materialization traps rebuild their structure, so their cone is everything).
`tests/test_dyn_joint.py` checks it on every trap of three cases.

**Cost.** The score alone (`Scorer.score` on dyninfer's model) at 5k, 20k and 50k events: `farm` 3, 2 and 1 µs an event,
`workqueue` 5, 2 and 2, `inventory` 5, 3 and 3 (in the container). Linear in the events and the bins; each part's
state is its normal equations; the training bins at most 1,500.

**What still wins, and why** (held-out unless said):

- **`inventory`'s orders** (7 of the 19 held-out wins, 6 of 18 tuning): removing or merging *placed* or *backordered*,
  removing the backorder flow, splitting either, splitting the orders by size. Backorders happen only while the shelf is empty, which a linear law of
  stock levels cannot say. The truth's law, fitted on a record with a promotion that emptied the shelf, expects
  backorders after it, when there are none; a structure without that law is not charged for it. The fix is a law form
  (a flow as much as is there: `min`, or a stock's emptiness as a term), not a weight.
- **`autoscale`'s group loop** (wrong lag 2, merges 2): the group acts every minute on the 5-minute grid, and its valves'
  counts are about as well said by its error 20 minutes late; merging *pending* with *running* or *running* with
  *draining* loses little of what a minute-scale loop does at that grid.
- **A wrong time scale** (3 held-out, 5 tuning, all within 6 bits): the score refits a law's weights, so a trickle read
  over one bin gets a weight near 0 and ties. The score has a time scale per input only through its window; the grid
  is the score's, not the structure's.
- **`inventory`'s purchases** (2 held-out: *open* and the units on order removed): the trap's structure takes 40 bits of
  loop discount (`b_loop` and `b_cascade`) the truth's does not: with the purchases' stock gone, the planning loop's
  path runs elsewhere and reads as regulating, where the truth's runs through the order laws above and does not.
- **One loop seen a little** (`accounts-202`'s onboarding removed, 4.6 bits): its invitations are capped by the
  waitlist almost always, so its error says little held out.
- **A pool's idle stock merged with the next** (`workqueue-204` *called+on*, `lagged-202` *stopped+starting*): a closed
  pool's states are tied by conservation, so merging two loses little data; in `lagged-202` the truth's scaler is not
  read as regulating (its loop's path through the claims was not kept), so the trap's merged structure takes `b_loop`.
- **Polarity read off fitted signs** can be wrong where a driver's sign is a regime's: `inventory`'s daily planning loop
  reads as reinforcing on `inventory-101`.

**Next (stage 3).** The search, one change at a time through the change pipeline, scored by `Scorer.delta`. The law
forms above (a flow as much as is there) are the first thing it needs on `inventory`.

## 16. Stage 3, built: the search (2026-12-03)

`ergostat/numbers/dyninfer/search` (standard library and the model's YAML only; each module's docstring has its rules)
starts from stage 1's layered result and improves the whole structure by the stage-2 score. The bench runs it as
`methods_search.py` (README *Dynamics*, *Stage 3*).

**One current system, as a change set** (`system.py`). A system is a list of changes against the base (the materializations
it was handed, stage 1's layers on them). Materialization changes are applied first and stage 1's layers are built again on
the result (stocks, flows, readings, loops, cascades, drivers, orientation: cached by the materialization set's signature);
then the dynamics changes in order. So the valleys of section 7 are crossed by construction: a split carries the flow
between its halves, an added kind of object its stocks and the loop that acts on them, a re-root everything that
hangs off the new root. A population holds change sets, never copies.

**Judged on held-out time inside the record it is given.** The search reads only the events up to the cut it is handed
and holds out their newest 30% (`system.HOLD_OUT`): it never sees the time the bench scores it on. Every system is
scored by one `bits.Scorer` whose cache keeps each part's bits by its signature, so a move re-scores its cone
(`tests/test_dyn_search.py` checks the cached score against a fresh one). Three things the stage-2 score did not need
and the search does:

- **The materialization layer's bits** (`materializations.Judge`, `projinfer.score.judge` unchanged), with the starting
  structure's invariants *as they hold of the candidate*: a class is "once an object" only where every kind of the
  candidate that holds it holds it once. With the start's reference as it was, the true customers of `accounts` cost
  +5,383 bits in that layer (a customer's many requests read as a request born twice); with this, +56, as with the
  truth's own reference.
- **The record's numbers coded whatever the materializations**: a reading's family a candidate materialization takes keeps its
  numbers coded as a series (by persistence). Without this, a materialization keyed by a queue's depth reading dropped
  those numbers from the code and looked 2,600 bits cheaper.
- **What a change costs to write**: a move is taken when it saves `EPS` (4) bits a point of the change pipeline's cost
  of its class (`changepipe.COSTS`: additive 1, modify 2, split, merge, re-key 3, delete 5). Explore big, write
  small: a deletion must save 20 bits, an addition 4. Removals of 2 to 10 bits (a law's driver, a stock the score is
  nearly indifferent to) were taken at a flat 1 bit and cost recall (`inventory`'s units on order).

**Moves at three sizes** (`moves.py`): part edits (add a materialization, re-key, join a materialization keyed by part of a kind
to the kind's other families, split by key evidence, merge materializations whose objects overlap, merge two states,
remove a stock, add a sum stock, remove a flow, a law's driver, a law's gated form, an input's time scale), whole
loops (add, remove, re-lag, replace: "B supersedes A" as one move), structure (nest a cascade, un-nest, aggregate a
per-object materialization into counts, re-root). Never: a change to a declared materialization or its parts, a removal of a
dormant stock (dormancy read on the whole training record, not only the part the search learns from) or a flow the
held-out record never moves, a key that is another materialization's (the same field set on other kinds of event is
allowed), a materialization of a controller's records or of a gauge (decisions and readings are not objects), a bare
sign flip (it changes no evidence and could only buy `b_loop`: a loop's sign is what its decisions say).

**Proposers** (`proposers.py`, section 7.1's families as proposers):

- **keys**, the prototype proposer (knn / nearest-centroid / lvq): each field of each kind of event profiled on its
  values (share, distinct per event, recurrence across kinds of event, how many families carry it, how long a value
  lives). Eligible as a key by rule: values that recur across kinds of event, on fewer than every family, not a
  measurement, not a level (a count read again and again, or whole numbers recurring all along the record). Ranked by
  the K nearest labelled prototypes (the start's key fields and their families' other fields), the nearest key
  prototype moved toward a key whose move paid and away from one that did not (LVQ). Fields grouped into kinds of
  object by their values' overlap; each proposed as a materialization (on the families no materialization takes, or all of
  them; its state by kind of event, or by a field whose values come once an object, a step of a lifecycle: a
  customer's signup, invite, subscribe), as a re-key of a materialization it covers (re-root), as a join of one keyed by
  part of it.
- **parts** and **loops**, with a least-squares surrogate screening before the score (a controller's net valve counts
  against each stock at each lag; a gate's error on the training record).
- **Schedulers** (`schedule.py`): `Anneal`, the default (lazy greedy: moves judged in the order of what they saved
  before, at most 60 a step and 12 materialization changes; a valley move costing under the temperature, 40 bits cooled by
  0.7 a step, opens a shadow branch that is taken whole if it ends better within 3 steps, dropped otherwise);
  `challenge`, on a stall, every re-root rebuilt from scratch and improved 6 steps, compared whole, net of what it
  costs to write; `Population`, a genetic search over change sets (elitism 3 of 8, crossover by the union of changes
  that touch nothing in common, mutation by a proposed move or a change taken out). `crossentropy`, `halving`,
  `active`, `kalman`, `spsa` and the rest of section 7.1 are left for later: the lazy greedy and the cone already
  keep a step to 0.1 s on six of seven cases, and nothing yet asks for a move distribution or a span schedule.

**The first new law form** (`laws.gates`, `bits`): an outflow that takes what is there only while another stock is
stocked, or only while it is empty (backorders while the shelf is empty): its source's level times the gate. The
gate's stock must be one whose units the same events take (a stock drained by a flow sharing a kind of event with
this flow or a sibling: the shelf the orders ship from); kept when it takes a tenth off the law's error on the
training record and is no worse out of sample in each half where it opens and shuts. On the true structure
(`dyntraps.py`, `--no-gates` for stage 2's) `inventory`'s order-side trap wins went from 6 to 0 on `dyn-tuning` and
from 7 to 2 on `dyn-heldout` (left: `inventory-202` removing the backorder flow, 52 bits: its held-out time has 11
backorders, and `inventory-204` splitting the placed orders, 16 bits); all trap wins 18 to 13 and 19 to 14; the delta
by the cone still equals the full re-score on all 1,056.

**Measured** (`compare.py`, in the container, budget 60 s, names and blind, both splits, 84 runs a method a suite;
tuned on `dyn-tuning`, `dyn-heldout` run once at the end; each row 12 runs). Against stage 1 on `dyn-heldout`:

| case | method | stocks P | stocks R | flows P | flows R | loops P | loops R | sign | lag | cascade | dormant | skill 1 | skill h | bits |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| workqueue | stage 1 | 0.94 | 0.45 | 0.92 | 0.51 | 0.50 | 0.08 | 1.00 | 1.00 | 0/0 | | 0.06 | 0.15 | 11009 |
| workqueue | search | 0.82 | **0.82** | 0.77 | **0.75** | 0.91 | **0.83** | 1.00 | 0.80 | 0/0 | | **0.25** | **0.30** | 10593 |
| autoscale | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 0.92 | 0.92 | 0.92 | 0.75 | 10/12 | | 0.16 | 0.26 | 12424 |
| autoscale | search | 1.00 | 1.00 | 1.00 | 1.00 | 0.92 | 0.92 | 0.92 | 0.75 | 10/12 | | 0.16 | 0.26 | 12424 |
| inventory | stage 1 | 0.90 | 0.83 | 0.89 | 0.82 | 0.50 | 0.25 | 1.00 | 1.00 | 0/12 | | -0.12 | 0.09 | 12696 |
| inventory | search | 0.93 | 0.83 | 0.93 | 0.82 | 0.70 | **0.42** | 0.88 | 0.75 | **2/12** | | -0.12 | 0.09 | 12590 |
| accounts | stage 1 | - | 0.00 | - | 0.00 | - | 0.00 | - | - | 0/0 | | 0.00 | 0.00 | 4787 |
| accounts | search | 0.72 | **1.00** | 0.69 | **0.86** | 1.00 | **1.00** | 1.00 | 1.00 | 0/0 | | 0.05 | 0.06 | 4527 |
| fulfil | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 12/12 | 0.04 | -0.04 | 6862 |
| fulfil | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 12/12 | 0.04 | -0.04 | 6862 |
| farm | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | | -0.13 | 0.27 | 4600 |
| farm | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | | -0.13 | 0.27 | 4602 |
| lagged | stage 1 | 0.89 | 0.55 | 0.77 | 0.46 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | | 0.15 | 0.19 | 7512 |
| lagged | search | 0.79 | **0.77** | 0.56 | **0.55** | 0.83 | **0.83** | 1.00 | 1.00 | 0/0 | | **0.20** | **0.29** | 7240 |

`bits` is stage 1's column (the dynamics' joint score of the realised model, the materialization layer apart), on the
time after the cut: lower on every case it changed. No decoy used on any run; the dormant backlog kept 12 of 12.

**The schedulers against each other** (`dyn-tuning`, names, both splits, the three cases where something is found; 6
runs a row): greedy (`run_greedy`) ends exactly where annealing does (no shadow branch was taken whole on these
runs: every valley the annealer opened cost more than it later saved); the population (`run_population`) matches on
`accounts` (median 236 bits saved against 192) and `lagged` (the same), and is worse on `workqueue` (170 against
265; loops R 0.50 against 0.83): it seeds from the moves that pay alone, and the agents' materialization pays only with
the merge that follows it. Annealing stays the default.

**What was accepted, on the cases stage 1 could not do** (dyn-heldout, its 12 runs each):

- `accounts` (the wrong root): on all 12, the customers keyed by `data.customer` on the requests' events, their state
  set by the routes that come once a customer (signup, invite, subscribe, cancel, trial-expired, import): 8 times
  added beside the requests by the main search, 4 times (two seeds' time splits) inside a challenger, rebuilt on
  another root (the requests keyed by their route) and better whole by 1,100 to 1,300 bits; then twice a law's driver
  dropped, twice two states merged (import and subscribe: both are the true *active*). Stage 1's layers on the customers find the onboarding loop at
  1.00. What is left: the route of a request kept as a materialization of requests by route state (transient, no stock),
  and *import* kept apart from *subscribe* on most runs (stocks P 0.72).
- `workqueue` (the agents dropped by modelling2): names, the agents added from the families no materialization takes
  (`agent~free`, 12 objects), the staffing loop found on the waiting items at lag 0, sign + (the agent states merged
  where they lead to the same place); blind, modelling2 leaves the agents in fragments (one family keyed by a team,
  one by the agent), so the search re-roots the fragment and joins and merges them (8 re-keys, 3 merges across the 6
  blind runs). One run of 12 found nothing that paid (`4b315e`, all split, names).
- `lagged` (the workers dropped): the worker fragment re-keyed or joined to the whole kind (13 re-keys, 2 merges), the
  scaler's loop found on the waiting messages (its lag within a factor of 2 on every matched loop); twice the
  scaler's loop replaced by the surrogate's best. Blind `4b315e` on the all split found nothing.

**What it cannot do yet, with the numbers:**

- **Precision on the materializations it adds** (`workqueue` stocks P 0.94 to 0.82, `lagged` flows P 0.77 to 0.56): a kind
  added on the families its key names keeps states the truth does not have (an agent's *rostered*, a worker's item
  events), and merging them pays only sometimes.
- **`inventory`'s cascade** (2 of 12) and its sign (0.88) and lag (0.75): the planning loop is nested on one seed's
  time split (both conditions); elsewhere no outer loop paid. On another seed's all split the reorder review's
  position (a gauge stage 1 reads as a quantity stock; the truth's auxiliary) is removed and the reorder loop added
  back on the units on hand. The gated form is taken on 4 of the 12 runs (6 gates).
- **`fulfil`'s retry loop** (0.50 as stage 1): a loop seen in one regime needs a valve's failure as a state of the model.
- **`autoscale`** and **`farm`**: nothing paid; identical to stage 1.

**Cost.** Bounded per step: at most 60 moves judged a step, 12 of them materialization changes. On `dyn-heldout` every run
converged inside its budget (median steps 2 to 6, at most 9; the longest search 54 s, blind `workqueue`), so a 300 s
budget was not run: it would change nothing. A dynamics move costs 7 ms at the median (its cone re-scored); a
materialization change is the dear one (stage 1's layers built again, the judge run): the step medians are 0.04 to 0.14 s
on five cases, 2.4 s on `lagged` and 3.1 s on `workqueue` where materializations are proposed. Against the record's size
(`dyncost.py`, in the container, seed 101, the training record 60% of the events):

| case | events (training) | start built and scored | dynamics move | materialization change | its µs an event |
|---|---:|---:|---:|---:|---:|
| workqueue | 6,118 (3,670) | 0.6 s | 20 ms | 0.68 s | 185 |
| workqueue | 23,452 (14,071) | 2.0 s | 14 ms | 2.9 s | 208 |
| workqueue | 59,401 (35,640) | 6.4 s | 34 ms | 8.1 s | 228 |
| inventory | 5,395 (3,237) | 0.7 s | 10 ms | 0.69 s | 213 |
| inventory | 18,884 (11,330) | 5.7 s | 9 ms | 3.0 s | 265 |
| inventory | 45,722 (27,433) | 15.8 s | 18 ms | 13.1 s | 479 |

A dynamics move does not grow with the record (the score's grid is bounded, `bits.MOST_STEPS`, and only the cone is
re-scored). A materialization change is linear on `workqueue`; on `inventory` it grows, and the growth is stage 1's, not the
search's: `dyninfer.infer` alone on the same training records costs 202, 553 and 592 µs an event at 5k, 20k and 45k
(the search's rebuild 150, 404 and 399; the materialization judge 22, 13 and 8, bounded by `score.MOST`). It is flat from
20k on, and it is where to look next (`loops._fit_sensor` and the gauge's forward selection, `structure._select`, are
most of it). The search never scores the whole record: its moves are judged on the training record's newest 30%.

**What modelling3 calls** (nothing calls it yet: modelling3's template and `numbers/dyndraft.py` are another agent's
and are not changed here). Today
modelling3's structure finder calls `dyndraft.infer(p, spec)`, which folds the model's materializations over the newest
events and calls `dyninfer.infer(evs, projs, cut)`, then `dyndraft.drafts(m, spec)`. The search is a drop-in for the
middle call, plus one more for the materializations it changes:

1. **Infer by the search**, in place of `dyninfer.infer`:

   ```python
   from ergostat.numbers.dyninfer import search
   m = search.improve(evs, projs, cut, budget_s=60, declared=OWNERS)   # projs as dyndraft.materializations(spec, evs)
   ```

   `OWNERS` is the names of the materializations the owner declared (not stamped `# inferred:`): the search never changes
   them nor their stocks and flows. `m` has `dyninfer.infer`'s shape (stocks, flows, readings, loops, controllers,
   handed, transient, predict, bits, record) over all of `evs`, learnt up to `cut`, so `dyndraft.drafts(m, spec)`
   drafts it unchanged; and `m["search"]`: the accepted changes (`changes`, `accepted`), the score before and after
   (`start`, `score`, `saved`, in held-out bits inside the record up to `cut`), every judged move (`history`), the
   steps (`steps`: each step's moves judged, seconds, temperature, what it took), the shadow branches (`branches`),
   the challengers (`challengers`, `winner`), and the cost (`cost`, `seconds`). `m["materializations"]` is the materializations
   the model now stands on (the given ones, and the search's as specs).

2. **The accepted changes as proposals**: `search.proposals(m, spec)` returns

   - `materializations`: each materialization the search added or re-keyed (or split, merged, aggregated) as a draft in
     modelling2's candidate form (`name`, `yaml`, `key`, `families`, `kinds`, `states`), marked `inferred`, with the
     bits its move saved (`saved`), the move (`move`) and `supersedes` (a re-key: the materialization it replaces). They
     go where modelling2's validated candidates go: `modelling2.several(p, drafts, ids)` makes the change (each added
     under `materializations:` stamped `# inferred:`), `improve.submit(p, by, raw)` proposes it, and the judge and the
     change pipeline take it as any materialization change (`changepipe.py`: shadow, dry run, written within the churn
     budget, verified, reverted). A superseded materialization is left to modelling2's cleanup, which retires a materialization
     superseded by its new version once that is verified and nothing reads the old: the staged migration of section 8,
     with no new path.
   - `dynamics`: `dyndraft.drafts(m, spec)` of the improved model (stocks and flows, carried quantities, observed loops
     and cascades) on the materializations the model has, each through `improve.submit` as modelling3 does today;
     `waiting`: those on a materialization the search proposes, drafted again on the pass after it is written (modelling3
     drafts on the model as it is; its loops already wait for their stocks).
   - `changes`: every accepted change as data, its class of cost (`additive`, `modify`, `split`, `merge`, `rekey`,
     `delete`: the change pipeline's `COSTS`) and the bits it saved.

3. **What it may not do**: change declared structure (refused by the moves themselves; a change the owner would have to
   make is not proposed), remove dormant structure or a flow the held-out record never moves (`exercised.py`), give a
   key to a second materialization, or read anything but the events and materializations it is handed.
