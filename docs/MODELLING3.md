# modelling3: materializations, then stocks, flows and control loops, inferred by programs

`modelling3` is modelling2 ([MODELLING2.md](MODELLING2.md): materializations inferred from the raw event record by programs,
no AI, no money) and then the record's **dynamics** on those materializations: the stocks the work sits in (counts of objects
in a state, and quantities their fields carry), the flows that move it, the **control loops** of your world (a person,
a program or a rule seen acting on a stock), and the **cascades** (one loop setting another's setpoint). What the model
can express is drafted into it through ergostat's judge and the change pipeline, exactly as modelling2's materializations
are. It is used **instead of** modelling2, never beside it (`check` refuses both: `two-modellings`). The design and
its parts: [SPEC §12e3a](SPEC.md); the inference: `ergostat/numbers/dyninfer` (stage 1 of the joint structure search,
[docs/proposals/joint-structure-search.md](proposals/joint-structure-search.md) §14); what the model still cannot say:
[docs/proposals/inferred-dynamics-forms.md](proposals/inferred-dynamics-forms.md).

## What it does now, in short (2026-12-06)

One pass of modelling3, in order. Every step is a program unless you turn the labelling on; everything it finds is
marked inferred and goes through the judge and the change pipeline like any other change.

1. **Materializations from the objects** (modelling2, [MODELLING2.md](MODELLING2.md)). It reads only the identifier
   values in your events, never their names: where each id is born, which events mention it, which ids belong to
   others, aliases (a name beside a uid), composite keys (container plus number) and integer ids. From that come the
   kinds of object, their keys, their states, typed fields and the relations between kinds. Each source's clock is
   checked first. The ends a kind's objects reach are found but are not declared yet (they would fail check's
   `wait-unexplained`: your decision).
2. **The structure search** reads the stocks the objects wait in, the flows that move them, and the controllers:
   families of records followed by their valves' events.
3. **A controller is scored as "when does it act" plus "how much"** (`dyninfer/hazard.py`): the odds it acts at each
   level, and the size of what it does, fitted only on decisions nothing capped (a clamp, an empty source). A law must
   beat doing what it did last time, its own momentum and every field copied. The setpoint comes from the law. How
   often it slips from its law is said as the rung's signal: about 0, a program could do this; above 0.6, a relation,
   perhaps not a controller.
4. **Controllers that own objects** (a ReplicaSet and its pods) are read pass by pass, object by object: the period
   and lag from its passes, the error from its own record's level less its live objects. **A cascade's outer loop on a
   reading** (the HPA's CPU against its target, setting the ReplicaSets' replicas) is drafted and written under your
   policy.
5. **Per-object loop shapes** (`dyninfer/shapes.py`, drafted by `shapedraft.py`), found beside the search on the same
   events:
   - a **convergence**: each parent's live children reach the parent's field after it changes (pods per ReplicaSet).
     Its setpoint is the field the live children sit nearest, between its changes, on the most parents; never a
     field that sits at the children *in one state* twice as near as at the live ones (round 9's `counted`: a
     ReplicaSet's readyReplicas reads its ready pods, what it saw, said on the loop);
   - a **scaler law**: a decision exact on its up-moves under `ceil(count × reading / target)`, beating every field
     copied (the HPA's desired replicas);
   - a **reaction**: "B follows A on the same object within w", against A's times shifted at random (a container
     restarted after it is OOM-killed), and against A moved to its object's other records: an act that follows the
     object's activity as often (a bot's push, then its branch deleted; an eviction, then the pod deleted) is a
     sequence the object goes through, a candidate, never drafted.
   The materializations a shape needs are drafted first; the loop waits for them, then is drafted. The judge passes it
   when the shapes finder finds the same shape again, as strong, on the record since it was made; it fails when as
   much record as it was found on does not show it.
6. **A loop is a claim that can be wrong** (`dyninfer/claims.py`): closure (what it moves reaches what it senses), a
   timing null over the whole search (a schedule is no loop), echoes and feedforward. A loop that fails is said, not
   written.
7. **AI labelling, off unless you turn it on** (`ai-label`): three labellers label the programs' candidates,
   including the reactions too weak to draft alone. Only what all three agree on and a program re-checks is drafted.
   Splits become Inbox questions.

What this measured, before and after, on every bench, aws-sim (9 seeds) and the held-out records:
`research/materialization-inference/bench/e2e/README.md`, *Integration*.

## Try it

`examples/modelling3-farm/` is a render farm simulated live and a model with nothing in it but `use: modelling3`:
`cd examples/modelling3-farm && ergostat run --foreground`, open the page, and watch it find the materialization, the stocks
and flows and the dispatcher's loop (its README says what to expect, when, and where to look; `truth.json` is the
answer).

## Switching

```yaml
uses:
  modelling:
    use: modelling3
    with:
      accept: all                 # write each change the judge passes, at once (leave it out: each waits in the Inbox)
      # dynamics-events: 50000    # the newest events the structure finder reads, at most
```

It takes every setting modelling2 takes (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`,
`regrow`, and the change pipeline's `churn`, `churn-costs`, `shadow-windows`, `shadow-additive`, `verify-windows`),
and one more:

| Setting | Default | What it does |
|---|---|---|
| `dynamics-events` | 50000 | the newest events of the record the structure finder reads (never the whole record) |
| `search` | 6000 | the joint structure search's budget each time the structure finder runs, in units of its work, never seconds: a system scored is a unit, the layers of a materialization set built are 100 (some fifty builds a pass: the dyn bench's searches converge within it), so a pass stops at the same move however busy the machine is (a replay makes the same model each time); ten minutes of wall time is a ceiling only, never meant to bind; 0 runs stage 1's inference alone |

Its state is its own: `<state>/modelling3/infer.db` (modelling2's is not read or written). Then `ergostat check`.

## What it does, in plain words

1. **Materializations first**, as modelling2 does them, every step unchanged.
2. **When the materializations change, or the world's events have grown by a quarter, or ten minutes after the last pass
   once any have come** (`dynamics-due`: ergostat's own events never counted, so a pass's timing does not depend on
   how many blocks ran; the ten minutes keep a slow world's dynamics read, a work queue's few events a minute), the **structure finder**
   reads the newest events of the world, folds them through your materializations (yours and the inferred ones alike) and runs the
   **joint structure search** on them ([joint-structure-search.md](proposals/joint-structure-search.md) §16:
   stage 1's layers, then improved a move at a time by one score, at most `search` units of work a pass, 6,000 by
   default; its log line says the work it spent and whether it converged or stopped at the budget. What a pass asks
   each materialization about each event is kept for the next (`modelling3/folds.pickle`, by the materialization as written),
   so only the new events are asked; the builds of one pass share each part that reads only what another build has
   alike, a reading against a stock's level, a controller's decisions against a sensor: the same model to the bit),
   which says what they hold: which states things wait in (stocks), how they move (flows, the finished states clouds), which
   numbers are quantities, which families of events are a controller's records (its actions follow them within
   seconds), and whether its decisions follow a stock's level (a loop), out of sample, the same sign in both halves.
   The search may also add or re-key a materialization (a kind of object modelling2 missed, a materialization keyed by the
   wrong root). Each such materialization is a draft too (`what: materialization`), proposed through modelling2's path
   (`modelling2.several`, then the judge and the change pipeline, as any materialization modelling2 drafts). A re-key is
   written as a new version beside the old one (`NAME-v2`). Once the new version is verified and nothing reads the
   old one, modelling2's cleanup retires the old. The search never changes a materialization you declared, nor its stocks
   and flows. A loop stage 1 finds on all of the events read (fitted on one half, judged on the other) that the
   search's result lacks is kept: the change that lost it (a re-key taking its controller's family) is left out. A
   whole number read again and again (a queue's depth, and each decision logging it) never keys a materialization: one
   read fewer than 20 times is not taken as a name yet, and one that repeats over a small range from nought or one,
   or moves from reading to reading as a level does, is a level. Stocks and flows on a materialization the search proposes wait for it (`waiting`) and are drafted on the
   pass after it is written.
   **A loop is a claim that can be wrong** (`dyninfer/claims.py`). Before a loop is drafted it is put to tests,
   and one that fails is said as `unexpressed` ("not a loop: ...") with why, never written:
   - **closure**: what its valves move reaches what it senses, through the flows and the drivers each flow's law was
     chosen with (a driver kept only when it helps in both halves of the record, and on the way back to the sensor
     still helps beside the sensor's level). Nothing is added to make a loop close; a driver a forward choice of two
     missed is found only when the flow's law is better with it out of sample. A controller that reads something and
     acts on what never reaches it is *open*: feedforward, or a link not yet seen. Where the record holds the lives of
     objects no materialization takes (records naming a new id each time that other records name too: a support desk's
     tickets with no states found), a loop not shown closed is *untested*, never open: the way back may run through
     what the model does not hold, and its other tests decide;
   - **a timing null**: the whole sensor search that found it (every sensor, lag and subset of its decisions) redone
     on its decisions shifted in time against the world, by a quarter to three quarters of the record and by whole
     days (so a cron and a demand that only share the time of day are no loop); kept at a false discovery rate of 5%
     over the model's loops;
   - **echoes and feedforward**: its sensor must add to what its own last two decisions explain (a stock that only
     echoes them does not), and to what came in from outside upstream of it (a controller that reads only the
     arrivals is feedforward). Both are an effect size (half a percent of the decisions' variance), not a test: the
     timing null's shifts are no null for an echo (shifting the decisions shifts away the echo they cause);
   - **its valves only drain what it senses**: a loop found by its valves' counts alone (no fit of its records) whose
     valves all leave the stock it senses is that stock's own outflow law (as many leave as are there), not a
     controller.
   A loop whose finder says how often its decisions slip from its law says it as the rung's signal: about 0, a program
   could do this; above 0.6, *a relation*, perhaps not a controller, said and not written, but only when the share is
   shown: measured on 8 moves at least, of more than one size (a threshold's moves, all one step, are coded exactly by
   their own distribution, so a high share there says nothing of slips), and above 0.6 by two standard errors. Each verdict is kept with
   the model (`claims`), marked inferred. On decoy streams (scheduled, autoregressive and feedforward controllers that
   close no loop) this takes the loops the finder holds from 28 false to about none, with the true ones kept.
3. **Each thing found is an object** of `ergostat.structure`, with a page and a history, in one of these states:
   - *found*: a change is ready to propose;
   - *waiting*: it stands on something not yet in the model (a loop waits for the stocks it senses and the flows it
     acts through: the stocks' change goes first);
   - *unexpressed*: the model cannot say it yet, and why (a law that reads its time of day; a quantity read off a gauge);
   - *proposed*, *written* or *turned down*.
4. **The structure writer** proposes each found one to the judge:
   - **a materialization's stocks and flows**: replayed against persistence on the record after it was made;
   - **an observed loop**: judged on its own claim, held out: its decisions since must keep following the stock it
     senses as they did before (12 decisions at least, a skill of 0.1 against a controller that ignores the level).
   Both then go through the change pipeline (dry run, churn budget, verified later, reverted by policy if they regress).

## How long it takes

- **Materializations**: within minutes of enough events (modelling2's steps, each judged on the events it takes).
- **Stocks and flows**: proposed as soon as the materializations are written, **written no sooner than ten minutes later**:
  the judge holds each out on the record after it (`improve.hold-out`, 10 minutes) and passes it when its flows replay
  the stocks better than persistence. A stock held at its limit (a pool kept full) barely moves, so persistence is as
  good as anything on it: such a draft is passed on what it claims instead, at the same first look, when replayed from
  its flows alone its stocks follow their record (a scaled error of 0.01 at most), the flows moved, and the model it
  leaves passes the extreme-conditions tests (`judge.conserves`). Flows that count an arrival twice do not conserve,
  and are never passed so. A materialization's stocks drafted whole (every stock the change touches its own) whose stocks
  have not moved in the record held out (or less than any noise) wait for record in which they move, even when the
  model they leave makes a new finding (`materialization-enters-many-times`: a pod's addresses entered two ways): such a
  finding is judged on the record with the rest, not by dropping the change at its first look; one that touches a
  stock the model has (a flow into it counting an arrival twice) is dropped at once when no better, as before. A
  draft whole may be passed on conservation with such a finding: its flows conserving its stocks is the record
  saying the arrivals are not counted twice.
- **On the system's own clock**: dyninfer's thresholds in seconds (a state held under a minute is no stock, a
  valve's events within 10 s of its controller's record, the lags) are set for work that waits minutes; on a faster
  system they scale with its slowest median dwell (over five minutes, never above 1), and a valve's window is at most
  a tenth of its controller's period. The farm run ten times faster keeps its rendering stock and its loop.
- **Loops**: proposed once their stocks and flows are written, and **written after 12 of the controller's decisions**
  follow the stock as their fit said (12 minutes for a controller deciding every minute, an hour for one deciding every
  five). A stock of a materialization whose objects mostly never leave their first state (it gets no stocks: a
  catch-all state entered again and again by another controller's records, the HPA's each minute) is never a loop's
  sensor, nor waited for. The line is fitted, and judged, on the decisions its valves' sources did not cap (a dispatcher admitting
  `min(backlog, 20 - rendering)` says nothing of rendering while the backlog is short), so at the farm's trough it
  waits for decisions the backlog did not cap. A number a controller's records carry that reads, object by object, a count of a materialization's objects
  named alike (a ReplicaSet's `readyReplicas`, the pods of its `app` alive in a state, a pod's DELETED its end, a count that rises and falls:
  tracking that count at each record's instant, as a reading tracks a stock) is what it saw, never its decision; nor is
  one equal, record by record, to the value it is handed (its `status.replicas`). A controller that makes and ends the
  objects its records name (a ReplicaSet's pods, each carrying its `app`: flows of a materialization that make or end its
  objects, their moves within a pass of a record naming the same, and every event of their kind such a move) decides by
  those moves: a pass of one object's moves (within 10 s) is one decision, fitted, drafted and judged on its error
  object by object, the level its own records hold for that object (its `spec.replicas`, held object by object, no
  Deployment needed) less that object's live count. The level is the one its record holds up to 5 s after the pass's last move (a ReplicaSet makes a pass's
  pods over seconds, and its record saying the new replicas comes as they are made), and the judge names each move by
  what its object's events say (a pod first seen in a kubelet Event about it is still its ReplicaSet's). Its sensor is the stock its objects are made into; it acts
  through the flows that make and end them, the end too before any has ended. Until that fit holds out of sample, the
  controller is read as before. A state left anywhere in the record read is a stock, one entered only after the fit's
  cut an end (a pod's `live` is a stock from the first scale-down read, not the first fitted). Such a controller
  decides once a pass, not once a record: a ReplicaSet writes a record for each object it acts on, a second apart,
  and its passes (its objects' passes taken together, 10 s apart at most) come a minute apart or right after the
  HPA's. Its period is the median gap between its passes, and its lag the mean wait from a change to its next pass
  (the gaps' second moment over twice their first: half the period when it keeps one, more when its passes come
  unevenly; a gap three times the median or longer is a stretch with nothing to do, never a wait) and the time from
  a pass's start to its moves. On aws-sim's `loops-act` that is a lag of about 37 s (the truth's 30) where it was 1 s.
  **A cascade's outer loop on a reading.** A controller whose own records carry what it read beside the level it
  holds object by object and hands on (an HPA's records: the CPU it read, its target, its bounds, its desired
  replicas) is a loop on its reading, not on a stock: each record's change of the level (in its units, or as a share
  of the level it moved from) against the reading of the same record or the one before, object by object, out of
  sample (R² 0.2, the halves agreeing), a record at a bound its records carry for the object (its minimum and maximum
  replicas, a constant the level never passes) left out, as capped there. Its setpoint is the constant its records
  carry where the line crosses no change (the target, 60), and it is the outer loop of a cascade when the level it
  hands on is, object by object, its inner owned loop's setpoint (the ReplicaSets' replicas summed by their `app`,
  within a quarter of it four records in five: a rollout's surge holds old pods and new a while). Its lag is half its
  period and the reading's age when it decides. Its reading is said as an auxiliary: the field added to the kind of
  event of the materialization that takes its records, read by SQL (the mean over its objects), its goal holding it at
  the setpoint and its block setting the inner goal. Its records are found among a catch-all kind's: the records a
  materialization's kind takes that no stateful materialization's objects are made of (the pods' Events apart) are a family of
  their own (`-rest`), and its records of one shape (the numbers they carry) are read apart from the rest of that
  family; a list of one map in an event (an HPA's one metric) is read as that map (`[0]`). A controller whose records carry the level it wants (a staffing
  decision's desired count, held between decisions) is fitted and judged on that number, not on its valves' events
  (an amount its records carry, a dispatcher's `admitted`, is what its valves moved, and stays capped as they are).
  A loop never waits for a valve of a materialization whose stocks the model cannot say (an attribute log): it is drafted
  on its other valves. A value a controller's records carry that another family's records set object by object (each
  ReplicaSet carries its Deployment's `spec.replicas`, the HPA moving each) is matched by the words naming each
  object in both (the ReplicaSet's `app` label, the Deployment's name), the setter's record allowed to come up to 30
  seconds after, equal at four records in five; four Deployments' values interleaved are no one value held across
  them, so they were never matched before. Its setpoint is their sum (the pods the ReplicaSets hold in all), its goal
  their median. A written loop's lag is refitted on its sensor lag alone as the record grows: each pass's fit of the
  sensor lag on the sensor it was written with is kept, and their median said, with the rest of its lag (half its
  period, its valves' actuation) as written; a pass that fits it on nothing but a surrogate says nothing (the
  workqueue's PI staffing level fits about alike at every lag, and was said at 510 to 4869 s from pass to pass). Where its valves move other stocks than the one it senses (the agents it calls in come on
  and take the waiting items), its block says it `affects:` that stock, so the loop is seen closed without a flow
  the record does not show. A stock its valves fill, at once or after a delay (the agents on shift, after the call),
  that its decisions rise with, or one they drain that its decisions rise as it falls (the roster the calls take
  from), echoes its decisions and is never its sensor; nor is a stock only its own valves move once it decides, nor
  one the work of what its valves fill moves one hop on (the agents it calls in take the waiting items: the items in
  service rise after its calls as the agents on shift do, each start an act within an agent's phase).

Measured on `examples/modelling3-farm` (2026-12-03, live on the host, an hour each, minutes from the first event; the
README there has the table): with these, both stocks written in 16, 12 and 11 minutes at `--speed` 1, 4 and 10;
before them, rendering alone in 16 (the backlog not in the hour), both in 29, and none in the hour at 10. The
dispatcher's loop was written at 39 minutes at speed 1 (none in the hour before); at 4 and 10 it is turned down
while the materialization lacks `job.failed` (its failed jobs stay rendering: the farm's README).

Waiting for the judge is not stuck: `structures-proposed` counts what waits, and no goal reads off for it.

**Paced by events.** modelling2's steps run as their work arrives, not on a 10-second clock: the profiler and the key
finder when fields or families wait (and a minute after a run that left some), the candidate finder on each 25 more
unexplained events (at most 5 minutes apart), the drift checker and the change pipeline `pacing: auto`. On aws-sim
(3 runs each, 25 minutes) that is 220 to 241 block runs an hour against 409 to 425, 6% less CPU, and the same drafts
at the same times (NOTES.md, 2026-12-03). The candidate writer runs while a validated candidate has something for it
(`candidates-to-write`: one not proposed yet, or whose change the judge has decided), never while every one waits for
the judge's verdict (it started every minute to find nothing before, a third of aws-sim's block runs). A change whose
very edit was refused on this very version of the model because the model it leaves does not compile is not made
again (`improve.submit`: the drafter is told so, and no change is recorded); aws-sim's instance redraft was refused
ten times over on one model.

## What it drafts

- **Only lifecycles**: a materialization whose "state" is only the kind of its last event (an organisation created, then
  updated again and again: most of its events leave the state as it was), or whose objects mostly never leave their
  first state, gets no stocks: it is `unexpressed` with why, and its objects are counted by the materialization itself.
  ergostat's own materializations (`ergostat.*`) and the template's own parts are never read.
- **Stocks and flows of a materialization**: each state its objects leave is a stock (`{materialization, state}`), each move a
  flow (the objects entering a state); a finished state is a cloud. A dormant stock (one that fills only when
  something fails) is kept, and said so. An outflow gets an equation (`c + k·stock.X`, per hour) only where dyninfer's
  law reads stock levels alone and its forecast beat persistence held out; otherwise the flow is measured and its law
  is said in its description.
- **A phase its objects cycle within** (an agent on shift, starting and finishing items): a materialization that takes
  another kind's lifecycle events because they name its objects (an item started and done, once each item, naming
  the agent who works it, again and again) has states only those events set (the agent's `started`, `done`). They are
  the object's activity within the state it came into by an event of its own (`on`), not stocks of their own: the
  three are one stock (`agent-on-done-started`, sensed `state: [on, done, started]`), entered and left as the
  materialization's own states say (`entering: on, from: called`; a flow for each way in or out where there are several),
  with no flows between them. Drafted as any stocks are, through the judge; where the model already has stocks of its
  states, the phase's flows have clouds at their other ends, so nothing is counted twice.
- **A quantity an object carries** (units on an open order): a stock sensed by SQL over the materialization's view (the
  field summed over its objects in the states that hold it), its flows `sum: FIELD`.
- **An observed loop** (the dispatcher that fills the pool, the scaler that sets the desired count): no new kind of
  part, the existing ones, all marked `inferred:`:

  ```yaml
  goals:
    job-started-held:                     # the setpoint its decisions imply (or the constant its records carry)
      inferred: ergostat.model-change/…
      stock: job-started
      hold: ">= 20"                       # >= when it fills toward it, <= when it drains
      tolerance: 2
  agents:
    dispatch-decision-controller:
      inferred: ergostat.model-change/…
      kind: program                       # its rung: program when it decides on a schedule, person when not
      external: true                      # ergostat observes it, never runs it
  blocks:
    observed-dispatch-decision:
      inferred: ergostat.model-change/…
      type: external
      agent: dispatch-decision-controller
      in: goal.job-started-held
      out: flow.job-submitted-to-started  # its valve: it acts only through it
      identify: {input: stock.job-started, output: flow.job-submitted-to-started}
  flows:
    job-submitted-to-started:
      driven-by: -stock.job-started       # the balancing loop, drawn on the Dynamics view
  ```

- **A cascade**: the outer controller's external block sets the inner loop's goal (`out: goal.INNER`).
- **Records and readings** (events no materialization reads that are not objects; modelling2 turns them away as such):
  - **records** (an access log's requests, a log's lines: one event an occurrence): a flow counting them an hour into
    their running total (a cumulative stock), both sensed by PromQL over `ergostat_events_total{source, type}` for the
    family:

    ```yaml
    stocks:
      lb-access-recorded:
        unit: records
        cumulative: true
        sensor: {query: {source: promql, promql: 'sum(ergostat_events_total{source="lb-feed",type="lb.access"})'}}
    flows:
      lb-access:
        to: lb-access-recorded
        sensor: {query: {source: promql, promql: 'sum(increase(ergostat_events_total{source="lb-feed",type="lb.access"}[1h]))'}}
    ```

  - **readings** (a metric stream: CloudWatch's, a load balancer's minute, a helpdesk's view counts; invariant 10):
    its deliveries counted as records are (a flow into a running total), and an `exogenous` auxiliary for each of its
    collector's metric series (at most 12), read by PromQL over the series the collector writes with `metrics: true`
    (SPEC §6, *Metric samples*). A collector that writes none leaves its stream `unexpressed`, saying so.

  The coverage measure (`unexplained-share`, goal `events-covered`) counts a family explained once the model counts
  it so (a part's PromQL over `ergostat_events_total` for it). An adapt block's own steps (`setting.stepped`) are
  ergostat's own record, never counted.

  All the records and readings a pass finds are one change (each written change supersedes the others waiting, so
  several small ones would take a hold-out each). On aws-sim (3 runs, 30 minutes, the host, AI off) the share of
  events no materialization takes was 0.66 to 0.79 at 25 minutes before (lb.access, helpdesk.views, the metric streams
  turned away); with them it is 0.70 to 0.90 until the change is written (at about 14 minutes: found at 4, held out
  10), then 0.002 to 0.003.

## AI labels the programs' candidates (off by default)

`with: {ai-label: opus}` (or `sonnet`, `haiku`; `off` by default: no AI, no money) adds one step between the structure
finder and the writer (`numbers/ailabel.py`, insight report §5 step 7). The programs draft the candidates: each
controller family dyninfer found (its records followed by its valves' events, with or without a loop), and
each reaction the shapes finder found too weak to draft alone. Three independent labellers (`ai-label-n` on the run
line) are each given the same program digest (the stocks and flows by id, each candidate's numbers and the program's
fits of its actions at each stock; no names the record does not carry) and label each candidate: a controller, the
outer loop of a cascade, or not one; what it senses, its sign, its lag and its setpoint.

- **Accepted** only when every labeller agrees (the role, the sensor, the sign) **and** a program re-check confirms it
  on the record, no AI: the controller has valves, and what it does after each record moves with the labelled level
  the labelled way in both halves of the record (|r| 0.3, or 0.6 in the one half a dormant level moves in), never at a
  level its own valves fill. A loop so accepted is drafted as any loop is, marked inferred and `labelled` (who agreed,
  the re-check in its words), and judged as any loop is (loopjudge holds it out).
- **What the programs settled stays theirs**: a loop a claims test refused (closure, the timing null, echoes,
  feedforward) is never overruled by agreement; a program's sign, or a setpoint its records carry or its law implies,
  is never replaced. A labelled setpoint is used only where the program would assume the median or read a line's
  crossing, within the levels the record kept.
- **Split** (the labellers disagree, or agree against a program's test, sign, setpoint or re-check): never written,
  never dropped: an Inbox question (`ergostat.assumption`, kind `ask`), each loop the labellers said a button and "not
  a loop" the last; the lean is even, so policy never answers it under `asks: structure`. The answer is a declared fact
  the next pass keeps.
- **Cost**: asked again only when the candidates change (their answers kept by the candidates' signature), at most
  `ai-label-daily` dollars a day (2 by default) and within the project's budget; each pass's log line says what it cost.
  About $0.13-0.25 a call with Opus on the bench's systems (three calls a pass).

AI is never asked for loops without a program's candidate: on records with no decision families labellers agree on
plausible rules the data does not show (insight wave2-5-4).

## What you will see, and where

- **`/ergostat.structure`**: every piece of structure found, what it says (the fit, the lag, the setpoint and how it
  was found, the rung), and its state; a turned-down one says why.
- **The Inbox**, under `accept: owner` (the default): each change waiting for you, with its diff.
- **The Dynamics and Blocks views**: the written stocks, flows and loops, drawn as you would draw them; the side panel
  says "added by ergostat, from model change X" on an inferred stock or flow.
- **The template's own parts** under the modelling system: `dynamics-due`, `structures-found`, `structures-proposed`,
  `structures-written`, the goals `dynamics-current` and `structures-placed`, the blocks `structure-finder` and
  `structure-writer`.

## What it does not do yet

- A law that reads its time of day, its own recent rate, or a sensor delivered late is drafted measured (the model has
  no equation form for them); a quantity read off a gauge is left unexpressed (no sensor sums a field of raw events).
  Both are in [inferred-dynamics-forms.md](proposals/inferred-dynamics-forms.md), for your decision.
- dyninfer is layered: it cannot fix a wrong materialization (the right root), find a loop seen only after a failure, or
  find a loop whose valves' objects no materialization holds (joint-structure-search.md §14). Those are stage 3's.
- An outer loop of a cascade is written under your policy as any loop is (`accept: all` writes it; the owner,
  2026-12-05). One on a reading its records carry is judged on its decisions held out; one handed on by value alone
  passes once its records go on (its own decisions are setpoints, judged through its inner loop).
- **Per-object loops** are drafted only as the model can say them today: each parent's own setpoint is summed into
  one stock, a scaler's law (each object's own count, reading and target) is said on its block, and a reaction across
  a reference (a node's pods) is left unexpressed. What the model would need is in
  [per-object-loops.md](proposals/per-object-loops.md), for your decision. Reactions on aws-sim whose triggers hit a
  quarter of their objects stay candidates (asked, not written).

## Going back

Change `use: modelling3` back to `use: modelling2`. What modelling3 wrote stays in your model, marked `inferred:`;
remove a part as you would any other, or take the key away to declare it as your own. Its state
(`<state>/modelling3/infer.db`) is left where it is.
