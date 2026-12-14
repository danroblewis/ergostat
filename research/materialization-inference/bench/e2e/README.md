# The end-to-end modelling bench

The code-only benches beside this folder (`compare.py`, `dynbench.py`, `dyntraps.py`) call the inference directly:
they never run the template, the judge, the change pipeline or the timing, which is where modelling's live bugs have
been. This bench runs a case the way the owner does (the engine, `use: modelling3`, `accept: all`, the case's streams
as daemons), then scores **what got written into the model** against the case's truth: not what was found, not what
was proposed.

It lives here, beside `dynscore.py` and `dyngen.py`, because it reuses both: `dynscore.score` matches what was written
to the truth by series and behaviour (names never compared), and `dyngen.make` is the dyn cases' streams and truth.

## Running a case

```sh
cd research/materialization-inference/bench/e2e
uv run python e2e.py cases                                  # the cases and their targets
uv run python e2e.py run farm --live 20 --speed 10          # 20 minutes of the farm at 10x, then scored
uv run python e2e.py run dyn-workqueue --live 20            # a dyngen case streamed live (60x by default)
uv run python e2e.py run aws --live 20                      # aws-sim's streams (speed 1), against loops.yaml
uv run python e2e.py table                                  # every scored run so far (runs/rows.jsonl)
uv run python e2e.py score runs/farm-live-20261203-230500 --detail   # score a run again, with what matched what
uv run python e2e.py score --home H --model M --case farm --speed 4  # a finished run made some other way (read only)
```

Run it on the host, not in the container: a long container run corrupts SQLite on the mounted folder. Each run has a
folder of its own (`runs/CASE-MODE-STAMP`, git ignores `runs/`): `model/` (the case's model, which the run writes
into), `home/` (its `ERGOSTAT_HOME`, never `~/.ergostat`), `vm/` (its own VictoriaMetrics, on a free port, never
127.0.0.1:8428), `engine.log`, `run.json` (case, mode, speed, seed, minutes, wall time, the engine's CPU). It needs
`victoria-metrics` on the PATH (or `E2E_VICTORIA`). AI is off: modelling3 is programs only, and aws-sim's router runs
its free stand-in (`ERGOSTAT_AI=python3 route_ticket.py`).

Scoring only reads: the record's files (segments, head, or an `events.db` opened immutable), the model's YAML, and a
copy of the model compiled to fold the record through its materializations. A home under `~/.ergostat` is refused unless
`--allow-dev`.

**`--replay`** is the same run on replay mode's virtual clock (`ergostat run --replay FILE --fast --for M`,
docs/DEVELOPMENT.md, *Replaying a recording*), from a recording of the case's streams made at once
(`farm_stream.py --record`, `dynstream.py --recording`, aws-sim's streams in batch mode with two traffic spikes and
the pod-loss workers (`awsrec.py`: a live run's 20 minutes at speed 1 held one HPA rescale; four hours of batch hold
60, and 123 pods made), or `--recording FILE`, e.g. one `ergostat event --recording` wrote from a live run's home).
`--minutes M` is how many simulated minutes; the record's clock is the recording's, so the truth's times are not
scaled (`--speed` 1):

```sh
uv run python e2e.py run farm --replay --minutes 45
uv run python e2e.py run dyn-workqueue --replay --minutes 600
uv run python e2e.py run aws --replay --minutes 240
```

A replay goes as fast as the engine's own work lets it: the farm at about 9x, the workqueue at 12x (its two first
simulated hours, 54 events, took ten minutes and drafted nothing: a dyn case needs days of its record, so live at 60x
is the quicker way for those until replays get faster).

## The instrument: per-part grades, the fast replay, decoys, seeds and held-out cases

The scoreboard (`e2e.py table`) and the fast replay (`fast.py table`) grade a model **part by part** (`parts.py`,
one number 0..1 each): `pj key sts end typ rel cln` (materializations: kinds found, key, states, end states, field types,
relations, no foreign events), `stP stR flP flR` (stocks and flows), `lp lpP` (loops found, and precision: drafted
loops that are true ones), `lsen lval lsgn llag lsp` (a true loop's sensor, valves, sign, lag, setpoint; 0 when not
found). A lag is right inside any of the true loop's paths' ranges (aws's ReplicaSet: `lag: {setpoint: [0, 15],
disturbance: [0, 60]}` in `examples/aws-sim/loops.yaml`); `e2e.py table --legacy` gives the columns before them. A
case run over several seeds or repeats gets its mean and spread under its runs: read a change against the spread.

`fast.py` replays modelling offline over a recorded stream in seconds (farm 3 s, a dyngen case 2-20 s, aws about 12
min), with either stage swappable or replaced by the truth (`--materializations oracle`, `--dynamics oracle`). A case is
named `CASE[@SEED][+DECOY]` and recorded on first use into `--streams` (or `FAST_STREAMS`):

```sh
export FAST_STREAMS=/some/folder/streams                    # recorded once, shared; never inside the repo
uv run python fast.py table --seeds 1,2,3                   # every tuning case at three seeds, with means and spreads
uv run python fast.py table --seeds 1,2,3 --decoys sched,ar,ff dyn-workqueue farm  # + decoy streams (decoys.py)
uv run python fast.py table --heldout --seeds 1,2,3         # the held-out cases: read once, never tuned on
uv run python fast.py table --dump DUMPS ...; uv run python rejudge.py DUMPS --judge mymod:judge   # re-judge offline
uv run python fast.py run dyn-lagged@2 --materializations oracle --out /tmp/x   # one case; the model and grade.json in /tmp/x
uv run python fast.py grade dyn-workqueue path/to/model --json            # grade any model, an engine run's too
```

Beside the grades: `dcy` (drafted loops deciding a decoy), and **claim level** (`cl clT clD clR clP`): the structure
finder's loops before any is drafted, true, on a decoy, recall, precision. Drafting hides most false loops (insight
wave2-4: decoys 52 at claim level, 3 written), so a judge is measured at claim level too (`rejudge.py`).

**Decoy streams** (`decoys.py`): an open-loop controller injected into farm or a dyngen case, deciding
`ops/plan.decision` and opening batches: `sched` (a daily schedule: closure passes it, a timing null rejects it), `ar`
(a random walk) and `ff` (feedforward on the case's disturbance: a null passes it, closure rejects it). Any loop
deciding it is false. The judge's tests were designed on those three, so three more are held out from them
(`decoys.HELD`: read after a judge change, never tuned on): `stale` (a forecast from the arrivals a day ago), `burst`
(maintenance windows: a two-state switch) and `mirror` (a report of what a true controller did, a period late:
`--decoys stale,burst,mirror`).

**Held-out cases** (`heldout.py`): `held-gen1..3` (the three systems of `heldout/gen.py`, written by an agent that
never saw dyngen; opaque names; `@SEED` its seed), `held-ocel-cl`, `held-ocel-om` (the public OCEL 2.0 logs, graded
on their E2O links: `fast.py record held-ocel-cl --from ContainerLogistics.json`) and `held-github` (a GH Archive
slice, a pull request or issue (repo, number): `--from` the converted `events.jsonl`). **Never tune on them**: a change
is designed and accepted on the tuning cases; the held-out table is read once, after.

**The work simulator's worlds** (`worksimcase.py`; added beside the others, replacing none: the owner, 2026-12-06):
`work-package` (a FedRAMP review round, `examples/work-sim`'s package world, honest tier, the rules arm; about a
second to record), `work-pr` (one PR on the PR world, the scripted cascade arm; minutes; `WORKSIM_DATA` names the
fetched `cac-content`) and `work-calendar` (only `--from RUN`), each `@SEED`. Any of them is recorded from a finished
run folder with `--from RUN` (an AI arm's, say): its `recording.jsonl` is the stream, its `truth.json` the truth.
Human-paced, multi-round work whose objects are keyed by the event's own `item` (the grader reads a materialization keyed
`key` as that; `parts.ITEM`). Not in the default table: name them (`fast.py table work-package work-pr --seeds 1,2,3`).
First reading (2026-12-06, seed 1): the oracle stages grade `pj key cln` 0.67 (comment and section 1.0; the one
submission event drafts nothing) and `stR flR` 1.0; modelling's own materializations find the comment kind only (`pj`
0.33) and none of the stocks: the world says its lifecycles in item-keyed events, which the dyngen and farm cases
never do.

## Reading the table

One row a run; times are minutes of the record from the run's first world event (at `--speed 10` a record minute is
ten of the farm's).

| column | what |
|---|---|
| min | the record's span |
| proj | materializations written |
| stocks R, flows R, loops R | true ones matched by what was written / true ones (`dynscore`: a stock by its series, r >= 0.9; a flow by its ends; a loop by its sensor and valve; aws: a loop by the event types that show its controller, its period and lag) |
| sign | the share of matched loops with the truth's sign |
| setp err | the largest matched loop's setpoint error |
| lag x | the matched loop's lag over the truth's (in record seconds) |
| t proj, t stock, t stocks | the first materialization written, the first stock written, every target stock written |
| t loop prop, judged, wr | a target loop's first proposal, the judge's first verdict on it, its writing |
| made, acc, refused, failed, superseded, reverted | model changes made, and steps of them (`ergostat.model-change`, `ergostat.pipeline-change`) |
| unexpl end | the share of the last tenth's world events no materialization written by then reads (nor a records part counts) |
| runs/sim h, cpu s/sim h | the modelling template's block runs, and the engine's CPU (all of it), per simulated hour |
| pass | every target met (below the table, each failing run's blockers, in words) |

The JSON row (`--rows`) has the rest: `dyn` (dynscore's whole summary: precision, conservation, decoys, cascades),
`loops` (each matched loop's sign, setpoint, lag, rung, when written), `timeline` (each materialization, stock, flow and
loop, with a loop's verdict and why), `friction` (final states, the commonest reasons for each refusal or failure, the
structure items turned down or unexpressed and why), `coverage` (the curve over the run), `cost`, `blockers`, and
`detail` (what was matched to what, and every part written).

## The cases

| case | streams | truth | targets |
|---|---|---|---|
| `farm` | examples/modelling3-farm (`farm_stream.py`), 10x | its `truth.json` (states and laws), laid on the run's own record | both stocks and the dispatcher's loop written; its sign right, setpoint within 2, lag within x2 |
| `dyn-workqueue`, `dyn-autoscale`, `dyn-inventory`, `dyn-accounts`, `dyn-fulfil`, `dyn-farm`, `dyn-lagged` | the dyngen case (`dynstream.py`, one daemon a source), 60x | its `dynamics.json`, laid on the run's own record event by event | every stock (not dormant) and every loop written, signs right, lags within x2 |
| `aws` | examples/aws-sim's ten streams (speed 1) | `loops.yaml` (9 controllers; no stock series) | the ReplicaSet's and the HPA's loops written (phase A of the handover) |
| `aws-two-spike` | the same; its replay's recording `awsrec.py --recipe two-spike` (rounds 1 to 10's; `aws` replays `loops-act` since round 10E) | the same | the same |

A truth's times are in the case's own seconds; the run's `--speed` scales them to the record's.

## Adding a case

1. **Its truth**, in the common form (`truth.py`'s docstring): the true stocks as `{type, state}` of an object kind,
   the flows as the event families that count them, the loops (sensor, setpoint, what they act on, sign, lag), the
   decoys; and how to tell each event's object and state (by its type, `objects.kinds`, or event by event,
   `objects.records`). Write an adapter beside `farm`, `dyn` and `aws_loops` if it comes from a file of its own.
2. **Its model folder**: a `Case` in `cases.py` (`kind`, default speed and minutes, `setup` writing the streams as
   daemons and `modelling3` with `accept: all`; `recording` for `--replay`).
3. **Its targets**: what must be written (stocks, loops), and the tolerances.
4. A test in `tests/test_e2e_bench.py` that its truth laid on its own events is what it says.

## Before (2026-12-03, main at e0ff6c0a1, live on the host, AI off)

The numbers the modelling work must beat. The first three are this bench's own runs (`e2e.py run`, 20 minutes
each, the three at once); the rest are earlier live runs left in a scratch folder, scored read-only (the farm at
`--speed` 4 for 15 minutes and at 10 for 33; aws-sim twice, about 15 minutes each, with no CPU measure).

| run | case | min | proj | stocks R | flows R | loops R | sign | setp err | lag x | t proj | t stock | t stocks | t loop prop | t loop judged | t loop wr | made | acc | refused | failed | superseded | reverted | unexpl end | runs/sim h | cpu s/sim h | pass |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| farm-live1 | farm | 20.1 | 1 | 0/2 | 0/5 | 0/1 | - | - | - | 0.7 | - | - | - | - | - | 9 | 3 | 1 | 0 | 3 | 0 | 0.041 | 31.1 | 127 | fail |
| wq-live1 | dyn-workqueue | 20 | 3 | 2/5 | 4/8 | 0/1 | - | - | - | 6.3 | 17.4 | - | - | - | - | 12 | 6 | 1 | 0 | 1 | 0 | 0 | 4.8 | 20.9 | fail |
| aws-live1 | aws | 20.1 | 8 | - | - | 0/9 | - | - | - | 0.3 | - | - | - | - | - | 27 | 6 | 11 | 2 | 3 | 0 | 0 | 404 | 2930 | fail |
| farm-check | farm | 15 | 1 | 0/2 | 0/5 | 0/1 | - | - | - | 1.5 | - | - | - | - | - | 2 | 1 | 0 | 0 | 0 | 0 | 0.279 | 148 | - | fail |
| rk-live | farm | 32.8 | 1 | 0/2 | 0/5 | 0/1 | - | - | - | 0.7 | - | - | - | - | - | 10 | 4 | 2 | 0 | 4 | 0 | 0 | 25.8 | - | fail |
| aws-m3 | aws | 15 | 12 | - | - | 0/9 | - | - | - | 0.3 | - | - | - | - | - | 25 | 12 | 1 | 50 | 0 | 0 | 0.884 | 1571 | - | fail |
| aws-m3b | aws | 16 | 9 | - | - | 0/9 | - | - | - | 0.2 | - | - | - | - | - | 13 | 4 | 2 | 3 | 0 | 0 | 0.907 | 1490 | - | fail |

**What blocks each case, in plain words:**

- **farm** (no stock nor loop written in 20 minutes at 10x): the materialization is written at 0.7 minutes and its stocks
  drafted at 1.0, but that change sat under test for 10 minutes and was superseded at 12.0, the moment it could have
  passed, because the materialization had been healed (job.failed added) at 8.1 since it was made ("items.job edited since
  it was made"). The next stocks draft was made at 16.1 and needs its own 10-minute hold-out, so nothing lands within
  20. The dispatcher's loop waits for those stocks all run long. The same in the 33-minute run at 10x (four stocks
  drafts, each superseded, the last "recorded without what it is about") and at 4x (its one draft still under test at
  15).
- **dyn-workqueue** (at 60x: 3 materializations, 2 of 5 stocks, 4 of 8 flows, no loop): the work items' stocks (waiting,
  in service) are written at 17.4 minutes and match by series, with their flows conserving exactly; the agents'
  stocks are drafted four times from 9.0, each revised or superseded as the agent materialization changes under them, and
  the newest is under test at 18.9. The staffing loop is found but waits for an agents' flow (rostered to called)
  that is never written.
- **aws** (phase A: no loop found at all in 20 minutes, nor in the two earlier runs): 8 materializations and the records
  are written (the share of events unexplained falls to 0 by the end), but no stocks change passes (the HPA's and the
  versions' drafts are revised and held out again at 12.3 and 14.3), and the structure finder records no loop at all,
  not even one waiting for its stocks: nothing yet reads the ReplicaSet's or the HPA's events as a controller's. The friction is the HPA materialization widened and refused ten times in
  three minutes ("no reason with evidence ergostat can check").

**Replayed** (after replay mode landed, the same main): the farm's first 45 simulated minutes, `--replay
--minutes 45`, in under 5 minutes of wall time. Unlike the live run at 10x, both stocks are written at 16 minutes and
match by series (3 of 5 flows: no failed or cancelled job yet when its materialization was drafted), and the dispatcher's
loop is proposed at 31 and still under the judge's test at 45 (it needs 12 decisions the backlog did not cap): the
difference from the live 10x run: here no change healed the materialization while its stocks were under test, so the stocks' change passed its 10-minute hold-out at 16 instead of
being superseded.

| run | case | min | proj | stocks R | flows R | loops R | t proj | t stock | t stocks | t loop prop | made | acc | unexpl end | runs/sim h | cpu s/sim h | pass |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| farm-replay1 | farm | 44.9 | 1 | 2/2 | 3/5 | 0/1 | 5.2 | 16 | 16 | 31 | 5 | 3 | 0.04 | 252 | 1056 | fail |

Cost: aws-sim is the heavy one (404 template block runs and about 2,900 CPU seconds a simulated hour, the engine and
its ten streams together), against 31 and 127 for the farm at 10x and 5 and 21 for the workqueue at 60x (per
simulated hour: the faster the stream, the less each simulated hour costs).

## After (2026-12-04, main at c5d291ad7, the host)

| run | case | how | min | stocks R | flows R | loops R | superseded | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| farm-r-base | farm | replay, before the retention fix | 59.8 | 2/2 | 3/5 | 0/1 | 0 | 370 s | 1036 | fail |
| farm-r3 | farm | replay | 59.9 | 2/2 | 3/5 | 1/1 (sign right, setpoint 0 off, lag x1) | 0 | 98 s | 121 | PASS |
| farm-live3 | farm | live 10x | 20.1 | 0/2 | 0/5 | 0/1 | 0 | 20 min | 37 | fail |
| wq-live2 | dyn-workqueue | live 60x | 20 | 4/5 | 6/8 | 0/1 | 0 | 20 min | 9.4 | fail |
| wq-r1 | dyn-workqueue | replay, 20 simulated hours | 1198 | 4/5 | 6/8 | 0/1 | 0 | 17 min | 51 | fail |
| aws-r1 | aws | replay of the batch recording, stopped | 33.1 | - | - | 0/9 | 0 | 13 min | 1484 | fail |

What changed: a run's VictoriaMetrics keeps a century (a 7-day one dropped every reading of a recording months back:
no loop could be judged in a replay); a change that only counts a materialization is carried over another that widens it,
and redrafted, held out since it was made, when found again there fitting nothing; one stocks draft a materialization at a
time under the judge; templates and model files parsed by libyaml; modelling3's sensors served by daemons (a replay
runs them, its clock waiting for each answer); aws-sim's recording from its batch mode; two kinds of object named
alike told apart by their own uids; dyninfer reading a family the model's materializations take as several kinds as those
kinds (the ReplicaSet controller's loop on running pods is found offline on the batch's first 20,000 events).

What blocks each case now:

- **farm, live at 10x**: nothing is superseded, but the stocks change stays undecided all run ("66% (bound -326% to
  459%; 0.388 → 0.13)"): its counted flows do not replay the stock's readings exactly at 10x (they do in a replay and
  at 1x, "1 → 0"); the stock's readings look late against the record at that speed.
- **dyn-workqueue**: the agents' stocks (agents_on) are written but not following the truth (r < 0.9), and the staffing
  loop is never found in the replay (the live run at 60x found it, waiting for a flow).
- **aws**: the structure finder's search spends its whole 60-second wall-time budget on every run, and runs nearly
  every minute (a written change makes it due), so a replay goes at about 2x; 33 minutes held no loop structure yet.

## After (2026-12-04, main at ca666c239, the host)

| run | case | how | min | stocks R | flows R | loops R | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| aws-base | aws | replay --serial, main at a9519066b | 30.1 | - | - | 0/9 | 724 s | 1471 | fail |
| aws-after2 | aws | replay --serial, the work budget | 30.1 | - | - | 0/9 | 322 s | 654 | fail |
| aws-120a | aws | replay | 120 | - | - | 0/9 | 1149 s | 592 | fail |
| farm-r5 | farm | replay | 59.9 | 2/2 | 3/5 | 1/1 (sign right, setpoint 0 off, lag x1) | - | 73 | PASS |
| farm-live5 | farm | live 10x | 20.1 | 2/2 | 5/5 | 1/1 (sign right, setpoint 0.01 off, lag x1) | 20 min | 27 | PASS |
| wq-r5 | dyn-workqueue | replay, 20 simulated hours | 1198 | 4/5 | 6/8 | 0/1 | 855 s | 43 | fail |

What changed: the joint search's budget is work, not wall seconds (a build 100 units, a score one, 6,000 a pass; ten
minutes of wall time a ceiling), and a challenger that changes nothing is never tried: a replay's pass stops at the
same move on any machine, and aws-sim's passes take some 20 s, not 60. The judge never judges a change on modelling's
own stocks. The search never keys by a time, nor takes a family modelling2 turned away. The healer never adds a
family of readings as a kind of event. dyninfer reads the record's clock from lifecycles only (aws-sim's was read 77
times too fast). A fitted stocks change carried over a widening is redrafted afresh (the farm at 10x).

What blocks each case now:

- **dyn-workqueue**: the joint search still keys a materialization by the depth gauge's value and the depth each staffing
  decision logs (`value`), taking the controller's records into it (no verdict of modelling2's covers those families);
  offline, without it, the staffing loop is found. agents_on: the agent's states include its items' started and done
  (the item events name the agent), so the agents on shift are on + started + done; no stock is drafted over the
  phase its objects cycle within.
- **aws**: stage 1 finds a loop on the ReplicaSet's records over two hours of the replay (offline), but the joint
  search's moves (re-keys) and its inner hold-out lose it; the Deployment and pod-ip materializations still take event
  kinds as states (modelling2's draft).

## After (2026-12-04, round 3, the host, replays)

The same replays before (github main at 6530510f4) and after each fix, on the host, AI off, each its own home and
VictoriaMetrics. The workqueue's 20 simulated hours, aws-sim's first 120 minutes of the batch recording, the farm's
60.

| run | case | code | stocks R | flows R | loops R | t loop prop / wr | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| wq-base | dyn-workqueue | main | 4/5 | 6/8 | 0/1 | - / - | 916 s | 45.5 | fail |
| wq-a1 | dyn-workqueue | + the gauge never a key | 4/5 | 6/8 | 0/1 | 656 / - (on the roster) | 1369 s | 68.4 | fail |
| wq-a2 | dyn-workqueue | + the agents' phase | 5/5 | 7/8 | 0/1 | 694 / failed (missing feedback) | 872 s | 43.2 | fail |
| wq-a10 | dyn-workqueue | all of round 3 | 5/5 | 7/8 | 1/1 (sign right, setpoint 0 off, lag x2.7) | 759 / 931 | 941 s | 47.1 | fail (lag only) |
| aws-base | aws | main | - | - | 0/9 | - / - | 2150 s | 1092 | fail |
| aws-a9 | aws | round 3 but the last draft fix | - | - | 0/9 (the ReplicaSet loop found, waiting) | - / - | 1393 s | 715 | fail |
| farm-a10 | farm | all of round 3 | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39 | 84 s | 92.6 | PASS |

No regression: dynbench (dyn-tuning, names, time split) the same line for line; the search on dyn-tuning the same
scores (stocks R 0.78, flows R 0.73, loops R 0.48) with loops P 0.64 to 0.77 and 15% less time a case; modelling2 on
tuning the same (key 0.82, ev F1 0.95). The farm's replay passes throughout (its loop now proposed at 17 minutes,
not 23, and written at 39, not 42).

What changed:

- **A whole number read again and again never keys a materialization** (`search/materializations.py`): one read fewer than 20
  times in its family is not taken as a name yet; one that repeats over a small range from nought or one, most of it
  taken, counts something; one whose readings move as a level does (von Neumann's ratio under 1) is a level. The
  workqueue's depth gauge, read every 15 minutes, was keyed with the depth each staffing decision logs by a record of 9
  to 19 readings, and that materialization took the controller's records.
- **A phase its objects cycle within** (`dyninfer/record.phase`): the agent materialization takes the item events naming
  the agent (each item started and done once, each agent again and again); the states only those set (started, done)
  are the agent's activity in the phase it came on in. One stock over on, started and done (`agent-on-done-started`,
  `state: [on, done, started]`), its flows sensed by the materialization's own states (`entering: on, from: called`, one a
  way in where there are several). agents_on follows the truth (r 0.95 with no `off` in the materialization, 1.0 with it).
- **The search keeps the model's kinds of event** (`search/system.Context`): it dropped the kinds the model's
  materializations fold a family into, so the ReplicaSet records (a kind of the watch stream) were no family in any search,
  and stage 1's loop on them was lost whatever the search changed. And a loop stage 1 finds that the search's result
  lacks is kept (`search.keep_loops`: the changes that lost it left out).
- **A loop's sensor is never an echo of its decisions** (`dyninfer/loops`): a stock its valves fill (at once or after
  a delay: the agents on shift) that its decisions rise with, one they drain that its decisions rise as it falls, and
  one only its own valves move once it decides (the roster) are what it acts on. The workqueue's loop went to the
  roster, then to the agents on shift; it is on the waiting items now.
- **Its decision a number its records carry** (`dyndraft.decided_field`, `loopjudge`): the staffing decision's
  desired count, fitted and judged as it is; its calls (5 in 20 hours) say nothing held out. Not a number equal to
  what its valves moved (an amount, capped as they are), nor the level it senses one for one (what it read).
- **Its feedback declared** (`affects:` on the observed block) where its valves move other stocks than the one it
  senses (calls, then agents on, then items taken): `check` found missing feedback and failed the loop.
- **A loop never waits for a valve whose materialization's stocks cannot be said** (an attribute log): it is drafted on its
  other valves.
- **Incremental builds** (`structure.gauged`'s memo, one a search): each family's terms and each reading's selection
  are kept across a search's builds (two thirds of a build on aws-sim: 16.8 s to 4.8 s for every build after the
  first); aws-sim's searches over its 28 passes a median of 16.4 s (at most 432) before, 4.3 s (at most 49) after; CPU a simulated hour 1092 to 715, wall 2150 to 1393 s.

What blocks each case now:

- **dyn-workqueue**: the staffing loop is written with its sign and setpoint right, its lag 3669 s against the truth's
  1350 s: the sensor's lag fitted on 50 decisions at the 759th minute is 2400 s (on the whole 20 hours it is 900 s,
  within x2). More record, or the lag judged and refitted when written, would pass it.
- **aws**: the ReplicaSet controller's loop is found by the structure finder in the engine (on `pod-ip`'s target
  state, sign -1, setpoint 50), and waits for the pod-ip stocks, which the judge fails ("the scaled error rises by
  88081%"): modelling2 drafts pod-ip (and the Deployment) with their kinds of event as states (`pod`, `target`), set by
  every watch MODIFIED, so their flows do not conserve. The next fix: modelling2's drafts with no state, or the state
  a field of the object says (a pod's phase), where the kinds of event are re-reads of one object; then the per-
  Deployment loop (spec.replicas the setpoint the HPA hands it).

## After (2026-12-04, round 4, the host, replays)

Before is github main at 10b71ae72 (the workqueue's row is round 3's wq-a10, the same code and recording); after is
this round's code. Each run had its own home and VictoriaMetrics, AI off, and ran from a snapshot of the tree it was
started on.

| run | case | code | stocks R | flows R | loops R | t loop prop / wr | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| wq-a10 | dyn-workqueue | main | 5/5 | 7/8 | 1/1 (lag x2.7) | 759 / 931 | 941 s | 47.1 | fail (lag only) |
| wq-a3 | dyn-workqueue | round 4 | 5/5 | 7/8 | 0/1 (proposed on item-started, never judged) | 723 / - | 1237 s | 61.6 | fail |
| aws-base | aws | main | - | - | 0/9 (ReplicaSet loop waiting for pod-ip's stocks) | - / - | 1440 s | 737 | fail |
| aws-a2 | aws | round 4 | - | - | 0/9 (pod-ip's stocks written at 51; the loop now has no setpoint) | - / - | 1453 s | 744 | fail |
| farm-a3 | farm | round 4 | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39 | 86 s | 89.3 | PASS |
| farm-live-a3 | farm | round 4, live at 10x (20 min) | 2/2 | 5/5 | 1/1 (setpoint 0.05 off, lag x1) | 18 / 19.2 | 20 min | 24 | PASS |

No regression on the other benches. dynbench (dyn-tuning) is the same line for line except that autoscale-103's
loops go from 1/2 to 2/2. The search on dyn-tuning keeps stocks R 0.78, flows R 0.73 and lag 0.88, and gains loops
P 0.77 to 0.80, loops R 0.48 to 0.50 and cascades 2/6 to 3/6. modelling2 on tuning is the same (key 0.82, ev F1 0.95,
states 0.61). The farm's replay passes as it did.

What changed:

- **A lag the fit cannot tell apart is said at its shortest** (`dyninfer/loops._shortest`). A loop's lag is the
  shortest lag whose out-of-sample R² is within reach of the best. "Within reach" is a tenth of the best (as before),
  or, on a weak fit of few decisions, the noise of sampling alone, `(1 - best) / sqrt(n)`, whichever is wider. The
  workqueue's PI staffing level fits about alike at every lag (R² 0.15 at 0 s and 0.21 at 3600 s on 47 decisions), so
  the old rule picked 2400 s. A sensor's strength is its best lag's R² (`_r2`), so a flat fit never loses its loop by
  being said at a shorter lag.
- **A written loop's lag is refitted as the record grows** (`dyndraft.refit_lag`, `modelling3.find`). Each pass,
  dyninfer keeps each controller's sensors with the lag and the loop lag on each (`loops.sensor_lags`). A loop
  modelling3 wrote whose lag on the sensor it was written with has moved by a quarter or more is said again: its
  structure item's words, and a change of words to its block's description (judged as wording, by check). This
  happens even when the newest pass prefers another sensor. Offline, on the workqueue model as written, the refit at
  minute 931 says 1269 s against the truth's 1350 s (it was written with 3669 s).
- **Arrivals from outside are counted apart from the moves in** (`dyndraft.stock_drafts`). A flow of a materialization's
  objects arriving in a state that other flows also move objects into is sensed with `from: outside`. Before, it
  counted every entry, so each move was counted twice. On aws-sim, pod-ip's stocks failed on main at minute 81 (the
  scaled error went from 0.06 to 53). Now they pass at minute 51 (0.0756 to 0) and are written.

What was tried and left out: a modelling2 rule that drafts a kind of event that re-reads its object (a watch's update)
with the status field it carries as its state, never its kind (a pod's `data.type`, a target's `data.state`). On the
modelling2 tuning suite, states fell from 0.61 to 0.41 and finished from 0.55 to 0.45 (overlap, logtext, mix,
longlife), with aws-6 unchanged. On aws-sim it could not have helped anyway: pod-ip is drafted at minute 0.3 from the
watch's first listing, when every address has one pod event and one target event. In the first 30 minutes of the
batch only one address has two events of a kind.

What blocks each case now:

- **dyn-workqueue**: this replay's finder ran at minute 723, not 759. Stage 1 then prefers item-started (items in
  service, which the agents it calls in fill) at R² 0.24 over item-arrived. The old lag rule makes the same choice
  offline at 723, so this is the pass's timing, not this round's change. That loop's decisions held out have skill
  -0.54 on 31 decisions, so the judge waits for 48 and the loop is never written in 20 hours. Next: tell item-started
  apart as what the decisions fill (the agents on shift take the waiting items: `affects`, not a flow), or fail a loop
  whose held-out skill is clearly below a controller that ignores its level before 48 decisions. The refit then
  carries the written lag, as shown offline.
- **aws**: the ReplicaSet loop's sensor stock is in the model now. The loop is unexpressed: "no setpoint: none within
  the levels seen (its action crosses 0 at -13.7)". Its sensor, pod-ip's target, is still the kind of a re-read event
  (pod-ip mixes a pod and its load balancer target under one address). Its setpoint is each Deployment's
  spec.replicas, handed by the HPA. Next: modelling2 redrafts a materialization that drifts under its bars (pod-ip keys 20%
  of its events) with its states from the record it has by then; the per-Deployment loop with the setpoint handed
  (the cascade from the HPA).

## After (2026-12-04, round 5, the host, replays)

Before is github main at 8570c288d; after is this round's code (the workqueue's fix alone: `a`; with modelling2's
redraft: `f`, the code pushed, 41605c7c2 and 8c6c6aafe). Each run had its own home and VictoriaMetrics, AI off, and
ran from a worktree of the commit named. The workqueue ran twice each way (its finder's timing varies run to run).

| run | case | code | stocks R | flows R | loops R | t loop prop / wr | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| wq-b1 | dyn-workqueue | main | 5/5 | 7/8 | 0/1 (proposed on item-started, never judged) | 723 / - | 1379 s | 69.2 | fail |
| wq-b2 | dyn-workqueue | main | 5/5 | 7/8 | 0/1 (the same) | 723 / - | 1377 s | 69.0 | fail |
| wq-a1 | dyn-workqueue | the one-hop echo | 5/5 | 7/8 | 1/1 (sign right, setpoint 0 off, lag x1.61) | 759 / 931 | 1156 s | 57.8 | PASS |
| wq-a2 | dyn-workqueue | the one-hop echo | 5/5 | 7/8 | 1/1 (sign right, setpoint 0 off, lag x1.61) | 759 / 931 | 1150 s | 57.6 | PASS |
| wq-f1 | dyn-workqueue | round 5 | 5/5 | 7/8 | 1/1 (sign right, setpoint 0 off, lag x1.61) | 759 / 931 | 1284 s | 62.1 | PASS |
| wq-f2 | dyn-workqueue | round 5 | 5/5 | 7/8 | 1/1 (sign right, setpoint 0 off, lag x1.61) | 759 / 931 | 1283 s | 62.0 | PASS |
| aws-b1 | aws | main | - | - | 0/9 (no loop found) | - / - | 1516 s | 777 | fail |
| aws-a1 | aws | round 5 (with the lag rule left out) | - | - | 0/9 (the ReplicaSet records' loop found at 48, no setpoint) | - / - | 2142 s | 1101 | fail |
| aws-f1 | aws | round 5 | - | - | 0/9 (the same loop found at 48, no setpoint) | - / - | 2103 s | 1086 | fail |
| aws-a1L | aws | round 5 (with the lag rule left out), all 240 minutes | - | - | 0/9 (the same, still no setpoint at 240) | - / - | 4718 s | 1209 | fail |
| farm-b1 | farm | main | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39 | 89 s | 100 | PASS |
| farm-f1 | farm | round 5 | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39 | 105 s | 108 | PASS |

No regression on the other benches: dynbench (dyn-tuning) line for line the same, the search on dyn-tuning the same
scores (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50, cascades 3/6), modelling2 on tuning the same (key
0.82, ev F1 0.95, states 0.61, finish 0.55).

What changed:

- **A stock the work of what a controller fills moves, one hop on, echoes it** (`dyninfer/loops.taken`, and the
  search's sensor screen, `search/proposers.screen`). Round 3 kept a loop's sensor off what its valves fill and what
  those objects go on to by flows; the items in service are filled by another materialization's flow (waiting to started),
  whose events are the agents' own work: each item's `started` is a state the agent materialization borrows within its
  phase (`record.phase`, the `on+done+started` stock the staffing calls fill). A flow whose moves are mostly such
  events fills what it enters one hop on, and is said so. The waiting items it drains are not taken: they are what
  the agents are called in for. At minute 723 the finder now finds no loop (the waiting items fit R² 0.19, under 0.2);
  at 759 it proposes the loop on the waiting items, written at 931 (6 replays of 6: these four and two with the lag
  rule below that was left out).
- **A drifting materialization drafted again from the larger record** (`modelling2.in_shadow`, `draft_candidates`,
  `write_all`). modelling2's healer already marked aws-sim's `pod-ip` (and `k8s`) drifting with no repair
  (`reinfer`), but the redraft never landed: its drafts from the larger sample (the pods keyed by name, the load
  balancer targets keyed by their address with their own lifecycle) were each turned away as a duplicate of the very
  materialization they redraft, or for taking no unexplained event (its events are explained, by the one it replaces).
  Now a draft taking a drifting materialization's events is its redraft: a new version beside it, cited by its drift (the
  judge's `drift:` evidence). And the stocks, flows and goals modelling inferred on the old one no longer make that
  change the owner's (they are drafted again on the new one; a part you declared, a dashboard or a page still does).
  On aws-sim the pods are written at 45.6 minutes in both runs (`pod`, keyed by name: the Pod watch events and the
  kubelet's Events about it, beside `k8s`, which keyed them with the metrics), and in one run the load balancer
  targets at 36.1 (`target`, keyed by address, apart from `pod-ip`). The ReplicaSet records' loop is found in both (at
  48 minutes; never in the run before, though round 4's run found it too, so that may be timing).
- Tried and left out: a written loop's lag lengthened only once the newest pass rules the written lag out (twice the
  sampling noise below its best). The staffing level's fit is flat (R² 0.12 to 0.22 at every lag on 48 decisions),
  so its refitted lag wanders from pass to pass (3069, 1269, 2169, 4869, 2169 s in one run; 3069, 1269, 510, 2169 s in
  another), and the loop's lag partly with the actuation estimate, which moves too. Both runs ended at 2169 s (x1.61,
  within the target) with or without it: no measured gain, so not kept.

What blocks each case now:

- **dyn-workqueue**: passes, its lag x1.61 by the last pass's refit. The lag is weakly determined (a PI controller on a
  15-minute gauge, R² about 0.2 at every lag), so a run ending between two refits could see x3.6 (4869 s). Next: refit
  the loop's lag on its sensor lag alone (the actuation estimate moves the words too), and say a lag the fit cannot
  pin as a range.
- **aws**: the pods are their own materialization now, but drafted with no state (the `full` variant's state is the pod's
  phase, which a DELETED watch event still says is Running, and the kubelet's Events about a pod carry none; the
  `kinds` variant takes every kind of event as a state, its order scrambled by the Events), so no stock counts the
  live pods and the ReplicaSet loop senses something else (its action crosses 0 at -436: no setpoint). Next: a
  materialization's state from its own lifecycle events alone (the kind its objects all end with, a watch's DELETED, its
  end; events of another kind naming it leave the state as it was), then the live pods as the ReplicaSet loop's
  sensor; then its setpoint, each Deployment's spec.replicas, handed per object (`handed_values` matches values
  across families without keys, so four Deployments interleaved never match), which is item 3, the per-Deployment
  loop with the HPA setting spec.replicas: not started.
- The cost: aws-sim's engine CPU a simulated hour rose from 777 to 1101 s (15 materializations written, against 10: the
  redrafts beside the drifting ones, which stay while their stocks read them).

## After (2026-12-04, round 6, the host, replays)

Before is github main at 88848cc4f (round 5's `f` rows: the same code). After is this round's code, measured on
snapshots of it as it grew (`A`: the lifecycle states, the pooled lag refit and the cleanup's retire; `B`: with the
values handed object by object; `C`/`D`: the end said by a field's value, the variant kept within a bit an object;
`E`: what was pushed, b9e19f7d9 and 91c307d85). Each run had its own home and VictoriaMetrics, AI off, from a worktree
of the snapshot. aws-sim's first 120 minutes of the batch recording, the workqueue's 20 simulated hours (twice), the
farm's 60.

| run | case | code | stocks R | flows R | loops R | t loop prop / wr | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| aws-f1 | aws | main | - | - | 0/9 (no setpoint, crosses 0 at -416) | - / - | 2103 s | 1086 | fail |
| aws-A1 | aws | A | - | - | 0/9 (no valve in a materialization: pod-ip's stocks never written) | - / - | 1798 s | 948 | fail |
| aws-B1 | aws | B | - | - | 0/9 (the same) | - / - | 1841 s | 968 | fail |
| aws-C1 | aws | C | - | - | 0/9 (the same) | - / - | 1581 s | 846 | fail |
| aws-D1 | aws | D | - | - | 0/9 (no setpoint at its last pass, -416) | - / - | 1723 s | 899 | fail |
| aws-E1 | aws | E | - | - | 0/9 (the same) | - / - | 2047 s | 1062 | fail |
| aws-a1L | aws | round 5, all 240 minutes | - | - | 0/9 (no setpoint at 240) | - / - | 4718 s | 1209 | fail |
| aws-E240 | aws | E, all 240 minutes | - | - | 1/9 (the ReplicaSet records' loop, sign right, setpoint 43 handed by the Deployments) | 95 / 177.5 | 4058 s | 1045 | fail |
| wq-f1, f2 | dyn-workqueue | main | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1284 s | 62.1 | PASS |
| wq-A1 | dyn-workqueue | A | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 982 s | 49.4 | PASS |
| wq-C1 | dyn-workqueue | C | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1029 s | 51.6 | PASS |
| wq-D1, D2 | dyn-workqueue | D | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1057 s | 53.2 | PASS |
| wq-E1, E2 | dyn-workqueue | E | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1041 s | 52.6 | PASS |
| farm-f1 | farm | main | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39 | 105 s | 108 | PASS |
| farm-B1 .. E1 | farm | B to E | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39.1 | 84 to 96 s | 88 to 105 | PASS |

No regression on the other benches (E): dynbench (dyn-tuning) line for line the same; the search on dyn-tuning the
same scores (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50, cascades 3/6, bits 7783); modelling2 on tuning
key 0.82 and ev F1 0.95 the same, states 0.61 to 0.65 (aws-6: 6 to 8 states right), finish 0.55 to 0.53 (aws-6: 5 to 4
of 8). Two drafts of the rules were measured and changed before E: events naming the object left stateless whatever
they were (states 0.59, numeric-101 and logtext-101 lost their states: now only events that carry their own name in
the materialization's key field), and the variant tie for every candidate (the search's inventory-103 lost a stock: now
only for a state field its lifecycle ends).

What changed:

- **An object's state is its own lifecycle** (`projinfer/infer.own_kinds`, `end_value`; `draft.candidate`). The
  kinds of event keyed by the path most of the lifecycle is keyed by are the objects' own; another kind that carries
  its own name in that field and names ours in another (a kubelet Event: its `metadata.name`, our pod in
  `involvedObject.name`) sets no state. A kind of their own that ends their lives (once an object, last in nine of
  ten, never first: the watch's DELETED) is their end, `set('deleted')`, though its phase says Running; where the watch
  is one kind, the end is a field's value said in the state (`'deleted' if data.type == 'DELETED' else
  data.object.status.phase`). Such a state field is kept over the other variants within a bit an object held out.
  Offline on aws-sim's sample at 120 minutes the pod is drafted Pending, Running, deleted and validated (it lost to
  the kinds of event by 0.6 bits in 170,000); at 44 minutes too.
- **Handed values object by object** (`dyninfer/loops.handed_by_object`, `handed_series`; `record.words`). Offline on
  aws-sim's model at 120 minutes: the ReplicaSet records' spec.replicas handed by the Deployments' (keyed by app and
  name, 29 of 35 equal), the loop's setpoint 43 (their sum's median) where it had none.
- **A written loop's lag refitted on its sensor lag alone, pooled** (`dyndraft.lag_seen`, `refit_lag`,
  `modelling3.find`). Offline over the workqueue's passes from 760 to 1198 minutes: 3669, 1269, then 2169 s, held
  (x1.61); the old rule said 510 (a surrogate pass), 4869, 3069 in turn. The replays end at x1.61 as before.
- **A superseded materialization goes with modelling's own parts on it** (`modelling2.moved_parts`, `_removal(also=)`),
  once its new version has stocks of its own and nothing else reads them.

Causes, and what blocks aws now:

- **The pods are drafted from the 34th minute's sample**, written at 44.5 after the judge's hold-out: there the Pod
  watch events are split by phase into separate candidates, the running pods' one class (Running, DELETED among it,
  not split by type), so the pod is written with one state (`running`) and its later kinds (Pending) are added by
  merges and heals with none: no stock. The lifecycle fix applies to any draft from a sample holding both phases (120
  minutes, 44 minutes) but no redraft follows once `pod` is written and healthy. Next: a written materialization whose
  state field (or field end) a redraft would add, redrafted as a new version (`breaking_of`), not left at one state.
- **The ReplicaSet loop's setpoint** is found offline at 120 minutes by both stage 1 and the search, but in the
  120-minute replays the last structure pass (the record grown by a quarter) came before enough ReplicaSet records
  were in its training part (eight, over two Deployments), so they end with the old words ("crosses 0 at -416"). In
  the 240-minute replay it is proposed at 95 minutes and written at 177.5, its setpoint 43 (the Deployments'
  spec.replicas summed, object by object), sign -1: the first aws loop written. Its sensor is pod-ip's target (the
  load balancer's targets, about the live pods), not the pods (no pod stock: above), its period read as 1 s (the
  records' shortest gap, two records a pass), and the bench matches it by its type (k8s.watch) to asg-replacement,
  not replicaset (no period or lag to tell them apart): the replicaset target itself still fails. Next: the pods'
  stock as its sensor (the redraft above), its period from its passes, and the HPA's own records as a controller (the
  deployment materialization takes them as its states).
- **The CPU**: 846 to 1062 s a simulated hour (12 to 15 materializations) against 1086 (15): it follows how many pod
  versions the run's trajectory writes, not the cleanup's retire, which never fired on aws-sim (the new `pod` has no
  stocks of its own, so `pod-ip`'s parts cannot move to it).

## After (2026-12-04, round 7, the host, replays)

Before is github main at 3412ab2ca (round 6's code, `base`). After is this round's code, measured on snapshots of it:
`P`, the period read from a controller's passes and used for its fit too; `L`, `P` with a written materialization of one
state drafted again with its lifecycle (modelling2); `N`, what was pushed: the passes' period said (the loop's period
and the half period in its lag) while its decisions are fitted as before. Each run had its own home and
VictoriaMetrics, AI off, from a worktree of the snapshot, five or six at once on the host (so the wall times are
longer than round 6's). aws-sim's batch recording, the workqueue's 20 simulated hours, the farm's 60 minutes.

| run | case | code | stocks R | flows R | loops R | t loop prop / wr | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---:|---|---:|---:|---|
| aws-base | aws | main | - | - | 0/9 (proposed at 95 on pod-ip-target, "lag 4s, every 1s"; one decision held out by 120) | 95 / - | 2152 s | 1115 | fail |
| aws-P1 | aws | P | - | - | 0/9 (proposed at 85 on instance-pending, sign +1) | 85 / - | 2075 s | 1070 | fail |
| aws-L1 | aws | L | - | - | 0/9 (proposed at 88 on pod-ip-pod; the redraft never fired) | 88 / - | 2033 s | 1051 | fail |
| aws-N1 | aws | N | - | - | 0/9 (proposed at 96 on pod-ip-target, as round 6; one decision held out by 120) | 96 / - | 2134 s | 1104 | fail |
| aws-E240 | aws | main (round 6), 240 minutes | - | - | 1/9 (matched by type to asg-replacement, "every 1s", no lag said) | 95 / 177.5 | 4058 s | 1045 | fail |
| aws-P240 | aws | P, 240 minutes | - | - | 0/9 (proposed at 88 on pod-ip-pod, lag 745 s: no verdict in 150 minutes) | 88 / - | 4742 s | 1228 | fail |
| aws-N240 | aws | N, 240 minutes | - | - | 0/9 (an extra structure pass at 36.98 minutes, before any loop is found, and the run went its own way: the loop proposed only at 132 on pod-ip-target, "lag 31s, every 55s", no verdict by 240) | 132 / - | 4460 s | 1148 | fail |
| wq-E1, E2 | dyn-workqueue | main (round 6) | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1041 s | 52.6 | PASS |
| wq-P1 | dyn-workqueue | P | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1077 s | 53.7 | PASS |
| wq-N1 | dyn-workqueue | N | 5/5 | 7/8 | 1/1 (lag x1.61) | 759 / 931 | 1071 s | 53.7 | PASS |
| farm-E1 | farm | main (round 6) | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39.1 | 91 s | 105 | PASS |
| farm-P1 | farm | P | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39.1 | 100 s | 102 | PASS |
| farm-N1 | farm | N | 2/2 | 3/5 | 1/1 (setpoint 0 off, lag x1) | 17 / 39.1 | 90 s | 94 | PASS |

No regression on the other benches (P, L and N alike): dynbench (dyn-tuning) line for line the same; the search on
dyn-tuning the same scores (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50, cascades 3/6, bits 7783);
modelling2 on tuning the same (key 0.82, ev F1 0.95, states 0.65, finish 0.53).

What changed (N):

- **A controller's period read from its passes** (`dyninfer/loops.passes`, `period(by_passes=True)`). aws-sim's
  ReplicaSet controller moves two ReplicaSets a pass, seconds apart, about once a minute while the HPA rescales, at two
  phases of the minute (right after the HPA's pass and on its own tick), so no one phase holds and the period fell back
  to the records' shortest recurring gap: 1 to 2 s ("every 1s", its lag's half period 0.5 s). The records are grouped
  into passes at the first break in their sorted gaps (a gap four times the one below it, gaps under a second counted
  as one), and the period is read from the gaps between passes: 55 to 65 s on the recording at every cut from 40 to
  240 minutes (the truth: 60). A controller writing one record a pass has no such break and keeps its period.
- **Said, not fitted at.** `P` fitted the decisions at that period too (a pass's records one decision): the sensor the
  ReplicaSet loop was proposed on moved from run to run (instance-pending, sign +1, at 85; pod-ip-pod with a 745 s
  sensor lag at 88), and in the 240-minute run the judge never passed it (0/9 where round 6 had 1/9). So the period
  that fits the decisions is as before (each record a decision), and the passes' period is what the loop says, its
  `period_s` and the half period in its lag: the fits, the bits and the judge's held-out test are unchanged (the
  judge's window is its own, `window_s`). `N` follows round 6's trajectory: the ReplicaSet loop found at 96 on
  pod-ip-target (R² 0.4479, sign -1, the setpoint handed by the Deployments), now "lag 31s, every 55s" where it said
  "lag 4s, every 1s".
- Tried and left out: **a materialization written with one state drafted again with its lifecycle** (`modelling2`: a
  written candidate with one state and no state field nor end, `thin_states`; a draft keyed alike with a state field
  its objects end by, `lifecycle_of`, as its redraft, a new version beside it). Offline on round 6's end state the
  draft is there (`pod`, Pending, Running, deleted, keyed by name) and taken as `pod`'s redraft, but in the replay it
  never fires: by the time the sample holds both phases, `pod-5` (the search's split of `pod`, keyed by name on every
  `k8s.watch`, healed at 48.5) takes the pods' events with the same key, so the draft is its duplicate; and `pod` is
  marked drifting at 66, so no longer written with one state. No measured effect, so not pushed (kept beside the
  round's notes).

Why aws stays 0/9 at 120 minutes, and what blocks it:

- **The ReplicaSet loop cannot be written by 120 minutes on this recording.** The judge passes a loop on 12 of its
  controller's decisions held out after it is proposed. The ReplicaSet controller writes 39 records in the first 120
  minutes, 30 of them between minutes 32 and 70 (the traffic spikes), then one more by 120 (at 110). Proposed at 95
  (round 6 and `N`) or 85 to 88 (`P`), it has one decision held out by 120. It would have to be proposed by about minute 58,
  with its setpoint and a live-pods sensor; at 48 to 63 it is found but follows `deployment-other` (the deployment
  materialization's catch-all state, `kind not in [Deployment, Pod, ReplicaSet]`, entered by the HPA's records each minute:
  R² 0.95, sign +1, an echo of the HPA, not what it senses) with no setpoint (the Deployments' values are matched to it
  from minute 64), and `pod-ip`'s stocks are written only at 73 (proposed at 1, 21, 41: each turned down while the
  pods held still in its 10 minutes held out, its one new finding, `materialization-enters-many-times`, dropping it at once
  instead of waiting for record in which they move).
- **The HPA** decides every minute (four records a minute, about 250 an hour), so it could be written within minutes of being
  proposed, but its records are the deployment materialization's `other` state (and the search's `pod-5` takes every
  `k8s.watch`), so they are no controller's; and as a controller it is the outer loop of a cascade (its
  desiredReplicas handed on as the Deployments' spec.replicas, the ReplicaSet loop's setpoint), which modelling3
  always leaves for the owner: under `accept: all` it would not be written either.
- **The 240-minute runs are not one trajectory.** aws-N1 follows round 6's (and this round's base) pass for pass to
  minute 85 (the same passes over the same event counts; the loop found at 96, the base's at 95, on pod-ip-target
  with the same fit);
  aws-N240, the same code, took a structure pass at 36.98 minutes the others did not (a materialization change timed
  otherwise under the load), 11 minutes before any loop is found, and its model went another way from there (the loop
  waiting at 95 for a part of the model, proposed at 132, no verdict by 240). Its 0/9 against round 6's 1/9 is that
  run's way, not this change (which changes no fit, bit or verdict, only what the loop says); one more 240-minute run
  of each would say how often each way is taken, not run this round (80 minutes each under this load).
- **The bench's match, when it is written**: with "every 55s, lag 31s" the ReplicaSet loop agrees in period and lag
  with both replicaset and hpa (both every 60 s), so it scores 3 against asg-replacement's 2 (round 6's "every 1s",
  no lag, tied asg-replacement at 1 and lost by name); between replicaset and hpa ties still go by name (hpa).

What's next:

1. The loops' sensors: a stock of a materialization that gets no stocks (`deployment-other`, the catch-all state, its
   materialization "1% of its objects ever leave their first state") is never a loop's sensor, nor waited for (at 74 and 80
   the ReplicaSet loop waits for it, and it never comes); then the ReplicaSet loop would be proposed on pod-ip's
   stocks at 74, not 95.
2. A held-out window in which a stock change's stocks never move (pod-ip's at 1, 21 and 41) waits for record in which
   they move whatever new finding it makes (`judge.decide`: `materialization-enters-many-times` drops it at once now), so
   pod-ip's stocks are written at about 50, not 73.
3. The catch-all materializations (`deployment`'s `other`, the search's `pod-5` on every `k8s.watch` keyed by name) keep the
   HPA's records from being a controller and the pods' lifecycle redraft from being taken (its patch is kept with the
   round's notes); the HPA as a controller is the outer loop of a cascade, the owner's to write, so the 120-minute
   target for aws needs either the ReplicaSet loop proposed by about minute 58 (1 and 2) or a decision on outer loops
   under `accept: all`.

## After (2026-12-04, round 8, the host, replays)

Before is github main at 2d1eaf6ad (round 7's code, `base`). The variants, each from a worktree of main with its patch:
`A`, no stock of a materialization whose objects mostly never leave their first state is a loop's sensor (round 7's next
step 1); `B`, a materialization's stocks drafted whole that have not moved in the record held out wait for record in which
they move, whatever new finding they make (next step 2); `C`, `B` and one that moved by less than any noise waits too,
and may then pass on conservation; `D`, the value a ReplicaSet is handed object by object matched on every record read,
not the fit's three quarters; `E`, a loop's decisions held out from the structure finder's cut (what its fit did not
read) rather than from when the change was made; `F` = A+B+C+D+E, `G` = `F` with C's conservation pass; `H`, what was
pushed: A+B+C, the waiting kept to a draft whose every stock is its own (`fresh`), D and E left out. Each run had its
own home and VictoriaMetrics (a free port), AI off, eight to twelve at once on the host, aws-sim's batch recording at
120 minutes, the workqueue's 20 simulated hours, the farm's 60 minutes. "pod-ip wr" is when pod-ip's stocks were
written, "loop prop" when the ReplicaSet loop was proposed and on what (minutes from the first event).

| run | case | code | loops R | pod-ip wr | loop prop | wall | cpu s/sim h | pass |
|---|---|---|---:|---:|---|---:|---:|---|
| aws-base1 | aws | main | 0/9 | 73 | 95, pod-ip-target | 2201 s | 1135 | fail |
| aws-A1, A2 | aws | A | 0/9 | 73 | 80, pod-ip-pod | 1994, 1998 s | 1036, 1034 | fail |
| aws-B1, B2 | aws | B | 0/9 | 36 | 67, pod-ip-pod; 64, instance-pending | 1775, 2024 s | 907, 1036 | fail |
| aws-C1, C2 | aws | C | 0/9 | 21 | 66, pod-ip-pod | 2010, 2017 s | 1030, 1028 | fail |
| aws-AB1, AB2 | aws | A+B | 0/9 | 36 | 67, pod-ip-pod | 1646, 1647 s | 844, 844 | fail |
| aws-AC1, AC2 | aws | A+C | 0/9 | 21 | 64, instance-pending; 66, pod-ip-pod | 1968, 1861 s | 1007, 955 | fail |
| aws-ACD1, ACD2 | aws | A+C+D | 0/9 | 21 | 64, instance-pending; 66, pod-ip-pod | 2075, 1857 s | 1061, 950 | fail |
| aws-F1, F2 | aws | F | 0/9 | 36 | 64, instance-pending | 1918, 1909 s | 986, 982 | fail |
| aws-G1, G2 | aws | G | 0/9 | 21 | 64, instance-pending | 1977, 1977 s | 1006, 1003 | fail |
| aws-H1, H2 | aws | H | 0/9 | 21 | 64, instance-pending | 2015, 2011 s | 1034, 1029 | fail |
| wq-N1 (round 7) | dyn-workqueue | main | 1/1 (lag x1.61), written at 931 | - | 759 | 1071 s | 53.7 | PASS |
| wq-AB1 | dyn-workqueue | A+B | 1/1 (lag x1.61), written at 931 | - | 759 | 1113 s | 54.5 | PASS |
| wq-F1 | dyn-workqueue | F | 1/1 (lag x1.61), written at 871 | - | 759 | 1030 s | 50.7 | PASS |
| wq-H1 | dyn-workqueue | H | 1/1 (lag x1.61), written at 931 | - | 759 | 1102 s | 54.6 | PASS |
| farm-N1 (round 7) | farm | main | 1/1, written at 39.1 | - | 17 | 90 s | 94.4 | PASS |
| farm-AB1, F1, H1 | farm | A+B, F, H | 1/1, written at 39.1, 38.1, 39.1 | - | 17 | 92, 92, 93 s | 95.4, 96.1, 96.0 | PASS |

The two runs of a variant made the same changes at the same minutes but for the loop's sensor (B, A+C, A+C+D: one run
each proposed it on instance-pending at 64, the other on pod-ip-pod at 66 or 67). No regression on the other benches
(A+B, F and H alike): dynbench (dyn-tuning) line for line the same as round 7's, bits too; the search on dyn-tuning the
same scores (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50, cascades 3/6, bits 7783); modelling2 on tuning
the same (key 0.82, ev F1 0.95, states 0.65, finish 0.53). The unit suite passes (8867, in the container).

What changed (H):

- **A catch-all state is no sensor** (`dyninfer/loops.sensed`, `lifecycle` moved there from `dyndraft`). A materialization
  whose objects mostly never leave their first state gets no stocks (modelling3 drafts none), so no count of it is a
  loop's sensor, nor waited for: `deployment-other` (the HPA's records entering the deployment materialization's catch-all
  state each minute, R² 0.95, an echo of the HPA) is no longer the ReplicaSet loop's sensor at 48 to 59. A materialization
  whose states are the kind of its last event keeps its stocks as sensors (dyngen's customers seen through their
  requests: the accounts case's loop is sensed on them). Alone (A) the loop is proposed at 80 on pod-ip-pod where main
  proposed it at 95 on pod-ip-target (round 7 expected 74).
- **Stocks drafted whole wait for record in which they move** (`judge.decide`, `fresh`). pod-ip's stocks were failed
  at 11 to 19 and again at 31, 51 because the pods held still in their ten minutes held out and the model they leave
  makes one new finding (`materialization-enters-many-times`: pods enter both `target` and `pod` from outside). A draft
  whose every stock is its own now waits, while what it touches has not moved or moved by less than any noise, for
  record in which it moves, and may pass on conservation (its flows replay its stocks): pod-ip's stocks are written at
  21 (conservation; 36 on the record alone, B) where main wrote them at 73, and the run fails 2 changes where main
  failed 17 (the records-and-readings change, failed at 31 and 51 the same way, waits too). A change touching a stock
  the model has (a flow into it counting an arrival twice) is dropped at its first look as before, and is never passed
  on conservation while it makes a new finding.
- **The CPU**: 1029 to 1034 s a simulated hour against 1135 (fewer drafts failed and redrafted); 844 to 1036 across
  the variants, following the run's trajectory.
- **The cost**: refused changes rise from 6 to 18 (an instance materialization redraft that would break `instance-pending`'s
  sensor, refused each pass now that the instance stocks are written by 21), each refused by `check` at once.
- Tried and left out: **D**, the handed values matched on every record (a link, not a fit): the Deployments' values are
  matched at 60 where they were at 64 offline, but in the replays the loop is then proposed at 64 on instance-pending in
  three runs of four, no better than without it. **E**, a loop's decisions held out from the cut its fit read to: the
  workqueue's loop is written at 871 where it was at 931 (still x1.61, PASS), but on aws it changes nothing by 120, and
  it changes what the judge holds out (the owner's to decide). Both kept beside the round's notes.

Why aws stays 0/9 at 120 minutes, and what blocks it:

- **The loop proposed at 64 to 67 has no verdict by 120.** On pod-ip-pod its decision is the ReplicaSets'
  `status.readyReplicas` (fitted `2.08 + 0.93 · pod-ip-pod`): a reading of the pods it holds, not a decision. Held out
  from the fit's cut (E, offline on aws-AB1's end state with its own VictoriaMetrics) it has 12 decisions from minute
  50 at a skill of -0.86 (19 from 45 at 0.07; 2 since it was made, at 67): it would fail, not pass, whenever the judge
  saw enough of it. On instance-pending (sign +1, R² 0.66) it follows the instances the pods' scale-up launches, an echo
  one hop on, not what the controller senses.
- **The fit's halves disagree before 64.** Offline on round 6's end state at minute 60 (the fit reads to 45, 20 of the
  controller's decisions), pod-ip-pod explains `readyReplicas` at R² 0.87 but its slope's sign differs between the
  halves, so it is not taken; at 53 (16 decisions) R² 0.61, not taken either. The loop cannot be proposed on pod-ip much before
  64 with its decisions as they are now read.

What's next:

1. The ReplicaSet controller's decision: its records' `status.*` replicas are readings of the pods each ReplicaSet
   holds (object by object, by its `app` label), as its `spec.replicas` is a value handed object by object: a number
   that equals the count of a materialization's objects named alike is a reading, never a decision; its decision is then
   the pods it creates and deletes (its valve), fitted against `spec.replicas - pods` (the setpoint handed less the
   level).
2. A stock one hop on from what a controller's valves fill (the instances the pending pods call up) echoes its
   decisions: `taken` sees one hop through a phase only; the pods' scale-up launching instances is another kind's
   records (the autoscaler's), not a phase.
3. E (the decisions held out from the fit's cut) for the owner: it writes the workqueue's loop an hour earlier, and
   would let a burst controller be judged on the record its fit never read.
4. Round 7's item 3 stands (the catch-all materializations and the HPA as a cascade's outer loop, the owner's to write).

## Round 10B: an oracle of aws-sim's loops (2026-12-05, main at 475db0ff5, offline)

How early could each of aws-sim's 9 true loops be known from the batch recording at all? `oracle.py` replays the
world's state from the recording's own events (the live pods of each Deployment, the replicas each is to have, the pods
waiting for room, the HPAs' CPU), reads each controller's decisions off its own records as `loops.yaml` says it acts,
and applies modelling3's own tests to them, by calling its code: `dyninfer.loops.oos2` to find a loop (8 decisions by
the cut at three quarters of the record read, R² 0.2 out of sample, the halves' slopes agreeing, 0.05 over a handed
setpoint alone) and `loopjudge.verdict` to pass it (the line `a + b·level` held out on the decisions after the proposal:
12 of them, skill 0.1, the same sign). It assumes a structure pass every minute and the loop proposed at once with its
stocks, flows and setpoint in place: the earliest minute is a best case, and every real stage comes on top. No replay
was run; "today" is round 9's aws-F1 and aws-F2 (`structure-finder.log`, the rows' timelines).

```sh
python3 awsrec.py 240 > runs/aws-batch240.jsonl
uv run python oracle.py runs/aws-batch240.jsonl
```

| loop | earliest knowable (rules as written) | decisions by 120 (acting) | by 240 | today's blocking stage, minute |
|---|---|---:|---:|---|
| replicaset | **47** object by object (each create/delete record, wanted − live); **62** pooled on one level (all Deployments' wanted − live); **66** on its ReplicaSet watch records (today's controller family; 69 at F1's own passes). Proposed after **59 to 62** it cannot pass by 120 | 32 RS records, 36 passes, 92 creates/deletes (all acting) | 60, 92, 205 | **stocks**: no stock of live pods by 120 (pod-ip-pod, from 21, counts pod IPs that never leave; `pod` written at 45.6 with one state; pod-5-* split and merged later, its stocks waiting at 120); so at 48, 53, 59 the loop is found on instance-pending with no setpoint, unexpressed |
| hpa | **not by 120**: found from 87 (its fit's halves agree only once the cut passes the scale-down); after 87 it acts twice by 120 (110, 120), nothing for the judge to hold out. 207 at 240 (121 in its law's own form, replicas × (cpu/60 − 1)); 92 held out from the cut (round 8's E) | 476 HPA-minutes (32 acting) | 956 (60) | **controller**: its records are the deployment materialization's catch-all (no stocks); its sensor, CPU, is a reading with no stock; and as the outer loop of a cascade it is the owner's to write, never under `accept: all` |
| cluster-autoscaler | **not by 120**: 12 decisions, the rules need 20 (8 by the cut, 12 after). At 240 not from the proposal; 220 held out from the cut | 12 (9 launches, 9 terminations, in passes) | 20 | **stocks**: its valve (instance-new-to-pending) written at 48; its sensor, the pods waiting for room (FailedScheduling), has no stock; no loop found on it |
| rolling-update | never: no deploy in 240 minutes (no cd.rollout, no image changed) | 0 | 0 | the recording |
| kubelet-restart | never: no OOMKilled or BackOff (no memory-leak scenario) | 0 | 0 | the recording |
| asg-replacement | never: no failed status check, no node NotReady after Ready | 0 | 0 | the recording |
| taint-eviction | never: no TaintManagerEviction | 0 | 0 | the recording |
| canary-rollback | never: no ci.run (no deploy, so no canary) | 0 | 0 | the recording |
| incident-response | never: one page at 156.5, resolved by itself at 162.5, nothing done | 0 | 0 | the recording |

Ranked from closest to farthest: replicaset (knowable at 47 to 69, today missing its stock, its setpoint and a judge
that reads the error), hpa (not knowable by 120; 92 only with E, and then only the owner may write it), cluster-autoscaler
(not by 120 on counts alone; 220 with E at 240), then the six that never act.

**What the data says about the bench.**

- **The aws target is out of reach at 120 minutes by the data alone.** It asks for the ReplicaSet's and the HPA's loops.
  The HPA acts in minutes 16 and 32 to 69, then 110 and 120: a loop first explained at 87 has two acting decisions
  held out by 120, so no judge that holds out the record after the proposal can pass it. The traffic spikes are at
  30 and 150: every loop that moves with the load gets its decisions in 32 to 69, and none again until 152.
- **Six of the nine loops never act in the 240 minutes** (no deploy, no memory leak, no node failure, no incident
  acted on: `awsrec.SCENARIOS` is two spikes and pod loss). Loops R can be 1/9 at most at 120 under the judge as written, and 3/9 at
  240, whatever modelling does.
- **The matcher would score a right ReplicaSet loop as another loop.** `match_loops_by_behaviour` compares only the
  event type (`k8s.watch`, shared by seven true loops), the period and the lag, and breaks ties by name: a loop
  deciding on `event-2.replica-set`, every 55 s, is scored replicaset at a lag under 5 s, hpa at 5 to 54 s, and
  cluster-autoscaler at 55 s or more (the ReplicaSet loop's lag is half its period, about 30 s, plus the pods' start).
  The replicaset target cannot pass as scored today even when the loop is written right.

**What stands between today's pipeline and the ReplicaSet loop**, by stage, against the 59 to 62 deadline:

1. **Stocks, by about 47**: a stock of the live pods (pooled over the Deployments: pods not deleted, not
   terminating). Today none by 120. pod-ip's stocks are written at 21; with pod-ip given its end (the watch's DELETED,
   as round 6's lifecycle rule ends `pod`), pod-ip-pod and pod-ip-target together would be the live pods from 21.
2. **Setpoint, by the pass at 59**: the ReplicaSet records' spec.replicas matched to the Deployments' object by
   object and summed. Today it is not matched at 48, 53 or 59 ("no setpoint"); offline it was matched from 64 (main)
   or 60 (round 8's D).
3. **The judge on the error.** dyninfer finds the pooled loop with the handed setpoint beside the level (from 61,
   R² 0.94 at 120), but the draft keeps only `a + b·level` (`dyndraft.fit_line`), and held out that line fails: skill
   −0.22 at 48 decisions proposed at 64; at 240 it passes only at 165 to 177 (round 6's 240-minute run wrote it at
   177.5). Holding the setpoint beside it as a second regressor does no better by 120 (120.3). Fitted and judged on the
   error (the handed sum less the level: `fit_line` and `loopjudge.held_out` reading the handed series at each record)
   it is found at 47 and passes at 62 to 69 when proposed by 47 to 48.
4. **The bench's matcher** (above): match on the controller's materialization kind (`event-2.replica-set`), or on the
   flows it acts through (the pods'), before the type.

Caveat: the oracle reads the world on its own clock (`data.time`); the recording delays each event 0 to 10 s, so the
pipeline sees each pass a little blurred (the judge's window is 10 s). The minutes above are what the decisions allow,
not a run.

## After (2026-12-05, round 10C, the host, replays): the eight loops other than the ReplicaSet's

Experiment C of round 10: get any one of aws-sim's true loops other than the ReplicaSet's written by 120 minutes.
Before is github main at 475db0ff5 (round 9's `aws-F1`, `aws-F2`). The recording is the batch recording
(`aws-batch240.jsonl`), AI off, each run with its own home and VictoriaMetrics.

**What acts in the first 120 minutes** (the recording read directly, minutes from its first event), and how far
modelling3 got on each (aws-F1's record and end state; stage 1 run offline on it at 60, 90 and 120 minutes):

| loop | acts by 120 | how far it got |
|---|---|---|
| hpa | yes: 510 HPA records (4 a minute), 32 SuccessfulRescale | never a controller: its records are taken by the `deployment` materialization's catch-all `other` and by the search's `pod-5-1-and-pod-5-2` (every `k8s.watch`). Given a family of their own (offline oracle) they still give no loop: their period reads 1 s (four HPAs a pass), no valve follows them within the window, and its desiredReplicas interleaves four objects. What it senses (CPU, a reading of load per pod) is no stock the model has |
| cluster-autoscaler | yes: 10 RunInstances (32.8 to 41, 110.9), 10 TerminateInstances (55.7 to 75.5) | its records (`ec2-feed/aws.eventbridge`, the CloudTrail calls) are a controller with a valve, `instance:(new)->pending` (linked 0.75), but no sensor fits (one scale-up, in the first half of the fit only). The search found it once (aws-F1 at 95, on `pod-5-1-and-pod-5-2-k8s-watch`), unexpressed. The judge needs 12 of its records after the change: it writes 3 after minute 61, so it cannot be written by 120 wherever it is proposed |
| rolling-update | no rollout in 240 minutes (the 32 ScalingReplicaSet are the HPA's rescales passed on) | nothing to find |
| kubelet-restart | no OOMKilled in 240 minutes | nothing to find |
| asg-replacement | no instance fails in 240 minutes | nothing to find |
| taint-eviction | no node NotReady in 240 minutes (only new nodes before Ready) | nothing to find |
| canary-rollback | no `ci.run` or `cd.rollout` in the recording | nothing to find |
| incident-response | first alert and page at 156 minutes | nothing to find by 120 |

So by 120 minutes on this recording at most three true loops act (replicaset, hpa, cluster-autoscaler), and of the
other eight only the HPA writes enough records for the judge. No change to the loop finder alone gets one written: the
HPA needs its records told from a catch-all materialization's, a period read from its passes, its decision per object, and
a sensor the model can say (a reading); the cluster autoscaler needs more of its records than the recording has.

**A gap found on the way** (tried, `S`, not pushed): the `instance` materialization is written at 21 minutes with the
states it had seen (pending, running); from 55 its instances are shut down and terminated, the fold refuses each such
move (`state: "shutting-down" is not one of its states`), and a terminated instance stays running in its stock. The
healer's new-state repair never matched the refusal (it looked for the value in single quotes; the fold writes it as
JSON), and a refused state was no part of the materialization's score. `S` counts refused state values in the score and
reads the refusal either way. In the replays it changes nothing by 120: `instance` drifts at 52 to 53 on the fixed bars
(it keys 67% of what it reads: the CloudTrail calls in its family name no instance-id) and is drafted again in place,
and every redraft is turned away because the inferred stocks `instance-pending` and `instance-running` sense states the
redraft (states by kind of event) does not have.

| run | code | loops R | t loop prop / judged / wr | made | refused | failed | wall | cpu s/sim h | pass |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| aws-F1, F2 (round 9) | main | 0/9 | - / - / - | 51, 50 | 18, 18 | 3, 2 | 1916, 1891 s | 982, 968 | fail |
| aws-S1, S2 | S | 0/9 | - / - / - | 50, 51 | 18, 18 | 2, 3 | 1925, 1938 s | 970, 982 | fail |
| farm-S | S | 1/1, written at 39.1 | 17 / 39.1 / 39.1 | 5 | 0 | 0 | - | 90.9 | PASS |
| wq-S | S | 1/1 (lag x1.61), written at 931 | 759 / 931 / 931 | 10 | 0 | 0 | - | 59.1 | PASS |

The S runs repeat round 9's two trajectories row for row. dynbench (dyn-tuning) line for line the same; the search on
dyn-tuning the same scores; modelling2 on tuning the same.

What's next:

1. A recording in which the other loops act within the window (being built: experiment 10E). On this one the
   120-minute target for any loop but the ReplicaSet's and the HPA's cannot be met.
2. The HPA as a controller: an object's records that a materialization takes only as a catch-all (no stocks of it) may be
   a controller's; its period from its passes in the fit; its decision summed over its objects, as a handed value is;
   and a reading (an auxiliary) as a loop's sensor, which modelling3 cannot say yet.
3. A drifting materialization drafted again in place should take the inferred stocks on it with it (they are modelling's
   own, drafted again on the new states), as a new version's do; then `S` gives the instance materialization its
   terminations and the cluster autoscaler a valve for its scale-down.

## Round 10E: a recording where the loops act (2026-12-05, main at 3989f9ff8, offline and one replay)

Round 10B found the two-spike recording cannot carry the aws target: six of the nine true loops never act in it, and
the HPA and the cluster autoscaler act too seldom for the judge (8 decisions by the fit's cut, 12 after). The `aws`
case now replays a recording in which every loop acts: `awsrec.py`'s recipe `loops-act` (the default), seeded and
made from aws-sim's own scenarios, nothing edited by hand. The old recording is the recipe `two-spike` and the case
`aws-two-spike` (byte for byte the old `aws-batch240.jsonl`), so earlier rounds stay comparable. Recordings are made
when a run starts, as before; none is committed (120 minutes of `loops-act` is 96 MB, 3 to 6 s to make).

```sh
python3 awsrec.py 120 > runs/aws-loops-act120.jsonl          # the bench's aws recording (seed 10)
python3 awsrec.py 240 --recipe two-spike > runs/aws-batch240.jsonl
uv run python oracle.py runs/aws-loops-act120.jsonl
uv run python e2e.py run aws --replay --minutes 120          # loops-act
uv run python e2e.py run aws-two-spike --replay --minutes 120  # the recording of rounds 1 to 10
```

**The scenario** (`RECIPES["loops-act"]`, world seed 10): Monday 2026-11-23 from 13:00 UTC (the working day, so the
pipeline's own deploys run, and the load climbs to its 15:00 peak), with

- a threefold traffic spike of 30 to 60 minutes every 15 minutes, on a different pair of services each time;
- a bad version every 5 minutes, web and checkout in turn: each rolls out, its canary check sees errors over 5% and the
  pipeline rolls it back (23 canary rollbacks by 120, 49 rollouts ended);
- versions of the api and search that leak memory, shipped again each hour (the on-call rolls a leaking version back
  in an incident): 124 OOMKills by 120, each restarted by the kubelet;
- a node failing every 5 minutes: the taint manager evicts its pods after 300 s (78 by 120), the Auto Scaling group
  replaces it 8 to 15 minutes on (27 instances terminated by 120), and the cluster autoscaler launches nodes for the
  pods left waiting (40 launched);
- the pod-loss workers, as before. 48 pages by 120 (20 high urgency), two incidents declared, three acts by the
  on-call (a rollback, two HPA maxima raised).

**The oracle, extended.** `oracle.py` now reads the six other loops too (`others`). No stage of the pipeline reads
them yet, so how their decisions are read is the oracle's choice, two ways where it matters: a decision a minute
while the controller is engaged (pooled), and object by object (each Pod's or Node's own records, the action its
restarts, evictions or removal within the loop's lag). The rules applied are unchanged (`loops.oos2`, `loopjudge`).

| loop | two-spike: knowable by (rules as written) | decisions by 120 (acting) | loops-act: knowable by | decisions by 120 (acting) |
|---|---|---:|---|---:|
| replicaset | 47.2 each record; 66.2 its ReplicaSet records | 92 (92); 32 (32) | **6.2** each record; **25.2** its ReplicaSet records | 883 (828); 305 (272) |
| hpa | not by 120 (found 87) | 476 minutes (32) | **23.2** (cpu) | 474 (71) |
| cluster-autoscaler | not by 120 (12 decisions) | 12 (12) | **81.0** | 47 (47) |
| rolling-update | never: no deploy | 0 | **50.0** (ready − replicas, a Deployment a minute) | 187 (68) |
| kubelet-restart | never: no leak | 0 | **98.0** pooled a minute; **52.5** object by object | 39 (36); 3087 records (127) |
| asg-replacement | never: no node failure | 0 | **70.0** pooled a minute (level now); **12.5** object by object | 117 (20); 107 (31) |
| taint-eviction | never: no node failure | 0 | **53.0** pooled a minute (level 300 s before); **11.4** object by object | 113 (20); 107 (17) |
| canary-rollback | never: no deploy | 0 | **62.0** (5xx share, a minute of a pipeline rollout) | 77 (23) |
| incident-response | never: one page, nothing done | 0 | **never**: 2 acting minutes in 87 of incidents open | 87 (2) |

Eight of the nine loops are knowable by 120 minutes under the judge's rules as written, against one before.

**What could not be made to act.**

- **incident-response** cannot reach 20 decisions in 120 minutes however the scenario is set. The on-call acts once
  an incident (a rollback, or an HPA's maximum raised: 3 acts in 2 incidents here), and incidents serialise: a page
  while one is open is linked to it, and a new one opens only after the open one's services have been healthy five
  minutes running. The shortest cycle is about 15 minutes (the alert's 3 minutes, an ack of 1 to 6, a declaration 2
  to 8 later, the act 4 to 15 later, then 5 healthy minutes), typically 30 or more, so 8 acts by 120 is the ceiling
  and 4 the likely number. And the busier the world (for every other loop), the longer an incident stays open: here
  the second, opened at 48.6, is still open at 120.
- **The pooled, minute-by-minute readings of the event loops depend on the seed.** On seeds 11 and 12 (same recipe)
  each loop still acts as often (20 to 23 ASG replacements, 20 to 23 eviction minutes, 62 to 127 restarts, 21 to 22
  canary rollbacks by 120), and the object-by-object readings stay knowable (asg and taint at 11.6 to 12.7, kubelet at
  22.6 to 95.3), but the pooled ones do not always: rolling-update, taint 300 s before and canary on seed 11, and
  rolling-update, kubelet, asg and taint on seed 12, are not knowable by 120. A delay of 300 s or 8 to 15 minutes, with
  a node failing every 5, leaves a minute's level a poor predictor of a minute's action. Seed 10 is the bench's.
- **The busy world costs the pooled ReplicaSet readings**: on one level summed over the Deployments (the setpoint
  handed or not) it no longer passes by 120; object by object it passes at 6.2.

**Baseline: main at 3989f9ff8 on the new recording** (replay, AI off, 120 minutes, the host, its own home and
VictoriaMetrics):

| run | case | min | proj | loops R | t stock | t loop found, prop, judged | made, acc, refused, failed | unexpl end | wall | cpu s/sim h | pass |
|---|---|---:|---:|---:|---:|---|---|---:|---:|---:|---|
| aws-base-loopsact | aws (loops-act) | 120 | 32 | 0/9 | 17.1 | 27, 89, 95.2 | 157, 43, 97, 22 | 0.042 | 8473 s | 4249 | fail |

For scale, round 8's aws-base1 on the two-spike recording: 0/9, its loop proposed at 95, 2201 s wall, 1135 CPU s a
simulated hour. The new recording has five times the events by 120 (117 thousand against 22 thousand; 37 thousand
against 10 thousand without the access log), and the replay costs 3.7 times the CPU a simulated hour.

What the baseline did: neither target loop (replicaset, hpa) was found ("no loop structure on its sensor or
decisions"). The one loop proposed (at 89) is scored as asg-replacement by the bench's matcher (by behaviour: round
10B's caveat, the matcher compares event type, period and lag) and failed its judge at 95.2 (skill -112.68 on 49
held-out decisions). incident-response is found at 27 but unexpressed: "it acts through no flow the materializations hold".
The oracle's minutes are what the decisions allow; today's stages (stocks, setpoints, the judge on the error, round
10B's list) are what stand between them and a written loop.

## Round 10D: the time the pipeline wastes on aws (2026-12-05, against main at 475db0ff5, the host, replays)

What an aws replay spends its CPU on, and the repeated work taken out of it. AI off; each
run its own home and its own VictoriaMetrics on a free port; aws-sim's batch recording at 120 minutes, the farm's 60,
the workqueue's 1,200; other agents' replays shared the host.

**The profile** (main, 120 minutes: each process's own CPU from a `sitecustomize` hook, cProfile on every block run,
and one structure-finder pass on round 9's end state profiled again offline):

| where | CPU s (of about 2,000) | what |
|---|---:|---|
| the structure finder | 796 (40%) | 29 passes; each reads every event so far, so a pass grows with the record (0.7 s at minute 1, 86 s at 120) |
| ... the joint search | 413 | about 9 builds a pass (stage 1's layers on a materialization set) |
| ... the rest of a pass | 383 | `realise` twice: the model over all the events, then `keep_loops`'s base made again from nothing in a context of its own (the same events and, mostly, the same materializations: the same build done twice) |
| the engine's own process | about 320 | sensors, folds, the judge |
| the key finder | 250 | 91 runs, each the key search over the whole sample |
| the candidate writer | 175 | 440 runs, 396 of them doing nothing: started every minute while each validated candidate waited for the judge's verdict |
| the drift checker | 95 | 125 runs |
| the rest | about 300 | the profiler, validator, change pipeline, candidate finder, the daemons; a process's start and model load is 0.2 to 0.3 s of every one of the 1,140 runs |

Inside a build the time is the gauges' forward selection (`structure.gauged`, `_select`: least squares over every
candidate term, in pure Python), the readings against every stock at every delay (`Series.at`, a call a sample), the
loops' sensor fits (`_fit_sensor`, `_sample` a call a decision) and `handed_values` (a `Held`, a sort, made for every
pair of series).

**The fixes.** N, the structure finder's repeated work, the same numbers:

1. **One context for every realisation of a pass** (`search.final_context`): `improve`'s model, `keep_loops`'s base and
   its tries share one context, so a materialization set is built once and the gauges' selections are shared.
2. **dyninfer's numerics without their per-call cost**: `stats.fit` by columns (each entry the same products added in
   the same order as the row loop), `sse`, `predict` and `corr` with `map`; `Series.at_all`, `Held.at_all` and
   `_Term.steps` read a sorted series in one sweep; a loop's sensor read in one sweep (`_samples`); each `Held` of
   `handed_values` made once.

R and W, work done again for nothing outside the structure finder:

3. **R, a refused edit not made again on the same model** (`improve.submit`): a change whose very edit was refused on
   this very version of the model because the model it leaves does not compile is turned away with that refusal, and
   no change is recorded. The instance redraft (it drops the states `instance-pending`'s sensor reads) is refused 13
   times a run, 10 of them the same edit on the same model.
4. **W, the candidate writer started only when it has something to do** (`candidates-to-write` in modelling3's
   template: the validated candidates not proposed yet, or whose change the judge has decided; `candidates-placed`
   reads it, so waiting for the judge's verdict is not the goal off): 42 writer runs a run where main makes 440.

N is equal (`==`, not close) to the old code on 20,000 random fits, sums of squares and correlations; the same pass on
round 9's end state gives the same drafts, bits and summary, in 49 s where it took 94.5; the dyn bench, the search on
dyn-tuning and modelling2 on tuning give the same numbers line for line (the search's us/ev 2,693, now 2,477). R and W
decide nothing: R gives the refusal the check would give, W skips runs that change nothing. The farm and the workqueue
make the same changes at the same minutes with each code.

| run | code | wall s | CPU s / sim h | structure finder s | block runs / sim h | writer runs | changes made | refused | failed | pod-ip, instance stocks written | materializations written, the last | loops |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| aws-base1 | main | 1961 | 990 | 796 | 569 | 440 | 51 | 18 | 3 | 21.0, 48.0 | 15, at 109.8 | 0/9 |
| aws-base2 | main | 2014 | 1020 | 810 | 570 | 439 | 51 | 18 | 3 | 21.0, 48.0 | 15, at 109.8 | 0/9 |
| aws-baseS | main, `--serial` | 1690 | 859 | 740 | 451 | 213 | 27 | 1 | 3 | 21.0, 48.0 | 12, at 68.1 | 0/9 |
| aws-baseS2 | main, `--serial` | 1799 | 912 | 755 | 509 | 332 | 48 | 19 | 3 | 21.0, 48.1 | 15, at 79.7 | 0/9 |
| aws-vNS | N, `--serial` | 1627 | 827 | 468 | 568 | 440 | 51 | 18 | 3 | 21.0, 48.0 | 15, at 109.8 | 0/9 |
| aws-vNa | N | 1466 | 753 | 447 | 511 | 333 | 48 | 19 | 3 | 21.0, 48.1 | 15, at 79.3 | 0/9 |
| aws-v3a | N + R + W | 1491 | 757 | 514 | 367 | 42 | 36 | 7 | 2 | 21.0, 48.1 | 14, at 80.3 | 0/9 |
| aws-v3b | N + R + W | 1581 | 804 | 528 | 445 | 44 | 40 | 6 | 2 | 21.0, 48.0 | 14, at 105.8 | 0/9 |
| aws-v3S | N + R + W, `--serial` | 1460 | 741 | 504 | 369 | 42 | 36 | 7 | 2 | 21.0, 48.1 | 14, at 80.3 | 0/9 |
| farm-base, v2, v3 | main, N + R, N + R + W | 97, 94, 95 | 96, 99, 100 | | | | 5, 5, 5 | 0 | 0 | loop written at 39.1 in each | | PASS |
| wq-base, v2, v3 | main, N + R, N + R + W | 1238, 1234, 1294 | 60, 60, 62 | | | | 10, 10, 10 | 0 | 0 | loop written at 931 in each | | PASS |

N + R + W against main: 20 to 25% less CPU and wall time, a third fewer block runs, a third the refusals (6 or 7, the
instance redraft's distinct edits), one failed change fewer, and the same milestones (pod-ip's stocks at 21, the
instance stocks at 48, the records change at 21.1, 0/9 loops).

**Same decisions?** Call for call, yes (above). Run for run on aws it cannot be shown, for main too: a replay's changes
follow the order its child processes finish in and when `dynamics-due` fires (it counts the record's growth in all of
its events, ergostat's own included, about 40% of aws's record), so main's own runs take different paths: 51, 51, 27
and 48 changes in four runs, two of them with `--serial`. N takes main's paths, change for change: run serially it
makes aws-base1's 51 changes (two of them 0.2 to 0.6 minutes apart, as main's two parallel runs differ), run in
parallel aws-baseS2's 48 (two of them 0.3 and 0.4 minutes earlier). R and W take events out of the record, so
`dynamics-due` fires at other minutes and the run takes another of main's paths: its first changes are those of
aws-baseS2 (the target materialization made at 6.3, resource-version removed at 27), and from minute 50 on some changes come
earlier and some later than in aws-base1 (the pod-5 merge at 80 against 95, the pod-5 versions at 66 against 63, the
resources merge passed at 69 where aws-base1 failed it, made half a minute later). N + R + W is the more repeatable:
its parallel and serial runs make the same 36 changes at the same minutes but two (0.1 apart).

**Nothing is found sooner on the record's clock** from the CPU taken out: the replay's clock stands still while a block
runs (docs/DEVELOPMENT.md, *The clock*), so it shortens the wall time only. When a change is made is the policy's (the
judge's ten-minute hold-out, the shadow windows, a loop's 12 decisions, `dynamics-due`'s quarter): pod-ip's stocks
(made at 1, written at 21) and the instance stocks (38, 48) wait in those, not in waste.

What's next:

1. `dynamics-due` counts the record's growth in all events (ergostat's own block runs, readings and changes too)
   against the world events the finder read, so the finder runs more often than "a quarter more" says, and when
   depends on how many blocks ran and when (main run serially and in parallel part by minute 16). Counting world events
   only should make its passes repeatable and fewer (a change of when: the owner's).
2. The key finder (250 s a run) searches the whole sample each run; the drift checker (95 s) and a process's start and
   model load (0.2 to 0.3 s for each of 700 to 1,100 runs) are the next costs.
3. The structure finder still reads every event each pass, so its cost grows with the record (49 s a pass at 120
   minutes); a build kept by its events' extent across passes would make it grow with the new events only.


## After (2026-12-05, round 10A, the host, replays): the ReplicaSet loop's decision is the pods it makes and ends

Before is github main at 475db0ff5 (round 9's pushed code; its `v12b` runs are the same code). The hypothesis (round 8's
next step 1): the ReplicaSet controller's decision is not a number its records carry but the pods it makes and ends,
fitted on the setpoint it holds less the pods alive. Variants, each from a worktree of 475db0ff5 with its patch, AI
off, each run its own home and VictoriaMetrics, aws-sim's batch recording to 120 minutes, two aws replays at once at
most:

- `V1`: a controller handed its setpoint object by object acts through the flows that make or end the objects its
  records name (`loops.owned_valves`: a flow of a materialization whose objects carry the word its records name theirs by,
  its moves within a pass of a record naming the same); each record's decision those moves after it, beside the
  setpoint.
- `V2`: the decision is a **pass** (one object's moves within 10 s, their sum), fitted **on the error object by
  object** (the level that object's own latest record holds, less that object's live count: its moves since the
  record began), out of sample as any loop (`oos2`, R² 0.2, the halves agreeing); the setpoint is any level the
  controller's records hold object by object (not one it read, round 9's `counted`), so no Deployment need be matched
  (they are matched only from 60 to 64); the word naming its objects is whichever its passes follow best. The draft
  keeps the line on the error (`dyndraft.owned_decisions`), and the judge holds it out the same way
  (`loopjudge._held_out_owned`: each pass since the proposal, the setpoint read off the controller's own records at
  it). Until that fit holds, the controller is read as before.
- `V4`: `V2`, and the end of the objects it makes is its valve too before any has ended in the cut (a ReplicaSet
  scaled down ends the pods it made), and a state's end is read on the whole record read, not the fit's cut
  (`structure.counts`: a state left anywhere in it is a stock, one entered only after the cut an end).
- `V5`, what the patch is: `V4`, and a flow is an owned valve only when its moves are its kind of event (80%: every
  `pods.added` a pod made). In `V2` and `V4` the pod-ip materialization's first sight of an IP (minutes after the pod is
  made, the pod waiting for a node) passed as the ReplicaSet's valve, and the judge, which reads a valve by its kind of
  event, counted every Pod watch event of pod-ip's as a pod made: a loop proposed at 53 that can never be judged.
- `D1`, `D2`, `D3`, `D5`: **diagnostics, not the bench**: `V1`, `V2`, `V4` and `V5` with a materialization of the pods'
  lifecycle declared in the model beside the example's (`pods`, keyed by name: `live` on the watch's ADDED, `deleted`
  on its DELETED), which modelling does not draft today. They say whether the decision and the judge carry the loop to
  written once a live-pod stock is there. The hook that adds it (`E2E_AWS_EXTRA_PROJ` in `cases.py`) is not in the
  patch.

Two bench fixes (`e2escore`), both in the patch: a loop is matched to aws-sim's true loops by the kind of record it
decides by (its materialization's kind, `event-2.replica-set` -> replicaset, a word of what the true loop acts by) before
the event type, period and lag, in the score and in the timeline (round 10B: a right ReplicaSet loop at a 30 s lag was
scored hpa); and a loop's sign is read off a valve's `driven-by` the way the flow runs (a flow out of what it senses,
`+stock`, is balancing: the pods deleted the more there are). Every row below is scored with them.

| run | code | loops R | RS loop proposed (on) | judged / written | wall | cpu s | cpu s/sim h | pass |
|---|---|---:|---|---|---:|---:|---:|---|
| aws-v12b1, v12b2 (round 9) | main | 0/9 | - (unexpressed, no setpoint) | - | 1919, 1786 s | 1968, 1826 | 984, 913 | fail |
| aws-V1 | V1 | 0/9 | 66 (instance-ec2, sign +1: wrong) | no verdict | 1914 s | 1919 | 959 | fail |
| aws-V2a | V2 | 0/9 | 53 (pod-ip-pod) | no verdict | 2112 s | 2145 | 1073 | fail |
| aws-V4a, V4b | V4 | 0/9 | 53, 53 (pod-ip-pod) | no verdict | 2032, 2029 s | 2081, 2058 | 1040, 1029 | fail |
| aws-V5a, V5b | V5 | 0/9 | - (unexpressed, as main) | - | 1913, 1897 s | 1957, 1937 | 979, 968 | fail |
| aws-D1 | V1 + pods | 0/9 | 67 (wrong; the right one waited from 64 for pods-live, written 74) | no verdict | 2270 s | 2293 | 1147 | fail |
| aws-D2 | V2 + pods | 0/9 | 55 (pods-live, its making flow alone) | no verdict (5 passes held out) | 2229 s | 2256 | 1128 | fail |
| aws-D3 | V4 + pods | **1/9** (sign right, lag x1.07) | 55 (pods-live) | **65.6 / 65.6** (12 passes, skill 0.21) | 2177 s | 2211 | 1105 | fail (hpa) |
| aws-D5 | V5 + pods | **1/9** (sign right, lag x1.07) | 55 (pods-live) | **65.6 / 65.6** (12 passes, skill 0.21) | 2292 s | 2292 | 1146 | fail |
| farm-V2, V4 | V2, V4 | 1/1 | 17 | 39.1 / 39.1 | 123, 95 s | 114, 98 | 114, 98 | PASS |
| wq-V2, V4 | V2, V4 | 1/1 (lag x1.61) | 759 | 931 / 931 | 1329, 1176 s | 1252, 1149 | 63, 57 | PASS |

farm and the workqueue run as round 9's (farm-v12b 17 / 39.1, 98 s/sim h; wq-v12b 759 / 931, 58), line for line. The
regress checks (`V4`, in the container) are round 9's to the digit: the search on dyn-tuning (stocks R 0.78, flows R
0.73, loops P 0.80, loops R 0.50, cascades 3/6, bits 7783), modelling2 on tuning (key 0.82, ev F1 0.95, states 0.65,
finish 0.53), dynbench line for line. `V5` differs from `V4` only where a flow's moves are a few of their kind's events.

**Not pushed**: on the bench as it is, aws stays 0/9 (`V5`: the patch changes nothing there, and makes no wrong
proposal). The patch is kept with the round's notes.

What it shows, and why:

- **The decision as the hypothesis says is right, and enough to write the loop by 120 once its stock is there.** With
  the pods' lifecycle declared (`D3`, and `D5` with the patch, the same to the minute), pods-live is proposed at 45 and written at 55; the ReplicaSet loop is found on
  it from 45 (from 48 as proposed: R² 0.87, sign −1, lag 32 s, every 65 s, its setpoint spec.replicas read off its
  own records, each app's), waits for the stock, is proposed at 55 as it is written, passes the judge on 12 passes held out (skill 0.21, slope 1.13 against 0.89 fitted) and
  is written at 65.6: the first aws loop written within 120 minutes, matched to replicaset with its sign right. Round
  10B's oracle put the earliest at 62 to 69 when proposed by 47 to 48.
- **Each piece was needed.** On a record's level (`a + b·level`, main) the loop fails held out (round 10B, skill
  −0.22). On every record of the controller (`V1`) it is too few (32 records by 120) and is found only once a Deployment
  hands the setpoint (60 to 64). A pass fitted on its error object by object is found at 47 to 48 offline. Without the
  end of the pods as its valve (`D2`) the judge sees only what it makes, five passes after 55, no verdict. With a
  state's end read on the cut alone (`D1`), `live` is an end until a scale-down is fitted (the pods are first deleted at
  43; the cut is three quarters of the record read), so pods-live is proposed at 64 and written at 74, too late; read
  on the record read it is a stock from 45.
- **What blocks the bench: no stock of the live pods** (round 10B's item 1). modelling2 drafts `pod` with one state
  (`running`) and pod-ip keyed by IP, with no end; none counts the pods alive. The first DELETED is at 43, so a
  lifecycle with an end can be drafted at 44 at the earliest, then judged as a materialization, then its stocks: the loop
  could be proposed at about 60 at best, and from 60 the record has about a dozen passes in all (ten by 69, then 110
  and 120), so a judge that holds out from the proposal passes it by 120 only when it is proposed before about 60.

What's next:

1. The pods' lifecycle drafted by modelling2 as early as its first ADDED: a materialization keyed by name whose kinds of
   event are the watch's ADDED and DELETED (round 6's `'deleted' if data.type == 'DELETED' else ...`, which waits for
   a DELETED in its sample). Without it the ReplicaSet loop cannot be written on this recording; with it `D3` writes it
   at 65.6. On 10E's recording (every loop acting, more scale events) the same code should have time to spare.
2. The judge reads a valve by its kind of event: a flow that is one kind's first event per object (pod-ip's first
   sight of an IP) cannot be read so. The owned valves now require the kind to be the move; a judge that folds the
   materialization to read its moves would lift that.
3. Owned decisions for the other aws controllers that make and end objects (the cluster autoscaler's instances, named
   by its node group), once 10E's recording has them act.

## Round 11D: aws's replay on `loops-act` made cheaper and more repeatable (2026-12-05, against main at b55be15ec, the host, replays)

Round 10E made `loops-act` aws's recording: five times the events of the old one, and a 120-minute replay of main
took 8,473 s of wall time at 4,249 CPU s a simulated hour. This round takes repeated work out of that replay without
changing what is decided, and takes ergostat's own events out of when the structure finder runs. AI off; each run its
own home and its own VictoriaMetrics on a free port; the host (Docker was down); other agents' work shared the
machine, so wall times are loaded ones.

**1. `dynamics-due` counts the world's events alone** (decided: not the owner's call). It counted the record's growth
in all events, ergostat's own included (about 40% of aws's record), so when the structure finder ran depended on how
many blocks ran and when. Now:

- the sensor counts the world's events come since the last pass (`dyndraft.world_since`): those written after it (late
  ones too) and those written before it but stamped at or after its start, ergostat's own never;
- a pass reads the newest of the world's events stamped before it began (`dyndraft.newest`, paging back past
  ergostat's own, so its window is 50,000 of the world's however many of ergostat's own lie between);
- a turned-down draft's evidence grows by the world's events too (a running count kept with the last pass);
- it also fires once any of the world's events came and the newest is ten minutes after the last pass began
  (`FLOOR_S`). Counting the world's events alone, the dyn workqueue (a few events a minute) grows by a quarter only
  every few hours of its clock: the finder ran 11 times in 1,200 minutes where main ran it 51 times (on ergostat's own
  events), a draft found at minute 469 was written stale at 511 with a stock the replay never moves, the judge waited
  for it until 975, and the staffing loop was not judged by 1,200: the case failed (`wq, no floor` below). With the
  floor it passes at main's minutes. The floor reads the world's own stamps: a first version read the sensor daemon's
  clock, which in a replay seems to be the host's, not the record's, and fired every minute.

Counting by stamps matters: a version that counted by the record's order took the same 15 passes at the same minutes
over the same events in a parallel and a serial replay of the two-spike recording, then one apart by one event (a world
event stamped at the very instant the finder started, written before it in one run and after in the other), and from
there the runs drifted. With the stamp rule an event of that instant is read and counted alike in either order.

**2. The structure finder, incremental where it can be exact.** One pass on aws's `loops-act` end state (50,000
events; offline, the host, no profiler) took 157 s with main's code: seven builds of stage 1's layers (Record, stocks
and flows, readings, gauges, loops) on the materialization sets the search tried, 87% of it, and the materializations folded over
every event, most of the rest.

- **Kept across passes: what each materialization made of each event** (whether it reads it, the kind of event that takes
  it, its objects: a function of the materialization as written and the event alone), in `modelling3/folds.pickle`, by the
  last window's events: a pass asks only the events new to its window, then folds the objects afresh over the window,
  the same as `workbench.fold_all`. The same pass with the memory of a pass at 40,000 events leaves the same state,
  every draft, structure and summary, byte for byte, as with none.
- **Shared within a pass: each part of a build that reads only what another build has alike** (`Record.memo`): a
  reading against a stock's level at each delay (`structure._tracks`), a controller's decisions against each sensor
  (`loops._fit_one`), the values handed across families (`loops._handed_pairs`), each kept by what it reads
  (`record.fingerprint`: a level or a held value whole, interned). On four dyn cases the search's model, its every
  judged move and its score are the same to the bit as with every build made afresh (and the test fails when two
  levels that differ are taken for one).
- The same pass now takes 98 s (159 with step 1 alone), with the same drafts, structures and summary.
- **Not kept across passes: the builds themselves.** A pass's window is the newest 50,000 of the world's events and its
  cut three quarters of their span, so each pass fits, selects and scores over another span: least-squares
  selections, out-of-sample fits both ways round and code lengths that cannot be carried from one span to the next and
  come out equal. Once the window is full (minute 40 or so of `loops-act`) every number of every build changes each
  pass. A build kept by its events' extent equals a fresh one only while the window grows from a fixed start and the
  cut stays put, which no pass does. For a pass to cost in proportion to its new events the window or the cut would
  have to change: a decision, not made here.

**3. The key finder and the drift checker: tried, and left out.** The same memory for the two blocks' folds of
their sample (what a materialization as written made of an event, kept across runs in the template's state folder, one file
a block) is exact only when kept by all an event says, not its id: the key finder folds an event as written and again
with its cause's item (`inherit`), and a memory kept by the id handed one the other's objects (a two-spike replay took
another path from minute 6). Kept by the id and a digest of the event, it is exact (on aws's end state a drift run and
a key-finder run leave the same state, byte for byte, as without it; a two-spike replay with it and one without make
the same 27 passes and the same 28 changes at the same minutes), but it does not pay: the digest of every event costs
about what asking a materialization about it does. Offline a drift run took 32.9 CPU s where it took 37.0; in aws's replay
the drift checker took 401 CPU s in 156 runs where main's took 310 in 160. It is not pushed (the aws runs below ran
with it: their drift checker's 401 s would be about 310 without, and nothing they decided depends on it). The key
finder's cost is its key search over the sample (13 of its 18 s), not its folds; its sample is already bounded
(`RESERVOIR`), and a search on the new events only, or on a smaller sample, changes which keys it finds.

**4. Process start and model load**, measured, not changed: a block's process takes 0.36 s to start and load aws's
model, 0.16 s of it reading the 38 library templates' YAML to resolve `uses: modelling3`, 0.13 s opening the record.
On aws (`loops-act`, main) the blocks started 923 processes in 120 minutes: at 0.3 s each about 300 of its 6,842 CPU
s, 4%. Not changed this round.

**The replays.** Main at b55be15ec against this round's code (steps 1 and 2 with the floor and the stamp rule; the
aws and two-spike runs also with step 3's block memory, which is not pushed), AI off, 120 minutes of aws's
recordings, 60 of the farm's, 1,200 of the workqueue's; `--serial` runs one child process at a time. Columns: wall time; CPU a simulated hour; the structure finder's passes and their seconds; block runs a
simulated hour; changes made, refused, failed; when the first stock was written; when a loop was found, proposed and
judged; materializations written and the last; target loops written.

| run | min | wall s | CPU s / sim h | passes | finder s | block runs / sim h | made | refused | failed | t stock | t loop found, prop, judged | proj, last | loops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| aws, main | 120.1 | 6820 | 3434 | 34 | 3165 | 530 | 175 | 114 | 22 | 17.1 | 27.0, 90.0, 96.2 | 33, 107.0 | 0/2 |
| aws, this round | 120.1 | 5164 | 2611 | 29 | 1519 | 531 | 165 | 104 | 25 | 17.1 | 10.0, 89.0, 95.2 | 32, 114.3 | 0/2 |
| aws, this round, `--serial` | 120.2 | 5631 | 2834 | 31 | 1795 | 529 | 172 | 105 | 25 | 17.1 | 10.0, 89.0, 95.2 | 36, 114.3 | 0/2 |
| two-spike, main | 120.1 | 1754 | 870 | 33 | 703 | 383 | 42 | 8 | 3 | 14.2 | 83.0, -, - | 12, 92.7 | 0/2 |
| two-spike, this round | 120.1 | 1362 | 690 | 26 | 402 | 367 | 30 | 2 | 2 | 11.2 | 83.0, -, - | 11, 91.1 | 0/2 |
| two-spike, this round, again | 120.1 | 1351 | 688 | 27 | 423 | 364 | 28 | 1 | 2 | 11.2 | -, -, - | 10, 77.7 | 0/2 |
| two-spike, this round, `--serial` | 120.1 | 1366 | 696 | 27 | 425 | 365 | 28 | 1 | 2 | 11.2 | -, -, - | 10, 77.7 | 0/2 |
| two-spike, `--serial`, no memory | 120.1 | 1348 | 685 | 27 | 424 | 366 | 28 | 1 | 2 | 11.2 | -, -, - | 10, 77.7 | 0/2 |
| farm, main | 59.9 | 123 | 118 | 20 | 3 | 263 | 5 | 0 | 0 | 16.0 | 10.0, 17.0, 39.1 | 1, 5.2 | 1/1 |
| farm, this round | 59.9 | 92 | 96 | 11 | 1 | 254 | 5 | 0 | 0 | 16.0 | 10.0, 17.0, 39.1 | 1, 5.2 | 1/1 |
| wq, main | 1198.0 | 1231 | 59 | 51 | 15 | 104 | 10 | 0 | 0 | 386.1 | 759.0, 759.0, 931.0 | 2, 435.3 | 1/1 |
| wq, no floor | 1198.0 | 1204 | 57 | 11 | 3 | 115 | 8 | 0 | 0 | 386.1 | 829.0, 976.0, - | 2, 435.3 | 0/1 |
| wq, this round | 1198.0 | 1146 | 57 | 68 | 21 | 107 | 10 | 0 | 0 | 386.1 | 751.0, 751.0, 931.0 | 2, 435.3 | 1/1 |

Where aws's CPU went (each process's own CPU, from a `sitecustomize` hook):

| process | aws, main: runs, CPU s | aws, this round: runs, CPU s |
|---|---:|---:|
| structure-finder | 34, 3171 | 29, 1526 |
| key-finder | 131, 1478 | 133, 1471 |
| engine | 3, 892 | 3, 801 |
| other | 45, 491 | 45, 478 |
| drift-checker | 160, 310 | 156, 401 |
| validator | 95, 218 | 96, 217 |
| candidate-writer | 106, 83 | 107, 111 |
| candidate-finder | 102, 84 | 102, 83 |
| profiler | 141, 43 | 147, 43 |
| structure-writer | 14, 43 | 17, 36 |
| change-pipeline | 91, 30 | 91, 28 |
| route-ticket | 1, 0 | 1, 0 |
| all | 923, 6842 | 927, 5196 |

**What it saves on aws**: wall time 6,820 s to 5,164 (24% less) and CPU a simulated hour 3,434 to 2,611 (24% less;
round 10E's main took 8,473 s and 4,249 before round 10D), the structure finder's CPU 3,171 s to 1,526 (52% less) in 29
passes where main ran 34. The key finder (1,471 s), the engine (801 s) and the drift checker are now the largest costs
after the structure finder.

**Repeatable?** Serially, yes: two serial two-spike replays of this code (one with the block memory, one without)
make the same 27 passes at the same minutes over the same events and the same 28 changes at the same minutes. In
parallel, more than main but not wholly: a parallel and a serial run make the same first 19 passes, then part at
minute 46, where a change the key finder made 0.15 s later in one run (its run started later in the minute, as the
child processes finished in another order) was accepted 0.1 minute later; earlier versions of this code made the same
30 changes in parallel and serially. A second parallel run took the serial runs' path: the same 28 changes at the same minutes but one accepted 0.1 minute
later, 25 of 27 passes alike. Main's runs part by minute 16 (round 10D: 51, 51, 27 and 48 changes in
four runs). The rest of the parallel spread is the other blocks', not the structure finder's. On aws a parallel and a serial run of this code make the same first 25 passes over the same events (to minute 79) and
the same 159 changes to minute 60, where the key finder's drafts came 0.4 minute apart; 165 and 172 changes in all.

**Same decisions?** Within a pass, yes, to the bit (the shared builds' test on four dyn cases; the fold memories on
aws's end state, the same state byte for byte). The dyn bench, the search on dyn-tuning
and modelling2 on tuning give the same numbers line for line (the search's us/ev 1,913, now 1,648; modelling2's 363 and
366). Across a run, step 1 changes when passes come, which is its point, so a replay takes another path than main's:
on the two-spike recording 28 to 30 changes where main made 42, one or two refused where it had eight, two failed where
three; the first stock written at 11.2 where main's came at 14.2; no target loop written, as before. The farm makes
the same changes at the same minutes; the workqueue too, its loop proposed 8 minutes sooner (751 against 759) and
judged at the same minute (931). On aws: 165 and 172 changes where main made 175, 104 and 105 refused where it had 114, 25 failed where 22; the first
stock written at 17.1, as main's; a loop found at 10 (main 27), proposed at 89 (90) and judged at 95.2 (96.2); no
target loop written, as before.

What's next:

1. **The key finder** now costs about as much as the structure finder on aws: its key search over the whole sample
   each run. A class's result is not its rows' alone (the search's votes, envelope and value index cross classes), so
   keeping one across runs needs care; a bounded sample, stated as such, changes what it finds (the owner's call).
2. **The structure finder's builds** still cost in proportion to the window (98 s a pass at 50,000 events): a pass
   costs in proportion to its new events only with a window or a cut fixed between passes (a window by whole blocks of
   the record, say), a decision.
3. **Parallel replays** still part where blocks finish in another order (a change made a fraction of a second later is
   judged a tenth of a minute later); serial replays repeat.
4. **A process's start and model load** (0.36 s, 0.16 of it the library's YAML) for each block run.
5. **A sensor daemon's clock**: the floor's first version suggests `time.time()` in a `serve` daemon reads the host's
   time in a replay, not the record's; a sensor comparing it with the record's stamps would misread. Worth checking
   against docs/DEVELOPMENT.md, *The clock*.

## After (2026-12-05, round 11A, the host, replays): the pods' lifecycle drafted from their first listing

Before is round 10A's code (branch r10a-owned, `V5`; its rows `aws-V5a`, `aws-V5b`). The hypothesis (10A's next item 1):
with modelling2 drafting the pods' lifecycle (keyed by name, an end state) from the watch's first listing rather than
from its first DELETED, the ReplicaSet loop 10A's diagnostic wrote at 65.6 is written on the bench. Each variant from
a worktree of r10a-owned with its patch, AI off, its own home and VictoriaMetrics, `aws-two-spike` on the same batch
recording as 10A (`aws-batch240.jsonl`) to 120 minutes, each run twice, two aws replays at once at most:

- `v2`: modelling2 knows a watch of objects by its words (`infer.watch_of`): a word field on every one of the
  objects' own events whose values are the words of a change (create, update, delete, in any case and tense:
  ADDED/MODIFIED/DELETED, created/updated/deleted, insert/update/delete), the word of their making once an object and
  early in its life (the record has a pod's MODIFIED before its ADDED in 20 of 44 pods), and its end word known before
  any is seen (the one a stream saying ADDED says: DELETED). The draft's states are `live` (the making) and `deleted`
  (the end, a kind of its own); changes leave the state.
- `v4`: as `v2`, but each kind keeps the state it had (a pod's phase, its kind's word), the end a kind of its own
  placed first, each kind holding the making split in two (its making `added`, the rest a change leaving the state);
  and dyninfer reads an event of a kind saying no state as no step of its object's life (`dyndraft.materializations`),
  so a making and an end is no attribute log to `loops.lifecycle`.
- `v5`: `v4`, and the judge reads an owned valve's moves by folding its materialization (`loopjudge._folded_moves`; 10A's
  next item 2), so a flow whose moves are a few of their kinds' events is a valve too (`loops.FOLDED`): the pods made
  by the change that overtook their ADDED in the record are made by kind `pod`, and the gate on the kind (80%) turned
  the valve away.
- `v6`, what the patch is: `v5`, and an owned controller's line is Theil and Sen's (`dyndraft.robust_line`): the
  passes a ReplicaSet made before its record said the new replicas (read at an error of 0, actions 5 and 8) pulled the
  least squares line to 1.12 + 0.85·error, which held out on passes that act on the error exactly scored a skill of
  -1.5 to -0.5; the robust line is 0 + 1.0·error.

| run | code | loops R | RS loop found / proposed / judged / written | first pod stock | wall | cpu s | cpu s/sim h | pass |
|---|---|---:|---|---|---:|---:|---:|---|
| aws-V5a, V5b (10A) | r10a-owned | 0/9 | - (unexpressed, no setpoint) | 21 (pod-ip) | 1913, 1897 s | 1957, 1937 | 978, 968 | fail |
| aws-D3, D5 (10A, pods declared) | V5 + pods | 1/9 | 45 / 55 / 65.6 / 65.6 | 55 | 2177, 2292 s | 2211, 2292 | 1105, 1146 | fail (hpa) |
| aws2-v2a, v2b | v2 | 0/9 | 74 / - (unexpressed: no flow holds its objects) | none of the pods | 1590, 1630 s | 1617, 1647 | 808, 823 | fail |
| aws2-v4a, v4b | v4 | 0/9 | 66 / 66, 69 (on instance-pending: wrong) / - / - | 58.3, 68.3 | 1751, 1749 s | 1789, 1786 | 894, 892 | fail |
| aws2-v5a, v5b | v5 | 0/9 | 45 / 59 / no verdict (skill -0.5 on 15 passes) / - | 58.3 | 1726, 1723 s | 1776, 1771 | 887, 885 | fail |
| aws2-v6a, v6b | v6 | **1/9** (sign right, lag x1.07) | 53 / 59 / **66.5 / 69.7** (12 passes, skill 0.88) | 58.3 | 1645, 1644 s | 1689, 1689 | 843, 844 | fail (hpa) |
| farm-v3..v6 | v3..v6 | 1/1 | 17 / 39.1 | | | | 95 to 112 | PASS |
| wq-v3..v6 | v3..v6 | 1/1 (lag x1.61) | 759 / 931 | | | | 55 to 61 | PASS |

farm and the workqueue are round 10A's line for line at every variant. The regress checks (`v2`, `v4`, `v6`; on the
host, Docker being down) are 10A's to the digit: the search on dyn-tuning (stocks R 0.78, flows R 0.73, loops P 0.80,
loops R 0.50, cascades 3/6, bits 7783), dynbench line for line, modelling2 on tuning (key 0.82, ev F1 0.95, states
0.65, finish 0.53) but for `v2` (states 0.63: aws-6's pods lost their phases to `live`, why `v4` keeps each kind's
state; with it the only change on aws-6 is the autoscalers' `deleted` end).

What it shows, and why:

- **The ReplicaSet loop is written on the bench, at 69.7, both runs.** modelling2 drafts `k8s` (the pods, keyed by
  name) with its `deleted` end at 2.3; once pods are deleted (43.4) modelling3 finds its live pods a stock at 48,
  written at 58.3 after the judge's hold-out; the loop on it, owned (its error object by object, R2 0.57), is proposed
  at 59 as the stock is written, passes 12 passes held out at 66.5 (skill 0.88, slope 1.22 against 1.0) and is
  written at 69.7. 10A's diagnostic, its pods declared, wrote it at 65.6: the four minutes are the stock (48 here, 45
  there) and the accept after the verdict.
- **Each piece was needed.** Drafting the watch alone (`v2`) gives no stock: dyninfer read a lifecycle whose changes
  leave the state as an attribute log. With the stock (`v4`) the owned loop was not found: half the pods are made by a
  MODIFIED the record has before their ADDED, so the make flow's moves were 64% of their kind's events, under the 80%
  the judge needed to read a valve by its kind; the loop found instead was on `instance-pending`, never judged. Judged
  by folding (`v5`), the loop on the pods is found and proposed at 59 but cannot pass: its least squares line's
  intercept (1.12) came from two passes made before their setpoint's record. The robust line passes at once.
- **CPU and wall fell** (843 s/sim h against 978; 1645 s wall against 1913): the record's pods are read as one
  materialization's objects from the start, not redrafted at 45.6.
- hpa stays unwritten: it waits for the pods' stock and flows the ReplicaSet loop holds (the HPA's own loop structure
  is round 10C's).

On `aws` (`loops-act`), one replay of `v6` (from r10a-owned, before 11D's cheaper replay; for about 30 of its
minutes the full unit suite ran beside it in the container): 0/9 as main's `aws-base-loopsact`; 34 materializations, the
first stock at 13.1, every loop found by 7 to 13 and unexpressed ("its valves' objects are in no materialization");
11221 s wall and 5661 CPU s a simulated hour against the base's 8473 s and 4249, not comparable for the load beside
it. There the pods' watch classes are split by their app (its stocks `k8s-api`, `pod-ip-api`: a state per app, not a
lifecycle), so the pods' making and end are not the materialization's states: the next step on that recording.

Not done here, next: the stock is found only once pods have ended (48): `loops.lifecycle` wants a fifth of the objects
to have left their first state, though the watch's end is drafted from minute 2 (accepting a predicted end would move
the proposal to about 48 and the write to about 64); the first listing is still also drafted keyed by IP (`pod-ip`,
joined with the load balancer's targets) because a name seen once at 0.2 minutes reads as a record; and the replay on
`aws` (loops-act).

## Round 12A: the pods' lifecycle across the app split, and the ReplicaSet loop on `loops-act` (2026-12-05, the host, replays)

Before is github main at d3f77def7 (rounds 11A and 11D). The hypothesis (11A's finding): on `loops-act` the search
splits the pods' watch events by their service account (each app's) and by the watch's own verb, so the pods are
drafted as a state per app (`k8s-api`, `pod-ip-api`) or with `ADDED` and `MODIFIED` as their states, and no
materialization holds their making and end. An app is an attribute of a pod and a verb no state. AI off; each run its own
home and VictoriaMetrics on a free port; one replay at a time, other agents' work beside them; 120 minutes of `aws`
(the `loops-act` recording, seed 10), 60 of the farm's, 1,200 of the workqueue's.

- `v1`: modelling2 tells a watch's kinds apart by neither its verb nor an attribute of its objects
  (`draft.candidate`: classes that differ only so are one kind, named by what is left, `pod` or the phase `pending`,
  `running`; the verb is never the state field; where the kinds are several states of the objects' lives each keeps
  its own state after the making). Siblings of one source and type (keyed by the same field, one shape, one's fields
  within the other's) are one kind of object whatever else their groups hold (`joins.SIBLINGS_ANY`: the pending pods,
  joined with the scheduler's events naming them, and the running ones, joined with their metrics).
- `v2`: `v1`, and an owned pass's setpoint is its object's record up to 5 s after the pass's **last** move, not its
  first (`loops.OWNED_END`, in dyninfer and the judge alike): on `loops-act` a ReplicaSet makes a pass's pods over
  several seconds, and a new one's first record says 0, the next 9 s after its first pod.
- `v3`, what is pushed: `v2`, and the judge names an owned valve's moves by what the object's events say
  (`loopjudge._folded_moves`), as dyninfer does (`loops.lives`): 115 of 281 pods made by minute 54 entered the
  materialization on a kubelet Event about them (it arrives before their ADDED), which says no `pod-template-hash`; the judge
  dropped their making and kept their end, so it read web's live pods as 9 where 22 were alive.

| run | code | loops R | RS loop found / proposed / judged / written | judge's verdict | wall | cpu s/sim h | pass |
|---|---|---:|---|---|---:|---:|---|
| aws-v6 (11A, loaded) | 11A | 0/9 | 7 (unexpressed: its valves' objects in no materialization) | - | 11221 s | 5661 | fail |
| aws-base1 | main | 0/9 | 7 (unexpressed: its valves' objects in no materialization) | - | 6438 s | 3265 | fail |
| aws-v1a | v1 | 0/9 | 7 / 49 / 65.8 / - | failed: skill -7.15 on 49 passes (slope 0.10 held out, 0.75 fitted) | 5815 s | 2945 | fail |
| aws-v2a (stopped at 80) | v2 | 0/9 | 7 / 49 / 65.8 / - | failed: skill -6.64 on 49 | - | - | fail |
| aws-v3a | v3 | **1/9** (sign right; lag 1 s, the truth's 30) | 7 / 49 / **54.6 / 59.7** | passed: skill 0.69 on 14 passes (slope 0.82 held out, 0.75 fitted) | 5771 s | 2918 | fail (hpa; the lag) |
| farm-v1, farm-v3 | v1, v3 | 1/1 | 10 / 17 / 39.1 / 39.1 | | 90 s, 86 s | 94.5, 90.2 | PASS |
| wq-v1 | v1 | 1/1 (lag x1.61) | 751 / 751 / 931 / 931 | | 1165 s | 57.7 | PASS |

One run each of `v1` and `v3` (`v2`'s stopped once its verdict was in): a second could not be fitted in the evening,
one replay at a time. The regress checks are 11A's to the digit with `v1` and `v3`: modelling2 on tuning (key 0.82, ev
F1 0.95, states 0.65, finish 0.53), the search on dyn-tuning (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50,
cascades 3/6, bits 7783), dynbench line for line. `aws-two-spike` was not replayed this round.

What it shows, and why:

- **The pods are one lifecycle from the first minutes.** On main the `k8s` and `pod-ip` materializations hold `api` (the
  first app's class) and `pod` holds `ADDED`, `MODIFIED`; with `v1` they hold `pod` and `deleted` (and a `running`
  pod materialization beside them), and the stock of live pods (`k8s-pod`) is written by minute 49. The ReplicaSet loop is
  found on it with owned decisions (each pod-template-hash's passes, R² 0.57 at 60 minutes, 127 decisions) and proposed
  at 49, where the oracle (10B) put the earliest its own records allow at 25.
- **The judge failed it for two reasons of its own reading, not the loop's.** Read after a pass's first move, the
  setpoint of a pass made over several seconds is the record before it (a new ReplicaSet's 0); `v2` reads it after the
  last move, and offline the held-out passes then follow the error with skill 0.50 (against -0.03). The judge still
  failed it (-6.64), because it named each pod's making by the event that made it, and a third of the pods were made
  by a kubelet Event about them; named by what their events say (`v3`), the same record gives 0.47, and the run
  passed it at 54.6 and wrote it at 59.7.
- **Its lag is written as 1 s** (the truth's 30): the loop's period is read off its records, which come in bursts a
  second apart on this recording (1.19 s), and its lag is half of it. The bench wants the lag within x2.
- **Cost**: main on `loops-act` with 11D's cheaper replay, 3265 CPU s a simulated hour and 6438 s wall
  (11D's own measurement: 2611 and 5164); `v1` and `v3` 2945 and 2918, `v3`'s with the unit suite beside it for
  15 of its minutes.

What's next:

1. The owned loop's period and lag: a controller whose decisions are passes decides once a pass (its passes' spacing,
   minutes here), not once a record; its lag the time from a record to its pass's moves.
2. The HPA over the ReplicaSet (the cascade; the oracle says knowable at 23): its sensor is a reading (CPU), which
   modelling3 cannot say as a loop's sensor yet (round 10C), and its decision sets the ReplicaSets' setpoint.
3. The duplicate pod materializations (`k8s`, `pod-ip` keyed by address, `pod-2` of the running pods alone) and the
   ReplicaSets and nodes the kubelet's Events name, which enter `k8s`'s first state as pods do (`k8s-pod` counts them).

## AI labels the programs' candidates (2026-12-06, insight step 7, main at 28ffddcf9, the host, fast replay)

`numbers/ailabel.py` between the structure finder and the writer (docs/MODELLING3.md, *AI labels the programs'
candidates*), measured with `fast.py --dynamics ailabel_stage:dyn` against `ailabel_stage:base` (the same pipeline,
modelling3 and the shapes finder, no labels), seeds 1-3, three labellers (Opus unless said). The answers are kept by
the candidates (`AILABEL_KEEP`), so a rerun costs nothing and gives the same table.

```sh
AILABEL_KEEP=/tmp/keep uv run python fast.py table --seeds 1,2,3 --dynamics ailabel_stage:dyn --out OUT ...
uv run python ailabel_stage.py cost OUT       # each run's dollars, calls and counts
uv run python ailabel_stage.py accuracy OUT   # the labellers' own sign, lag, setpoint on the true loops drafted
```

| bench | base -> labelled | AI cost |
|---|---|---|
| tuning (8 cases x 3 seeds) | every column the same but fulfil `lsp` 0.00 -> 0.50 (its setpoint 0 labelled in place of the line's crossing at 1.4) | Opus $7.6, 69 calls ($0.13-0.39 a run, 11-36 s); Sonnet $3.2, the same table |
| decoys (sched, ar, ff x 8 cases x 3 seeds) | the same (`dcy`, `lpP`, claims) but fulfil's `lsp`; no loop accepted on any decoy stream | $26.5, 216 calls |
| held-gen1..3 x 3 | the same (`lp` 0: their loops are found and kept at claim level, then wait for a flow the writer never drafts) | $3.4 |
| aws x 3 | `lp` 0.44 -> 0.56, `lsgn` 0.44 -> 0.56, `llag` 0.37 -> 0.44, `lpP` 1.00 -> 1.00 (Sonnet: 0.44, no reaction agreed) | Opus $0.47-0.53 a run (38-54 s); Sonnet $0.21-0.24 |

- **What the labels add is on the candidates the programs could not settle.** On aws the labellers agreed on one
  reaction a seed the shapes finder found too weak to draft alone: seed 1 an incident mitigated after it is identified
  (matched to incident-response, its lag 193 s short of the truth's 600-3000), seeds 2-3 a pod Scheduled after
  FailedScheduling (matched to cluster-autoscaler by behaviour, lag in range; strictly the autoscaler's downstream
  effect, not its act). On the tuning cases the programs had already read the loops; the one gain is a setpoint.
- **The labels alone are no better than the programs' numbers on the loops found** (`accuracy`, 18-21 true loops
  drafted on tuning): Opus sign 0.94, lag 0.82, setpoint 0.86 against the drafted 1.00, 0.92, 0.86; Sonnet 1.00, 0.90,
  0.91 against 1.00, 0.90, 0.93. So a program's sign, law or carried setpoint is never replaced, as designed.
- **Precision held, and the labellers see the decoys.** On the 72 decoy streams the decoy family was labelled "not a
  controller" by all three 62 times (5 of them against a loop the program found: asked in the Inbox), split 7 times,
  and agreed on once but refused by the re-check. Answered as the labellers say, those 5 program decoy claims go;
  nothing true on these benches was labelled "not" (on aws two program loops the behavioural matcher credits were).
- **Splits and disagreements are questions**, never writes: 7 over the 24 tuning runs (5 splits, mostly on a sign;
  one sign the program's fit contradicts, autoscale's reconcile, where the program is right; one planner the timing
  null refused), 7 over the 3 aws runs (6 program loops the labellers call no controller, 1 split).

## Round 13A: the owned loop's period and lag, the HPA's cascade on a reading, the pods' duplicates (2026-12-06, the host, replays)

Before is github main at 3d75b4e9d (round 12A; its `aws-v3a` row). AI off; each run its own home and VictoriaMetrics
on a free port; one replay at a time, other agents' work beside them; 120 minutes of `aws` (`loops-act`), 120 of
`aws-two-spike` (`aws-batch240.jsonl`), 60 of the farm's, 1,200 of the workqueue's.

- `v1`: **an owned controller's period and lag read off its passes** (`loops.owned_timing`). A ReplicaSet writes a
  record for each object it acts on, about a second apart, so its period was read as 1.2 s and its lag as half of it.
  Its passes (its objects' passes taken together, 10 s apart at most) come a minute apart or right after the HPA's:
  the period is their median gap (about 50 s), and the lag the mean wait from a change at a random moment to the next
  pass (the gaps' second moment over twice their first, gaps three times the median or longer left out as nothing to
  do; for a regular controller, half its period), plus the median time from a pass's start to its moves (about 5 s).
  The record before a pass was no help for the lag: on this recording a ReplicaSet's status is stamped after the
  pods it made, so the latest record before a pass is the pass before (26 s median). An owned loop's lag is never
  refitted on the other numbers its records carry (`sensor_lags`).
- `v2` to `v4`, stopped part way: `v1`, and the HPA's cascade (below) as it was built; each stopped run showed one
  more thing in the way (the old handed cascade replacing the read loop; the search replacing it by a surrogate's
  screen; the model check refusing an auxiliary with no cause and a goal with no feedback).
- `v5`, `v6`: **the HPA over the ReplicaSet, on its reading**, and the duplicates (`v6` is `v5` with a merge's
  narrowing keeping the values in between; what is pushed):
  - an HPA's records were part of the `deployment` materialization's catch-all kind `other`, with the cluster's Events
    about pods, so the family was an object family and never a controller's. The records of a materialization's kind that
    no stateful materialization's objects are made of are now a family of their own (`record.REST`: `deployment.other-rest`,
    the HPAs' 271 records by minute 60); a list of one map in an event is read as that map (`record.ONE_LIST`: the
    HPA's one metric, `status.currentMetrics[0]...averageUtilization`, and its target).
  - `loops.read_loop`: a controller whose records carry, object by object, a level it holds and hands on (desired
    replicas) beside a reading (CPU): the level's change from the object's record before against the reading of the
    same record or the one before, in its units or as a share, out of sample (R² 0.2, halves agreeing), a record at
    a bound its records carry for the object (min and max replicas) left out as capped; its records of one shape read
    apart from the rest of the family (`loops.shapes`). Its setpoint the constant its records carry near where the
    line crosses no change (the target, 60). It is a cascade's outer loop when its level is, object by object, the
    inner owned loop's setpoint (each app's ReplicaSets' `spec.replicas` summed, within a quarter, four records in
    five: a rollout's surge). Its lag is half its period and the reading's age when it decides.
  - the draft says the reading as an auxiliary: the field added to the materialization's kind (`dyndraft.reading_sensor`,
    anchored to the kind's line so a moved file refuses the edit), read by SQL (the mean over the objects), driven by
    the inner loop's stock (CPU falls as the pods come: the loop is seen closed), its goal at the target and its block
    setting the inner goal. The outer loop is written under the owner's policy (the owner, 2026-12-05), no longer
    always the owner's; on a reading it is held out object by object (`loopjudge._held_out_read`) and verified so.
    The joint search keeps a loop read off a controller's own records (owned or on a reading: `proposers.FIXED`);
    the handed cascade never replaces a read loop.
  - **duplicates**: a merge takes of the dropped materialization only what names the kept one's objects (a kind whose
    objects are none of the kept one's left out; one whose objects are partly so narrowed by a field telling them
    apart: an Event's `involvedObject.kind`; a kind the sample holds none of left out), and a materialization holding
    another's lifecycle again (most of its keyed events the other's, its objects one each: `pod-ip` by address,
    `pod-2` of the running pods, `node-4` beside `node-3`) is removed with modelling's own parts once the other has
    stocks; a cleanup whose edit went stale while held out is looked for again at once. Written and tested but **off**
    (`CLEANUP_NARROW`, not replayed): a materialization's own kinds about other kinds of object narrowed by that field.

| run | code | loops R | RS: prop / judged / written, lag (truth 30) | HPA: found / prop / written, lag (truth 45) | wall | cpu s / sim h | pass |
|---|---|---:|---|---|---:|---:|---|
| aws-v3a (12A) | main | 1/9 | 49 / 54.6 / 59.7, 1 s (x0.03) | - | 5771 s | 2918 | fail |
| aws-v1a | v1 | 1/9 | 49 / 54.6 / 59.7, 35 s (x1.17) | - (a wrong loop proposed at 114) | 5236 s | 2657 | fail (hpa) |
| aws-v2a, stopped at 68 | v2 | 1/9 | 48 / 54.7 / 59.2, 36 s | found 27; replaced at 56 by the handed cascade on `node-3-node`, failed | - | 2555 | fail |
| aws-v3a, stopped at 77 | v3 | 1/9 | 46 / 49.8 / 56.1, 36 s | replaced by the search's surrogate at 56, failed | - | 2477 | fail |
| aws-v4a, stopped at 75 | v4 | 1/9 | as v3 | 27 / 59 / failed at 59.1: `auxiliary-without-causes`, `missing-feedback` | - | - | fail |
| aws-v5a | v5 | **2/9** | 46 / 54.6 / 56.6, 36 s (x1.2) | 27 / 57 / **67.3**, 45 s (x1.0), setpoint 60, skill 0.26 on 29 held out | 6275 s | 3191 | **PASS** |
| aws-v6a | v6 | **2/9** | 48 / 54.7 / 58.0, 36 s (x1.2) | 27 / 59 / **69.5**, 45 s (x1.0), skill 0.26 on 27 | 5659 s | 2870 | **PASS** |
| aws-v6b | v6 | **2/9** | 49 / 54.7 / 59.1, 35 s (x1.17) | 27 / 60 / **70.6**, 45 s (x1.0), skill 0.27 on 26 | 7047 s | 3307 | **PASS** |
| aws2-v6a, v6b (11A) | 11A's v6 | 1/9 | 59 / 66.5 / 69.7 (x1.07) | not knowable by 120 (10B) | 1645 s | 843 | fail (hpa) |
| aws2-base1 | main | 1/9 | 57 / 65.7 / 68.3 (x1.07) | - | 1362 s | 710 | fail (hpa) |
| aws2-v1a | v1 | 0/9 | 67 / still testing at 114 | - | 1486 s | 770 | fail |
| aws2-v5a | v5 | 1/9 | 59 / 66.5 / 69.6 (x1.03) | - | 1323 s | 689 | fail (hpa) |
| aws2-v6a | v6 | 1/9 | 59 / 66.5 / 69.6 (x1.03) | - | 1417 s | 732 | fail (hpa) |
| aws2-v6b | v6 | 1/9 | 59 / 66.5 / 69.6 (x1.03) | - | 3912 s (the unit suite beside it) | 851 | fail (hpa) |
| farm-v5 | v5 | 1/1 | 17 / 39.1 / 39.1 | | 74 s | 77.6 | PASS |
| wq-v5 | v5 | 1/1 (lag x1.61) | 751 / 931 / 931 | | 939 s | 47.3 | PASS |
| farm-v6 | v6 | 1/1 | 17 / 39.1 / 39.1 | | 182 s (the unit suite beside it) | 127 | PASS |

Both suites pass (the unit suite's three time-bound tests that failed beside a replay pass alone). The regress checks with the pushed code are 12A's to the digit: modelling2 on tuning (key 0.82, ev F1 0.95, states
0.65, finish 0.53), the search on dyn-tuning (stocks R 0.78, flows R 0.73, loops P 0.80, loops R 0.50, cascades 3/6,
bits 7783), dynbench line for line.

Rebased onto main with the insight round's claims (`dyninfer/claims.py`), shapes and model forms, which landed meanwhile: the replays above are of this round's code on 12A's main. On the rebased code, offline on 12A's record at minute 60, stage 1 still finds the ReplicaSet loop (owned, lag 37 s) and the HPA's (on its reading, lag 45 s, setpoint 60), the HPA's draft leaves no new model finding and is judged on its reading, not held for the owner; not replayed.

What it shows, and why:

- **The aws target passes, in three runs of three** (`v5`, `v6` twice): the ReplicaSet loop with its lag within x1.2,
  and the HPA's loop written at 67 to 70 as the outer loop of the cascade, on the CPU its records carry, its lag 45 s
  where the truth says 10 to 80, its setpoint the target 60, its sign right. Stage 1 finds it from minute 27; it waits
  for its inner loop's goal (written at 56 to 59), and is judged on its decisions held out (skill 0.26: the HPA's
  tolerance and its five-minute stabilisation leave many records that change nothing).
- **The two-spike recording holds** (1/9 in three runs, the ReplicaSet loop at 69.6, lag x1.03, as 11A's 69.7). `aws2-v1a`'s 0/9 is
  one path of several: the same code's stock came at 48 and its loop's proposal at 67, too late for 12 held-out
  passes before 120 on a recording that acts little after 70; main and `v5`, `v6` take the 57 to 59 path.
- **The duplicates are partly cleaned.** `node-4` (a copy of `node-3`) and a superseded `version-by-stage-status` go;
  `pod-ip` and `pod-2` are found as copies of `k8s` at 13 and 29 but their removal went stale while held out (other
  changes moved the lines), and when looked for again `k8s` had no stocks yet, then the drift checker's six cleanups
  a day were spent. `k8s` still holds the nodes' and ReplicaSets' Events in its first state in these runs: the `event`
  kind came with its first draft (12A's sibling joins), not with the merge, so the merge's narrowing does not reach it;
  `CLEANUP_NARROW` narrows it (offline on 12A's model: 128 to 114 objects in `pod` at minute 60, every node and
  ReplicaSet gone), but it is off until a replay shows it.
- **Cost**: 2870 and 3307 CPU s a simulated hour for `v6` (main 3265 in 12A's run, 2918 for 12A's code), wall 5659 and 7047 s (the
  second with the regress benches beside it for a while). The HPA's family and its numbers add a controller the search fits each pass.

What's next:

1. `CLEANUP_NARROW` replayed, and the six-a-day cleanup budget for a replay's two hours (it is real hours, not the
   record's).
2. The HPA's held-out skill (0.26): its stabilisation window (down only to the largest of the last five) as a cap, as
   a bound is.
3. The bench's matcher names a loop deciding on `deployment.other-rest` by its period and lag alone (its kind word is
   `otherrest`): it matched `hpa` here; a matcher by what it hands on would be surer.

## Integration: one modelling3 (2026-12-06, the insight build order on main, the host, fast replay)

Before is main at 2df5f4178 (the instrument alone); after is main with the object front end, the per-object shapes
drafted in modelling3's own pass (and judged by being found again held out), the claims tests, the hazard score, the
AI labelling step (off by default) and round 13A. `fast.py`'s default dynamics stage is now that whole pass
(`shapes_stage:dyn` and `ailabel_stage:base` are the same pipeline; `ailabel_stage:dyn` adds the labellers). Means
over seeds; aws's 9 seeds recorded with `fast.py`'s `aws@N`.

| bench | before → after |
|---|---|
| tuning, 8 cases x 3 | lp 0.46 → 0.71, lpP 0.90 → 0.88, lsgn 0.46 → 0.71, llag 0.41 → 0.66, lsp 0.38 → 0.46; typ 0 → 0.67-1.00, rel 0 → 1.00 where relations exist; inventory stR 0.50 → 1.00, accounts stR 0 → 0.33; lagged lp 0 → 1.00, autoscale 0.50 → 1.00 |
| decoys (sched, ar, ff), 72 runs | decoy loops drafted 3 → 1, claims on a decoy 52 → 8, true claims 84 → 76, lp 0.46 → 0.67, lpP 0.87 → 0.94 |
| aws, 9 seeds | lp 0.12 → 0.36 (AI on 0.42, $0.50 a run), lpP 1.00 → 0.94; strictly the ReplicaSet's convergence 8/9 and the HPA's law 9/9 (0/9 before) |
| held-gen1..3 x 3 (held out) | lp 0.17 / 0 / 0.33 → 0 / 0 / 0: the claims' closure test refuses their true loops as open (their flow to a cloud is never drafted); sts 0.92 → 0.67 / 0.92 / 0.75 (the object front end) |
| OCEL-CL, OCEL-OM (held out) | pj 0.71 → 0.71, 0.50 → 0.33; no loop drafted |

The shapes read the newest 250,000 events (`modelling3.SHAPES_MOST`), not the search's 50,000: on 2 of 9 aws seeds
the 50k window held no convergence nor law. A run of aws takes 800-1400 s on the host under load (materializations most of
it), 1100-1500 s before. The full tables: the integration card's scoreboard.
