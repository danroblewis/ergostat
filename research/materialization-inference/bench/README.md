# A benchmark for materialization inference

This benchmark scores a method that infers materializations from a raw event record. It checks whether the method finds the kinds
of object, their keys, which events belong to each object, and each object's lifecycle. It is built so that a method
is never scored on the data it was tuned on. It follows the owner's rule that field names are meaningless strings:
every score is given twice, once with the names and once with every name replaced by a hash. Everything here is
standard-library Python. Only the `modelling2` method needs ergostat installed, so run that one with `uv run`. Nothing
in ergostat was changed.

## What is in it

| file | what it does |
|---|---|
| `gen.py` | the synthetic generators: seeded simulations, each written with its answer key |
| `real.py` | the real datasets, made with the spike's own makers and answer keys (`../make_aws_data.py`, `../score.py`'s `aws_truth` and `dev_truth`, `../truth_dev.py`) |
| `blind.py` | the name-blind transform for events and their answer key |
| `scorer.py` | the method's output format, the matching rules, the metrics and the summary table |
| `methods.py` | the methods: `modelling2` (ergostat's own inference, the baseline) and `blob` (a floor) |
| `traps.py` | the known traps of the shared structure score (`score.judge`): each synthetic case's true structure against it with one known mistake made (a key of few values, a constant, records, two kinds sharing an id merged, two that never meet merged, a restarting number as the key, a lifecycle cut, a field left uncoded), scored by the codes alone and by `judge` (`uv run python traps.py --suite all`) |
| `bench.py` | makes the datasets and runs a method on a suite |
| `compare.py` | every modelling method on the same datasets at the same budget and seed, one table (below) |
| `dyngen.py` | the dynamics datasets: simulated systems with stocks, flows, control loops and cascades, each with its answer key (below, *Dynamics*) |
| `dynscore.py` | the dynamics scorer: stocks, flows, conservation, loops, cascades, decoys and held-out skill |
| `dynbase.py` | the layered baseline's stage 2 (modelling_least_squares' `lsqdynamics`) as dynamics the scorer reads |
| `dynbench.py` | the dynamics scorer's self-check, and the baseline rows that need no budget |
| `methods_dynamics.py` | the joint structure search's stage 1, the layered baseline: modelling2's materializations, then `ergostat/numbers/dyninfer` (stocks of states and of quantities, flows, loops, cascades, a predictor, the bits score) |
| `methods_search.py` | the joint structure search's stage 3: modelling2's materializations, then `ergostat/numbers/dyninfer/search` improving the whole structure by the joint score (`run`, `run_greedy`, `run_population`) |
| `dyntraps.py` | the joint score's trap test (stage 2): the true structure against itself with one known mistake made |
| `dyncost.py` | the search's cost against the record's size (5k, 20k, 50k events) |

**A dataset** is a directory with three files:

- `events.jsonl`: ergostat events (`id`, `time`, `type`, `source`, `item`, `causedby`, `data`).
- `truth.jsonl`: one line per event, `{"id", "of": [[TYPE, OBJECT, STATE], ...]}`. It lists every object the event
  is about and that object's state after the event. An event can be about several objects, and the list is empty for a
  reading or for noise.
- `key.json`: each object type's key paths for each kind of event, its states, its start and finished states, and its
  attributes.

**The synthetic cases** (`gen.py`). Every event also carries a `meta` block of things that are not objects: two
constants, a unique id on every event, a host with a few values, and a float.

| case | what it tests |
|---|---|
| `single` | An order with one string key. Every lifecycle step (created, paid, shipped, delivered, cancelled, refunded) is its own event type with its own fields. It also has queue-depth readings. |
| `composite2` | A ticket keyed by (org, number). The number restarts in each org, so neither field alone is unique. |
| `composite3` | A job keyed by (region, cluster, seq). No single field and no pair is unique. It also has node readings, and the node names also appear as values on the job events. |
| `numeric` | An invoice with an integer id. The id sits under a different path on each of five event types (`invoice.id`, `doc_no`, `applies_to`, `ref[]`, `target.id`), next to amounts and payment numbers drawn from the same range. |
| `longlife` | Subscriptions and documents that last the whole record, with dozens of events each, mixed in with many short sessions. |
| `shared` | A CI run and its steps (1:N, a step keyed by run and step name). A rollout is named by its run's number, so it is another object with the same value. Issues and pull requests take numbers from one sequence. |
| `overlap` | A dispatch event that is about an order, a courier and a vehicle at once. A transfer that is about two accounts (`from`, `to`). |
| `logtext` | Every event has one type (`worker/log`). The job and user ids are inside log messages (`Job 4f2a1c started on w-3`). It also has readings and noise written as log lines. |
| `mix` | All of the cases in one record. |

**The real datasets**:

- `aws`: every examples/aws-sim simulator run in batch mode. The answer key is every object kind the simulators emit
  (`real.aws_truth`): the simulators' own checker (`check_streams.py`) for the kinds it folds, and, read from the
  simulators' code, Kubernetes Deployments, ReplicaSets and HorizontalPodAutoscalers (keyed by uid), a Kubernetes
  Event as an event about its involvedObject, TerminateInstances, every instance or task a call starts, and an
  organization's updates. Readings (metric series, the access log's requests) are about no object. It holds no key
  paths, so keys are scored by how events are grouped into objects. (Before 2026-12-02 the key had the checker's kinds
  only: 13 to 15 kinds where it now has 17 or 18, and the autoscalers, each a status every minute, are now most of its
  events about objects. The baseline table below is from before.)
- `dev`: the factory project's own ergostat record, 30,209 events, scored against the materializations ergostat folds it
  into (by `item`). It is the owner's record. It is read from `~/.ergostat/ergostat-factory-*/events/head.jsonl` (or
  `--record`) and is never committed. No suite holds it, and the bench never builds or reads it unless asked for by
  its exact name with the explicit flag: `bench.py run --suite heldout --only dev --allow-dev` (or `real.py dev OUT
  --allow-dev`). `--only dev` without the flag is an error, and so is an unknown dataset kind (never a fallback).

**Splits.** The `tuning` suite holds every synthetic case at seed 101 and aws-sim at seed 6. Tune a method on it
as much as you like. The `heldout` suite holds the same generators at seed 202, aws-sim at seed 11. The dev
record, real data kept for scoring only, is in no suite (above). Do not look at the held-out suite while tuning. Every dataset is
also scored two ways:

- `all`: the method infers on the whole record and is scored on the whole record.
- `time`: the method infers on the first 60% of the record and labels the last 40% with what it inferred. It is scored
  on that 40% only.

**Name-blind.** `blind.py` replaces every key under `data` with `f` plus 7 hex digits of a salted hash, keeping the
nesting. The same name always gives the same hash. By default it also hashes the values of `type` and `source`, and
the kind in an `item` (`--keep-types` turns this off). The answer key's paths and family names are mapped the same
way. Values are never touched.

**A method** is `f(events, apply_to=None) -> [materialization]`. It infers from `events` only. It labels `apply_to`, or
`events` when `apply_to` is None, with what it inferred. A materialization is
`{"name", "members": {event_id: {object_id: state_after}}, "finished": [...], "key": ..., "attributes": ...}`.
Membership may overlap. You can pass any `module:function` to `--method`.

**The metrics** (`scorer.py` docstring has the exact rules). Each true type is matched to the inferred materialization
with the best F1 of event membership. A true type counts as *found* at an F1 of 0.5 or more.

| column | what it means |
|---|---|
| `T`, `P` | the number of true types, and the number of inferred materializations that hold scored events |
| `types R` | the share of true types found |
| `types P` | the share of inferred materializations whose events are at least half one true type's. The rest are spurious. |
| `key` | true types whose objects are grouped right inside the matched materialization: each true object in one inferred object, and each inferred object holding one true object (90% of objects both ways) |
| `ev P/R/F1` | event membership over (event, true type) pairs. Each materialization labels its events with the type it matches. |
| `states` | found types whose inferred states tell the true states apart: purity and completeness of 0.8 or more. The state names do not need to match. |
| `finish` | Of the true types whose scored events reach a finished state, the found ones whose inferred finished states map exactly onto the true ones. |
| `splits`, `merges` | `splits`: true types whose events are spread over two or more materializations. `merges`: materializations that are the best match for two or more true types. |
| `obj spl`, `obj mrg` | the share of true objects of the found types that are split, and of inferred objects that are merged |
| `us/ev` | the method's wall time per event it read, including labelling |

`selfcheck` gives the answer key itself to the scorer as a method. It must score 1.0 everywhere, and it does on all 84
runs. It then scores `blob` as a floor (one materialization per source and type, one object per event).

## How to run it

```sh
cd research/materialization-inference/bench
python3 bench.py selfcheck                     # the scorer checked; makes the small datasets on the way
uv run python bench.py run --suite tuning      # the baseline (modelling2) on the tuning suite, small sizes
uv run python bench.py run --suite heldout --size medium --out heldout.json --detail
uv run python bench.py run --suite tuning --only composite3,numeric --conditions blind --splits time
python3 bench.py run --method mymethods:infer  # any method, without ergostat
python3 gen.py composite3 /tmp/c3 --seed 7 --events 100000   # one dataset by hand
```

**Self-healing** (`heal.py`, modelling2 step 9): `gen.py --drift rename|rename-key|newkind|keyformat` changes a
record upstream halfway (`gen.drift`: an attribute's field renamed, the key's field renamed, a new kind of event about
the objects, the key's values in another format; the answer key says what changed, `key["drift"]`, and what each
event is about is unchanged). `heal.py` infers and writes materializations on the first 40% of the record, then reads 24
windows to its end, each written materialization re-scored, watched and repaired as ergostat's healer does
(`ergostat/numbers/projinfer/heal.py`), every repair written at once:

```sh
uv run python heal.py --cases single,composite2,numeric,longlife,overlap --seeds 101,103,104,105   # tuning
uv run python heal.py --seeds 202 --out heal-heldout.json                                         # held-out, once
```

Sizes: `small` is 5k events per synthetic case, 20k for the mix, and 1 day of aws-sim (about 33k events). `medium` is
50k per case, 200k for the mix, and 4 days of aws-sim (about 123k). `large` is 200k per case, 1M for the mix, and 8
days of aws-sim. The dev record always has 30,209 events. Datasets are cached under `data/`, which git ignores. Delete
a dataset's directory to make it again.

## Comparing the methods

`compare.py` runs every modelling method on the same datasets at the same wall-clock budget and seed, and writes one
table. The methods are `modelling2` (`methods.modelling2`, which takes no budget) and the `run` of each `methods_X.py`
whose template `modelling_X` ships with ergostat: the 22 templates of uses.MODELLINGS (`python3 compare.py methods`
lists them; the drivers `methods_ensemble`, `methods_linear`, `methods_prototypes` and `methods_relax` are reached
through their templates). Any `MODULE:FUNC` can be added to `--methods`.

- **A unit** is one method on one dataset, one condition (names or blind), one split (all or time), one seed and one
  budget. Each unit runs in its own process with `PYTHONHASHSEED=0` and `ERGOSTAT_HOME` in a temporary folder (never
  ~/.ergostat). It is killed at `budget * grace + slack` seconds (1.5 and 60 by default) and recorded as `timeout`.
  modelling2 has no budget of its own, so on a large record it can time out where the anytime methods stop in time.
- **Results are JSONL**, one line per unit appended as soon as it ends (`--out`, by default `data/compare.jsonl`). The
  line holds the scorer's summary, the seconds, µs per event, the anytime curve (the method's own `curve` points,
  thinned to 100) and the proposed-change counts. **It is resumable**: run the same command again and the units already
  in the file are skipped. `--retry` runs again the ones that timed out or failed.
- **The suites** are `tuning` and `heldout` (synthetic cases and aws-sim). The dev record is never run here. Datasets are
  made on the way and cached in `data/`, as `bench.py` does.
- **The table** (`compare.py table`, also printed at the end of a run) has one line per method, or per method and
  dataset with `--by dataset`. Its columns are runs, ok, timeout and error, then the means of `types R`, `types P` and
  `ev F1` over the runs. `key`, `states` and `finish` are shares of the true types (or of those that finish), summed
  over the runs. Then come µs per event, `budget used` (seconds over budget, for methods that take one), `t90 s` (the
  seconds until the method's own objective had moved 90% of the way from its first value to its last, the anytime
  curve in one number) and how many runs gave a curve.
- **Proposed changes.** A method whose module sets `CHANGES` after a run, `{"proposed", "simulated", "dry_run",
  "verified", "reverted"}` (each a count), has those counts summed in the table. They show how many of its proposed
  changes to the model passed the simulation on the record, the dry run, and verification later, and how many were
  reverted. The columns appear once any method reports them. None does yet.

```sh
uv run python compare.py run --budget 120                            # everything: 23 methods, both suites (hours)
uv run python compare.py run --methods modelling2,perceptron --suites tuning --only single,composite3,mix \
    --budget 30 --out data/smoke.jsonl                               # a smoke, about 2 minutes
python3 compare.py table --out data/smoke.jsonl --by dataset --markdown
```

The long comparison has not been run. A 2-minute smoke (2026-12-02, in the container: modelling2 and perceptron;
`single`, `composite3` and `mix` at seed 101; names and blind; all and time; budget 30 s) ran 24 units, all ok. The two
methods scored the same: types R 1.00 on single and composite3, and 0.97 with ev F1 0.92 on mix. perceptron used 8% to
37% of its budget and reached t90 in about 2 s. Its µs per event were 355 to 553, against modelling2's 392 to 571.

## The baseline: modelling2

These results are from `uv run python bench.py run --suite all --size small --detail` on 2026-12-02, run on this
Mac while other sessions were running, so the timings are rough. The method is modelling2 as score2.py drives it: the
events folded in chunks of 5,000, the key search, drafting and validation (fitness 0.95) run whenever a family is due,
then the validated candidates compiled and the record folded through them. The rows for seed 101 and for aws-6 are
the tuning suite. The rows for seed 202, aws-11 and dev are the held-out suite. The method was not tuned on either
here: this is the baseline.

What it says, in short:

- **It does well on single-key lifecycles.** `single` is perfect under both conditions and both splits. On aws-sim it
  finds 58 to 75% of the kinds, with event F1 of 0.62 to 0.74, and the key is right for 7 to 9 of them. That is close
  to the spike's own result.
- **It does not find composite keys.** `composite2` gives no materialization. `composite3` is keyed by `meta.env`, a
  constant, and holds 21% of the jobs' events.
- **Ids inside free text are not found.** `logtext` gives nothing.
- **The same id under different paths works only with the names.** `numeric` finds the invoice with the names, at
  recall 0.69 because two of its five event types are left out. Name-blind it finds nothing. The method joins integers
  by their field names, so it fails once the names are hashed.
- **Long lifecycles are lost.** On `longlife`, documents (dozens of updates each) are taken whole but keyed by
  `editor`: the objects are merged. Subscriptions are found at 15% recall. The short sessions are missed entirely
  with the names and are perfect name-blind, so the method's name heuristics hurt here.
- **Overlap.** Only one type in `overlap` is grouped right. The order, courier and vehicle in one dispatch event are
  not all taken.
- **Parent and child.** On `shared` with the names, steps are keyed by `meta.env` (a constant) and runs are missed.
  The rollout named by its run's number is keyed right but has recall 0.44. Pull requests are right. Name-blind,
  every type is found and 4 of 5 are keyed right.
- **Finished states.** On the mix, the finished states are right for 2 to 4 of the 15 types that reach one.
  modelling2's drafts declare no finished states. The ones scored here are what ergostat itself shows for a
  materialization that declares none (`finish_of`: the states no object left).
- **The dev record with the names gives almost nothing.** modelling2 drops ergostat's own events (`unexplained.own`:
  source `ergostat`, types `ergostat.*`) on purpose. Name-blind, the source and types are hashed, so it reads them, and
  finds 4 to 6 of the 16 kinds.
- **Speed.** About 50 to 700 µs per event. aws-sim is the slowest.

Not run here: `medium` and `large` (up to a 1M-event mix: generating it takes 16 s and 0.7 GB). From score2's run,
modelling2 takes about 2 minutes on 123k aws-sim events, so a full medium run takes hours.

| dataset | names | split | events | T | P | types R | types P | key | ev P | ev R | ev F1 | states | finish | splits | merges | obj spl | obj mrg | us/ev |
|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---|---|---:|---:|---|---|---:|
| single-101 | names | all | 5002 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 181 |
| single-101 | names | time | 2001 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 96 |
| single-101 | blind | all | 5002 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 156 |
| single-101 | blind | time | 2001 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 92 |
| composite2-101 | names | all | 5000 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 87 |
| composite2-101 | names | time | 2000 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 53 |
| composite2-101 | blind | all | 5000 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 85 |
| composite2-101 | blind | time | 2000 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 52 |
| composite3-101 | names | all | 5003 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 103 |
| composite3-101 | names | time | 2002 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.34 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 66 |
| composite3-101 | blind | all | 5003 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 100 |
| composite3-101 | blind | time | 2002 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.34 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 66 |
| numeric-101 | names | all | 4629 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 0.69 | 0.82 | 1/1 | 0/1 | 0 | 0 | 0% | 0% | 147 |
| numeric-101 | names | time | 1852 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 0.63 | 0.77 | 1/1 | 0/1 | 0 | 0 | 0% | 0% | 91 |
| numeric-101 | blind | all | 4629 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 86 |
| numeric-101 | blind | time | 1852 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 56 |
| longlife-101 | names | all | 5001 | 3 | 3 | 0.33 | 1.00 | 0/3 | 1.00 | 0.17 | 0.29 | 0/3 | 0/3 | 0 | 0 | 100% | 91% | 45 |
| longlife-101 | names | time | 2001 | 3 | 3 | 0.33 | 1.00 | 0/3 | 1.00 | 0.09 | 0.17 | 0/3 | 0/3 | 0 | 0 | 100% | 27% | 35 |
| longlife-101 | blind | all | 5001 | 3 | 4 | 0.67 | 1.00 | 1/3 | 1.00 | 0.91 | 0.95 | 1/3 | 1/3 | 0 | 0 | 1% | 9% | 143 |
| longlife-101 | blind | time | 2001 | 3 | 4 | 0.67 | 1.00 | 1/3 | 1.00 | 0.94 | 0.97 | 1/3 | 1/3 | 0 | 0 | 1% | 3% | 95 |
| shared-101 | names | all | 5000 | 5 | 4 | 0.80 | 1.00 | 3/5 | 1.00 | 0.47 | 0.64 | 3/5 | 3/5 | 0 | 0 | 0% | 43% | 118 |
| shared-101 | names | time | 2000 | 5 | 3 | 0.60 | 1.00 | 2/5 | 1.00 | 0.41 | 0.58 | 2/5 | 2/5 | 0 | 0 | 0% | 35% | 72 |
| shared-101 | blind | all | 5000 | 5 | 5 | 1.00 | 1.00 | 4/5 | 0.86 | 0.86 | 0.86 | 3/5 | 3/5 | 1 | 1 | 0% | 29% | 181 |
| shared-101 | blind | time | 2000 | 5 | 4 | 1.00 | 1.00 | 4/5 | 0.82 | 0.56 | 0.66 | 3/5 | 3/5 | 0 | 1 | 0% | 25% | 95 |
| overlap-101 | names | all | 5000 | 4 | 3 | 0.50 | 1.00 | 1/4 | 1.00 | 0.30 | 0.46 | 2/4 | 1/2 | 0 | 1 | 1% | 0% | 114 |
| overlap-101 | names | time | 2000 | 4 | 2 | 0.50 | 1.00 | 1/4 | 1.00 | 0.29 | 0.45 | 2/4 | 1/2 | 0 | 1 | 3% | 0% | 75 |
| overlap-101 | blind | all | 5000 | 4 | 3 | 0.50 | 1.00 | 1/4 | 1.00 | 0.29 | 0.45 | 2/4 | 1/2 | 0 | 1 | 1% | 0% | 111 |
| overlap-101 | blind | time | 2000 | 4 | 4 | 0.50 | 1.00 | 1/4 | 1.00 | 0.29 | 0.45 | 2/4 | 1/2 | 0 | 1 | 3% | 0% | 72 |
| logtext-101 | names | all | 5003 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 47 |
| logtext-101 | names | time | 2002 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 38 |
| logtext-101 | blind | all | 5003 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 48 |
| logtext-101 | blind | time | 2002 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 36 |
| mix-101 | names | all | 19832 | 18 | 11 | 0.44 | 1.00 | 3/18 | 1.00 | 0.34 | 0.51 | 5/18 | 2/15 | 0 | 1 | 0% | 11% | 205 |
| mix-101 | names | time | 7933 | 18 | 12 | 0.39 | 1.00 | 3/18 | 1.00 | 0.31 | 0.47 | 5/18 | 2/15 | 0 | 1 | 1% | 2% | 116 |
| mix-101 | blind | all | 19832 | 18 | 14 | 0.56 | 1.00 | 5/18 | 0.95 | 0.37 | 0.54 | 6/18 | 4/15 | 1 | 2 | 0% | 10% | 220 |
| mix-101 | blind | time | 7933 | 18 | 18 | 0.50 | 1.00 | 5/18 | 0.94 | 0.35 | 0.51 | 6/18 | 4/15 | 1 | 2 | 1% | 2% | 128 |
| aws-6 | names | all | 32913 | 14 | 15 | 0.71 | 0.80 | 9/14 | 0.59 | 0.84 | 0.70 | 4/14 | 3/10 | 1 | 0 | 0% | 19% | 597 |
| aws-6 | names | time | 13166 | 12 | 11 | 0.58 | 0.73 | 7/12 | 0.66 | 0.82 | 0.73 | 4/12 | 3/8 | 1 | 0 | 0% | 0% | 305 |
| aws-6 | blind | all | 32913 | 14 | 15 | 0.71 | 0.80 | 9/14 | 0.65 | 0.84 | 0.73 | 5/14 | 3/10 | 1 | 0 | 0% | 19% | 719 |
| aws-6 | blind | time | 13166 | 12 | 12 | 0.75 | 0.75 | 8/12 | 0.67 | 0.83 | 0.74 | 5/12 | 3/8 | 0 | 0 | 0% | 1% | 425 |
| single-202 | names | all | 5000 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 167 |
| single-202 | names | time | 2000 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 98 |
| single-202 | blind | all | 5000 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 159 |
| single-202 | blind | time | 2000 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 1.00 | 1.00 | 1/1 | 1/1 | 0 | 0 | 0% | 0% | 98 |
| composite2-202 | names | all | 5003 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 87 |
| composite2-202 | names | time | 2002 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 60 |
| composite2-202 | blind | all | 5003 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 86 |
| composite2-202 | blind | time | 2002 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 59 |
| composite3-202 | names | all | 5000 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 106 |
| composite3-202 | names | time | 2000 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 70 |
| composite3-202 | blind | all | 5000 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 101 |
| composite3-202 | blind | time | 2000 | 1 | 1 | 0.00 | 1.00 | 0/1 | 1.00 | 0.21 | 0.35 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 65 |
| numeric-202 | names | all | 4604 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 0.69 | 0.82 | 1/1 | 0/1 | 0 | 0 | 0% | 0% | 151 |
| numeric-202 | names | time | 1842 | 1 | 1 | 1.00 | 1.00 | 1/1 | 1.00 | 0.64 | 0.78 | 1/1 | 0/1 | 0 | 0 | 0% | 0% | 90 |
| numeric-202 | blind | all | 4604 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 93 |
| numeric-202 | blind | time | 1842 | 1 | 0 | 0.00 | 0.00 | 0/1 | 0.00 | 0.00 | 0.00 | 0/1 | 0/1 | 0 | 0 | 0% | 0% | 56 |
| longlife-202 | names | all | 5000 | 3 | 4 | 0.33 | 1.00 | 0/3 | 1.00 | 0.21 | 0.34 | 0/3 | 0/3 | 0 | 0 | 100% | 95% | 51 |
| longlife-202 | names | time | 2000 | 3 | 2 | 0.00 | 1.00 | 0/3 | 1.00 | 0.02 | 0.04 | 0/3 | 0/3 | 0 | 0 | 0% | 0% | 30 |
| longlife-202 | blind | all | 5000 | 3 | 5 | 0.67 | 1.00 | 1/3 | 1.00 | 0.91 | 0.95 | 1/3 | 1/3 | 0 | 0 | 1% | 10% | 148 |
| longlife-202 | blind | time | 2000 | 3 | 4 | 0.33 | 1.00 | 1/3 | 1.00 | 0.82 | 0.90 | 1/3 | 1/3 | 0 | 0 | 0% | 0% | 85 |
| shared-202 | names | all | 5001 | 5 | 4 | 0.80 | 1.00 | 3/5 | 1.00 | 0.46 | 0.63 | 3/5 | 3/5 | 0 | 0 | 0% | 46% | 114 |
| shared-202 | names | time | 2001 | 5 | 4 | 0.60 | 1.00 | 2/5 | 1.00 | 0.71 | 0.83 | 2/5 | 2/5 | 1 | 0 | 0% | 33% | 87 |
| shared-202 | blind | all | 5001 | 5 | 4 | 1.00 | 1.00 | 4/5 | 0.80 | 0.55 | 0.65 | 3/5 | 3/5 | 0 | 1 | 0% | 33% | 154 |
| shared-202 | blind | time | 2001 | 5 | 5 | 1.00 | 1.00 | 4/5 | 0.86 | 0.86 | 0.86 | 3/5 | 3/5 | 1 | 1 | 0% | 23% | 141 |
| overlap-202 | names | all | 5000 | 4 | 3 | 0.50 | 1.00 | 1/4 | 1.00 | 0.30 | 0.46 | 2/4 | 1/2 | 0 | 1 | 1% | 0% | 119 |
| overlap-202 | names | time | 2000 | 4 | 3 | 0.50 | 1.00 | 1/4 | 1.00 | 0.29 | 0.45 | 2/4 | 1/2 | 0 | 1 | 3% | 0% | 76 |
| overlap-202 | blind | all | 5000 | 4 | 3 | 0.50 | 1.00 | 1/4 | 1.00 | 0.29 | 0.45 | 2/4 | 1/2 | 0 | 1 | 1% | 0% | 112 |
| overlap-202 | blind | time | 2000 | 4 | 5 | 0.50 | 1.00 | 1/4 | 1.00 | 0.28 | 0.44 | 2/4 | 1/2 | 0 | 1 | 3% | 0% | 80 |
| logtext-202 | names | all | 5001 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 52 |
| logtext-202 | names | time | 2001 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 39 |
| logtext-202 | blind | all | 5001 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 53 |
| logtext-202 | blind | time | 2001 | 2 | 0 | 0.00 | 0.00 | 0/2 | 0.00 | 0.00 | 0.00 | 0/2 | 0/1 | 0 | 0 | 0% | 0% | 38 |
| mix-202 | names | all | 19857 | 18 | 12 | 0.39 | 1.00 | 3/18 | 0.99 | 0.33 | 0.50 | 4/18 | 2/15 | 0 | 2 | 4% | 9% | 233 |
| mix-202 | names | time | 7943 | 18 | 12 | 0.50 | 1.00 | 3/18 | 0.92 | 0.45 | 0.60 | 4/18 | 2/15 | 0 | 2 | 3% | 6% | 161 |
| mix-202 | blind | all | 19857 | 18 | 17 | 0.56 | 1.00 | 5/18 | 0.95 | 0.37 | 0.54 | 7/18 | 3/15 | 1 | 2 | 0% | 10% | 302 |
| mix-202 | blind | time | 7943 | 18 | 17 | 0.56 | 1.00 | 5/18 | 0.91 | 0.52 | 0.66 | 5/18 | 3/15 | 0 | 2 | 1% | 5% | 187 |
| aws-11 | names | all | 33167 | 15 | 18 | 0.60 | 0.83 | 9/15 | 0.57 | 0.68 | 0.62 | 4/15 | 3/10 | 2 | 0 | 0% | 1% | 630 |
| aws-11 | names | time | 13267 | 13 | 14 | 0.62 | 0.79 | 8/13 | 0.64 | 0.78 | 0.70 | 5/13 | 2/8 | 2 | 0 | 0% | 0% | 389 |
| aws-11 | blind | all | 33167 | 15 | 17 | 0.60 | 0.82 | 9/15 | 0.60 | 0.68 | 0.64 | 4/15 | 3/10 | 2 | 0 | 0% | 1% | 638 |
| aws-11 | blind | time | 13267 | 13 | 13 | 0.62 | 0.77 | 8/13 | 0.64 | 0.78 | 0.70 | 5/13 | 2/8 | 2 | 0 | 0% | 0% | 305 |
| dev | names | all | 30209 | 16 | 1 | 0.06 | 1.00 | 1/16 | 1.00 | 0.00 | 0.00 | 1/16 | 0/1 | 0 | 0 | 0% | 0% | 7 |
| dev | names | time | 12084 | 14 | 0 | 0.00 | 0.00 | 0/14 | 0.00 | 0.00 | 0.00 | 0/14 | 0/1 | 0 | 0 | 0% | 0% | 6 |
| dev | blind | all | 30209 | 16 | 13 | 0.44 | 0.77 | 4/16 | 0.78 | 0.03 | 0.07 | 6/16 | 0/1 | 2 | 1 | 20% | 0% | 227 |
| dev | blind | time | 12084 | 14 | 10 | 0.36 | 0.80 | 3/14 | 1.00 | 0.81 | 0.89 | 5/14 | 0/1 | 2 | 1 | 6% | 0% | 127 |

## Self-healing (modelling2 step 9), 2026-12-02

`heal.py`, small (5k events a case), PYTHONHASHSEED=0, cases single, composite2, numeric, longlife and overlap. A window
is 1/40 of the record (24 after the materializations are written); the change is in window 4. "delay" and "time to repair"
are in windows after the change (medians); "false alarms" are alarms on materializations other than the changed type's,
most of them reading the changed events too (an organization's materialization keyed by the renamed number, a second
materialization of the same subscriptions); "objects split" is the share of the changed type's objects held under two keys
or more. keyformat is not run on integer keys (numeric: one format).

Tuning (seeds 101, 103, 104, 105):

| drift | runs | found drifting | delay (windows) | repaired | additive | breaking | time to repair | healed | false alarms | repairs | F1 written -> healed | objects split written -> healed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 20 | 0 | - | 0 | 0 | 0 | - | 0 | 0 | 0 | 0.964 -> 0.964 | 0.000 -> 0.000 |
| rename | 20 | 15 | 0 | 15 | 15 | 0 | 0 | 15 | 0 | 15 | 0.964 -> 0.964 | 0.000 -> 0.000 |
| rename-key | 20 | 20 | 0 | 20 | 20 | 0 | 0 | 20 | 1 | 21 | 0.151 -> 0.964 | 0.000 -> 0.000 |
| newkind | 20 | 16 | 0 | 16 | 16 | 0 | 1 | 16 | 2 | 18 | 0.837 -> 0.938 | 0.000 -> 0.000 |
| keyformat | 16 | 12 | 0 | 12 | 0 | 13 | 0 | 12 | 1 | 13 | 0.975 -> 0.975 | 0.263 -> 0.000 |

Held-out (seed 202, run once, at the end):

| drift | runs | found drifting | delay (windows) | repaired | additive | breaking | time to repair | healed | false alarms | repairs | F1 written -> healed | objects split written -> healed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 5 | 0 | - | 0 | 0 | 0 | - | 0 | 0 | 0 | 0.977 -> 0.977 | 0.000 -> 0.000 |
| rename | 5 | 4 | 0 | 4 | 4 | 0 | 1 | 4 | 0 | 4 | 0.977 -> 0.977 | 0.000 -> 0.000 |
| rename-key | 5 | 5 | 0 | 5 | 5 | 0 | 0 | 5 | 2 | 5 | 0.151 -> 0.977 | 0.000 -> 0.000 |
| newkind | 5 | 4 | 1 | 4 | 4 | 0 | 1 | 4 | 1 | 5 | 0.846 -> 0.950 | 0.000 -> 0.000 |
| keyformat | 4 | 3 | 0 | 3 | 0 | 3 | 0 | 3 | 0 | 3 | 0.992 -> 0.992 | 0.291 -> 0.000 |

Not found or not repaired: a new kind of event about objects of a key of several fields (composite2: orphans are found
by whole key values); a renamed attribute no event carries after the change (longlife: its subscriptions are created
before it); a key's format changed in lives shorter than a window (overlap: no object is cut, nothing to repair). No
additive drift was repaired by a breaking change, and with no drift nothing was repaired.

## Dynamics

The datasets above have truth only for materializations. `dyngen.py` adds seven whose truth is also the **dynamics**: what
the stocks are, the flows between them, the control loops and their cascades. Each is a minute-by-minute simulation of
a system, emitting ordinary events (orders, items, instances, readings, a controller's decisions), so the same
materialization scorer reads it, and beside `events.jsonl`, `truth.jsonl` and `key.json` it writes `dynamics.json`.

| case | what it is | stocks | loops | cascade | disturbance | decoy |
|---|---|---|---|---|---|---|
| `workqueue` | items arrive, wait, are served by agents, finish or are abandoned; a PI staffing controller reads the depth gauge every 15 min and calls agents in (on 10-20 min later) or sends idle ones off | waiting, in service; agents off, called, on (a pool: no clouds) | staffing: waiting -> agents, sign +, lag about 22 min | none (depth 1) | arrivals: a daily cycle and a 3-hour surge at 3x | dashboard views: follow the queue 30 min late, r 0.72 with it |
| `autoscale` | batch jobs on instances of two slots; instances boot in 3-6 min, are drained when idle, and are sometimes lost (their jobs fail) | queued, running jobs; pending, running, draining instances | scaler: queued -> desired count (sign +); group: running -> launches and drains (sign -) | scaler sets the group's setpoint (depth 2) | a 4-hour load spike at 2.5x; instances lost | a published load forecast: the daily cycle without the spike |
| `inventory` | one product: customer orders ship from stock or wait backordered; purchases arrive in 1-2 days | units on hand and on order (quantities the events carry, not object counts); orders placed and backordered; purchases open and in transit | reorder: on hand -> purchases, every 4 h (sign -); planning: backorders -> the reorder target, daily (sign +) | planning sets reorder's target (depth 2) | demand (a 2-day promotion at 2x); shrinkage | the dock's temperature: a daily cycle in phase with the orders |
| `accounts` | **the wrong root.** The record is API requests (about 83% of its events, two each, a clean lifecycle and its own key): the obvious first materialization. The system is customers, seen only through those requests: a customer's state changes when a lifecycle route is served (signup, invite, subscribe, trial-expired, cancel); its other requests are about it and leave its state | customers waitlisted, on trial, active; requests have none (served in a second: only the cloud) | onboarding: trials -> invitations from the waitlist every 2 h, to hold 10 (sign -) | none (depth 1) | signups (a campaign at 3x over 15% of the record) | the API's latency |
| `fulfil` | **a dormant backlog.** Orders are picked, packed, and booked with the carrier by a dispatcher every 5 min; the carrier's link is down once (5 h, 30% in): every booking fails and the order is held, then released 15 a run once it is back | orders queued, packed, **held** (0 in about 96% of the bins: `dormant`, with its flows and its loop; the outage is in `failures`) | dispatch: packed -> bookings (sign +); retry: held -> releases (sign +, dormant) | none (depth 1) | orders | the conveyor's speed |
| `farm` | **a pool held full.** 20 render slots filled from the backlog every 5 min; demand is above capacity most of the day, so the pool sits at its limit (18 +- 1.3 at a bin's end) while about 2 jobs a bin pass through; waiting jobs are cancelled at 1/4 h | the backlog; the jobs rendering (the pool) | dispatcher: rendering -> admissions, setpoint the limit (sign -) | none (depth 1) | submissions, and 80 jobs dropped at once halfway | the electricity price |
| `lagged` | **sensor lag beyond a bin.** A scaler acts every 5 min on a queue-depth reading delivered 30 min late (six bins); workers are ready 3-5 min after a launch, so the pool runs out of phase with the queue | messages waiting, processing; workers stopped, starting, running | scaler: waiting (read 30 min late, `sensor_delay_s`) -> workers, sign +, lag about 36 min | none (depth 1) | messages (a 2-hour surge at 2.5x) | a disk's use, a daily sawtooth |

Generic names only. Each case's days scale with `--size` (7, 4, 21, 21, 5, 2 and 2 days at `small`, 3,500 to 6,300
events each). They are in neither `tuning` nor `heldout`, so those suites and their tables are unchanged: `dyn-tuning`
(seeds 101, 102, 103) and `dyn-heldout` (seeds 202, 203, 204) name them, every case at each seed.

**The traps** are what the joint structure search (docs/proposals/joint-structure-search.md) must get past before its
search stage:

- `accounts`: a method that roots on the requests and only edits locally stays there: no edit of the request materialization
  makes a customer, whose state is a route on the requests' events. Its request stocks are spurious (in flight for a
  second: nothing at the grid's step), its customer stocks missing. The customer materialization is reached only by keying
  the same events by `customer`.
- `fulfil`: `held` earns nothing on held-out prediction (0 after the cut) and costs description, so a search scored on
  fit alone would drop it. The scorer never penalises keeping it (it matches as any stock does, and a stock still after
  the cut is outside the skill's average), and the `dormant` column says whether it was kept.
- `farm`: the pool's level barely moves while its flows are large, so a stock found from level variance alone, or a law
  of the flows on the pool's level, sees almost nothing; the loop is in the flows, not the level.
- `lagged`: the scaler's action follows the queue as it was six bins ago, so a loop looked for at a lag of a bin or two
  finds nothing, and its true lag (period's half + the reading's delay + boot) is what the `lag` column checks.

**The truth** (`dynamics.json`, `dyngen.py`'s docstring has every field): each stock's level at the end of every bin of a
grid (15 min, 5 min, 1 h); the *sinks* (the finished states objects pile up in: the cloud); each flow's ends (a stock or
the cloud), kind (`valve`, `disturbance`, `internal`), the events that count it, its law in words and its count in
every bin; each loop's sensor, setpoint (a number, or the outer loop for a cascade), what it acts on, sign, lag and
period; the cascades and their depth; the disturbances; the decoys (a sample-and-hold series). Every level is the running
sum of the flows recorded into and out of it, so the truth conserves exactly.

**A method's dynamics** is the module attribute `DYNAMICS` after a run, as `CHANGES` is: stocks (a level series),
flows (ends and moves), loops (sensor, setpoint, acts on, sign, lag) and `predict(t_end, h, step)`, which must use only
the events up to `t_end` (`dynscore.py`'s docstring). **Nothing is matched by name**: an inferred stock is the true
stock its series correlates with best (r 0.9 or more, one to one), so the scores are the same name-blind; a flow
matches by its ends; a loop by its sensor and what it acts on.

| column | what it means |
|---|---|
| `stocks P/R`, `flows P/R`, `loops P/R` | precision and recall of each layer (a stock that matches a sink is the cloud: neither right nor spurious) |
| `clouds` | inferred flows with an end outside / true ones |
| `conserv` | the share of the inferred stocks' change their own inferred flows leave unexplained (0: they conserve) |
| `sign`, `lag` | of the matched loops, the share with the right sign, and with the lag within a factor of 2 |
| `cascade`, `depth` | true cascade pairs found / true; the longest chain of loops found / true |
| `decoy` | inferred flows or loops built on a stock that matches a decoy |
| `dormant` | the dormant stocks kept / true (`fulfil`'s held orders): keeping one costs nothing; leaving it out lowers stocks R |
| `skill 1`, `skill h` | held out: `1 - SSE/SSE(persistence)` of `predict` one bin and `horizon` (6) bins ahead, from each bin after the time split's cut, on the method's own series of each matched stock, averaged over the true stocks that move (an unmatched one counts 0) |
| `bits` | the method's own joint score of what it inferred, when it gives one (`DYNAMICS["bits"]`: held-out code length plus structure, docs/proposals/joint-structure-search.md section 3; fewer is better). Comparable between models of one dataset, not between datasets |

`compare.py` adds these columns once any run has them (a method with no dynamics shows `-`); `dynbench.py selfcheck`
gives the answer key to the scorer (all 1.0, conservation 0, every dormant stock kept, on all 84 runs of each suite); `dynbench.py baseline` prints three rows
that need no budget: `persistence` (the true stocks, nothing changes: skill 0), `stage2-true`
(`dynbase.on_true_materializations`: stage 2 given the answer key's materializations), `dyninfer-true` (stage 1 of the joint
structure search given them) and `oracle` (`--only-method NAME,...` runs some).

```sh
python3 dynbench.py selfcheck --suite dyn-tuning
python3 dynbench.py baseline --suite dyn-heldout --conditions names --splits time --markdown
uv run python compare.py run --methods least_squares,modelling2 --suites dyn-tuning,dyn-heldout --budget 60 \
    --out data/dyn-compare.jsonl
python3 dyngen.py inventory /tmp/inv --seed 7 --events 50000    # one dataset by hand
```

### The baseline (2026-12-03)

`least_squares` is modelling_least_squares with its stage 2 (`methods_least_squares.py`, `DYNAMICS` from
`dynbase.layered`: each validated materialization's states as stocks, transitions as flows, `lsqdynamics` laws fitted on the
training events); `compare.py`, in the container, budget 60 s, both suites, names and blind, both splits (168 runs, all
ok, 1.4 to 3.1 s each; each row the 12 runs of a case's three seeds in a suite: names and blind score the same). `key`
is the share of true materializations keyed right.

| dataset | key | stocks P | stocks R | flows P | flows R | clouds | conserv | loops R | cascade | depth | decoy | dormant | skill 1 | skill h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| workqueue tuning (101/102/103) | 0.62 | 0.94 | 0.47 | 0.93 | 0.52 | 38/48 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | -0.25 | 0.02 |
| workqueue held-out (202/203/204) | 0.62 | 0.94 | 0.45 | 0.92 | 0.51 | 38/48 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | -0.22 | -0.06 |
| autoscale tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 72/72 | 0.00 | 0.00 | 0/12 | 0.0/2.0 | 0 | 0/0 | 0.06 | 0.15 |
| autoscale held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 72/72 | 0.00 | 0.00 | 0/12 | 0.0/2.0 | 0 | 0/0 | 0.11 | 0.08 |
| inventory tuning | 1.00 | 1.00 | 0.56 | 1.00 | 0.52 | 48/96 | 0.00 | 0.00 | 0/12 | 0.0/2.0 | 0 | 0/0 | -0.17 | -0.08 |
| inventory held-out | 1.00 | 1.00 | 0.50 | 1.00 | 0.45 | 42/96 | 0.00 | 0.00 | 0/12 | 0.0/2.0 | 0 | 0/0 | -0.08 | -0.01 |
| accounts tuning | 0.50 | 0.33 | 0.22 | 0.00 | 0.00 | 16/48 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.00 | 0.19 |
| accounts held-out | 0.50 | 0.33 | 0.22 | 0.00 | 0.00 | 16/48 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.00 | 0.20 |
| fulfil tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 12/12 | -0.42 | -0.96 |
| fulfil held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 12/12 | -0.20 | -0.84 |
| farm tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.03 | -0.42 |
| farm held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.02 | -0.26 |
| lagged tuning | 0.83 | 0.89 | 0.55 | 0.77 | 0.46 | 30/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | -0.22 | 0.05 |
| lagged held-out | 0.83 | 0.89 | 0.55 | 0.77 | 0.46 | 30/36 | 0.00 | 0.00 | 0/0 | 0.0/1.0 | 0 | 0/0 | -0.27 | -0.08 |

Seeds 101 and 202 of `workqueue`, `autoscale` and `inventory` score as they did before the new cases but where the
scorer was fixed: it held several points at one instant by their largest value, not the last (ten orders booked at once
read as none booked), which charged stage 2 a conservation residual it did not have (0.09 and 0.16 on `inventory`, 0.01
on `autoscale-101`) and moved its skill on `inventory-202` (-0.14 / 0.04 before, -0.08 / -0.04 now) and on
`autoscale-101` by 0.01. Held in the order given, every row conserves.

Stage 2 given the true materializations (`dynbench.py baseline`, time split, names; blind the same), the range over the six
seeds:

| method | dataset | stocks P | stocks R | flows R | conserv | loops R | dormant | skill 1 | skill h |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| stage2-true | workqueue | 1.00 | 1.00 | 1.00 | 0.00 | 0 | | -0.28 to -0.15 | -0.10 to 0.13 |
| stage2-true | autoscale | 1.00 | 1.00 | 1.00 | 0.00 | 0 | | -0.03 to 0.20 | -0.04 to 0.29 |
| stage2-true | inventory | 1.00 | 0.67 | 0.64 | 0.00 | 0 | | -0.31 to -0.08 | -0.22 to -0.02 |
| stage2-true | accounts | 0.75 | 1.00 | 1.00 | 0.00 | 0 | | -1.00 to -0.06 | -1.00 to -0.55 |
| stage2-true | fulfil | 1.00 | 1.00 | 1.00 | 0.00 | 0 | 1/1 | -1.00 to -0.08 | -1.00 to -0.47 |
| stage2-true | farm | 1.00 | 1.00 | 1.00 | 0.00 | 0 | | -0.16 to 0.02 | -0.90 to -0.27 |
| stage2-true | lagged | 1.00 | 1.00 | 1.00 | 0.00 | 0 | | -0.26 to -0.15 | -0.29 to 0.15 |

What it says:

- **Stocks and flows of object states are found when the materialization is.** On the first three cases stage 2's stocks are
  true ones (precision 0.94 to 1.0), and its flows conserve. On `workqueue` modelling's materializations miss the agents (key 0.62), so
  recall is about 0.45; given the true materializations it is 1.0.
- **The wrong root holds.** On `accounts` modelling keys the requests and not the customers (key 0.50): of the one or two
  stocks it names, at most one is a customer stock (stocks R 0.22, no flow found). Even given the true materializations, the
  requests' in-flight stock is spurious (precision 0.75), and the laws predict the customers worse than persistence.
- **The dormant backlog is kept, at no cost on the score**: stage 2 keeps every state of a materialization it finds, so
  `held` is kept on every run (12/12 a suite). Its skill on `fulfil` is the worst of any case (-0.84 and -0.96 at 6
  bins): laws fitted on a record with one outage in it predict the stocks badly after it.
- **The pool held full** is found (its state is a materialization's), and one bin ahead stage 2 is level with persistence
  (0.02, 0.03), but at 6 bins it is far worse (-0.26 and -0.42): its laws know nothing of the limit the dispatcher
  holds.
- **The late sensor** is invisible to stage 2 (it has no loops); about half of `lagged`'s stocks are found (recall
  0.55: modelling's worker materialization is right on some seeds only), and it predicts worse than persistence one bin
  ahead.
- **Quantities are never found.** `inventory`'s units on hand and on order are sums of `qty` fields, not counts of
  objects in a state; stage 2 cannot name them, so the reorder loop's sensor and actuator are missing, and the units'
  flows with them: recall 0.67 at best.
- **No loops, no cascades, depth 0**, on every case. Stage 2 has no notion of a controller.
- **It does not predict better than persistence**: one bin ahead -0.42 to 0.11 on modelling's materializations. Each flow's
  law is a share of its own materialization's source state, so service as idle agents allow, launches as the scaler wants,
  purchases as the review decides, admissions as slots free up, are all unexplained across materializations; and arrivals
  from outside are forecast at their mean rate.
- **Decoys** were never used: stage 2 reads no readings.

### Stage 1 of the joint structure search: the layered baseline (2026-12-03)

`methods_dynamics.py`: modelling2's materializations, then `ergostat/numbers/dyninfer` (docs/proposals/joint-structure-search.md
section 14: stocks of states and of quantities, flows, loops from the decision records and the valves, cascades from a
value one controller hands another, each flow's law and a predictor, the bits score). `compare.py`, in the container,
both suites, names and blind, both splits (168 runs, all ok); each row the 12 runs of a case's three seeds in a suite,
as in the table above. It was tuned on `dyn-tuning` (with the answer key's materializations and modelling2's) and run on
`dyn-heldout` once at the end. `us/ev` is the whole unit (modelling2's inference included). `bits` compares models of
one dataset only.

```sh
uv run python compare.py run --methods methods_dynamics:run --suites dyn-tuning,dyn-heldout --budget 60 --out data/dyn-s1.jsonl
uv run python dynbench.py baseline --suite dyn-heldout --only-method dyninfer-true,stage2-true --markdown
```

| dataset | key | stocks P | stocks R | flows P | flows R | clouds | conserv | loops P | loops R | sign | lag | cascade | depth | decoy | dormant | skill 1 | skill h | bits | us/ev |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| workqueue held-out | 0.62 | 0.94 | 0.45 | 0.92 | 0.51 | 38/48 | 0.00 | 0.50 | 0.08 | 1.00 | 1.00 | 0/0 | 0.1/1.0 | 0 | 0/0 | 0.06 | 0.15 | 11459.93 | 462 |
| autoscale held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 72/72 | 0.00 | 0.92 | 0.92 | 0.92 | 0.75 | 10/12 | 1.8/2.0 | 0 | 0/0 | 0.16 | 0.26 | 13884.60 | 1260 |
| inventory held-out | 1.00 | 0.90 | 0.83 | 0.89 | 0.82 | 90/96 | 0.00 | 0.50 | 0.25 | 1.00 | 1.00 | 0/12 | 0.5/2.0 | 0 | 0/0 | -0.12 | 0.09 | 18551.95 | 674 |
| accounts held-out | 0.50 | - | 0.00 | - | 0.00 | 0/48 | - | - | 0.00 | - | - | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.00 | 0.00 | 5223.05 | 392 |
| fulfil held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 12/12 | 0.04 | -0.04 | 7732.60 | 570 |
| farm held-out | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | -0.13 | 0.27 | 4942.42 | 363 |
| lagged held-out | 0.83 | 0.89 | 0.55 | 0.77 | 0.46 | 30/36 | 0.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 0.5/1.0 | 0 | 0/0 | 0.15 | 0.19 | 7850.80 | 499 |
| workqueue tuning | 0.62 | 0.94 | 0.47 | 0.93 | 0.52 | 38/48 | 0.00 | 0.50 | 0.08 | 1.00 | 1.00 | 0/0 | 0.1/1.0 | 0 | 0/0 | 0.07 | 0.16 | 11884.23 | 454 |
| autoscale tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 72/72 | 0.00 | 0.75 | 0.75 | 1.00 | 0.92 | 6/12 | 1.5/2.0 | 0 | 0/0 | 0.19 | 0.31 | 13582.73 | 1228 |
| inventory tuning | 1.00 | 0.93 | 0.89 | 0.93 | 0.88 | 92/96 | 0.00 | 0.70 | 0.50 | 1.00 | 1.00 | 4/12 | 1.0/2.0 | 0 | 0/0 | -0.12 | 0.12 | 17722.65 | 605 |
| accounts tuning | 0.50 | - | 0.00 | - | 0.00 | 0/48 | - | - | 0.00 | - | - | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.00 | 0.00 | 5121.32 | 376 |
| fulfil tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 12/12 | 0.03 | 0.12 | 7512.05 | 560 |
| farm tuning | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 36/36 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | -0.11 | 0.21 | 4997.15 | 357 |
| lagged tuning | 0.83 | 0.89 | 0.55 | 0.77 | 0.46 | 30/36 | 0.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 0.5/1.0 | 0 | 0/0 | 0.15 | 0.27 | 7835.18 | 497 |

Given the answer key's materializations (`dynbench.py`'s `dyninfer-true`, held-out seeds, time split, names; blind scored
the same on every run), the range over the three seeds:

| dataset | stocks P | stocks R | flows R | conserv | loops P | loops R | sign | lag | cascade | dormant | decoy | skill 1 | skill h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| workqueue | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 to 1.00 | 0.00 to 1.00 | 1.00 | 1.00 | | | 0 | 0.22 to 0.35 | 0.21 to 0.33 |
| autoscale | 1.00 | 1.00 | 1.00 | 0.00 | 0.50 to 1.00 | 0.50 to 1.00 | 1.00 | 1.00 | 2/3 | | 0 | 0.05 to 0.15 | 0.06 to 0.22 |
| inventory | 1.00 | 1.00 | 1.00 | 0.00 | 0.50 to 1.00 | 0.50 | 1.00 | 1.00 | 0/3 | | 0 | -0.25 to -0.11 | -0.10 to 0.07 |
| accounts | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | | | 0 | 0.00 to 0.01 | 0.00 to 0.05 |
| fulfil | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 0.50 | 1.00 | 1.00 | | 3/3 | 0 | -0.03 to 0.08 | -0.44 to 0.08 |
| farm | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | | | 0 | 0.15 to 0.17 | 0.13 to 0.37 |
| lagged | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | | | 0 | 0.05 to 0.27 | 0.04 to 0.43 |

What it says, against stage 2 (the table above):

- **Loops and cascades are found** where the materializations hold their valves: `farm` (the pool held full: 1.00) and
  `autoscale` (0.92, 10 of 12 cascades, depth 1.8 of 2) on modelling2's materializations; given the true materializations every
  case has its loops, `lagged`'s at its true lag (the sensor read 30 minutes late), `accounts`' onboarding loop among
  them. Signs are right on every matched loop but one; no decoy is ever used (0 on all 168 runs).
- **Quantities are found**: `inventory`'s units on hand (read off the stock gauge, with the shrinkage that adds up to two
  units a day) and on order (the purchases' quantity), and the flow between them: stocks R 0.83 here (1.00 on the time
  split, and given the true materializations), where stage 2 never passed 0.67.
- **Prediction beats persistence 6 bins ahead** on five of seven cases on modelling2's materializations (0.09 to 0.27; level
  on `accounts`, -0.04 on `fulfil`), where stage 2 was below it on five (-0.84 to -0.01); one bin ahead it beats it on
  four. `inventory` stays below one bin ahead (-0.12): its
  laws, fitted on 12 days with a promotion in them, overreach after it.
- **Conservation stays exact** (0.00 everywhere) and **the dormant backlog is kept** (12/12), its retry loop not found:
  it acts only once the carrier is back, a regime a loop fitted on decisions against stock levels cannot tell.
- **What the materializations cost**: `workqueue` and `lagged` lose their agents and workers to modelling2 on the time split
  (key 0.50 and 0.67 to 0.83), and with them every loop (0.00 and 0.33); `inventory`'s planning loop has about 12
  daily decisions to be learnt from and is found on some seeds only.
- **The wrong root holds**: on `accounts` modelling2 keys the requests, which dyninfer drops as no stock (they are served
  in a second), so it reports no stock at all (stocks P -, R 0.00) where stage 2 reported a spurious one (P 0.33); given
  the customers' materialization it finds all three stocks, all six flows and the loop. No layer above the materializations can
  make a customer out of the requests.

### modelling3: what is drafted into the model (2026-12-03)

`methods_modelling3.py` is modelling3's drafting (docs/MODELLING3.md): modelling2's materializations and stage 1's dyninfer,
exactly as `methods_dynamics.py`, then `ergostat/numbers/dyndraft` turns the result into the changes the model can
express, and `DYNAMICS` keeps only what those drafts say (a materialization's count stocks and flows; a carried quantity;
a loop with a setpoint and a valve the materializations hold, a cascade's inner setpoint as the outer loop). Each dynamics
column against stage 1 is what drafting costs. `dyn-heldout`, names and blind, both splits, 84 runs each, all ok:

```sh
uv run python compare.py run --methods methods_modelling3:run,methods_dynamics:run --suites dyn-heldout --budget 60 --out data/dyn-m3.jsonl
```

| method | types R | key | ev F1 | stocks P | stocks R | flows P | flows R | clouds | loops P | loops R | sign | lag | cascade | dormant | skill 1 | skill h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stage 1 (`methods_dynamics`) | 0.93 | 0.83 | 0.93 | 0.95 | 0.69 | 0.93 | 0.68 | 302/372 | 0.87 | 0.46 | 0.98 | 0.94 | 10/24 | 12/12 | 0.02 | 0.13 |
| modelling3's drafts | 0.93 | 0.83 | 0.93 | 0.97 | 0.67 | 0.92 | 0.65 | 266/372 | 0.75 | 0.36 | 0.97 | 0.92 | 10/24 | 12/12 | 0.02 | 0.13 |

- **The materialization columns are modelling2's, unchanged** (types R, key, ev F1, states, finish equal on every run).
- **Every case but two drafts all that stage 1 found**: `autoscale` (stocks, flows, both loops, 10 cascades of 12 as
  the outer setting the inner goal), `farm` (the dispatcher at 1.00), `fulfil` (the dormant backlog kept, 12/12),
  `workqueue` and `accounts` (as little as stage 1 found).
- **`inventory`** loses the units on hand and the reorder position (stocks R 0.83 to 0.67, flows R 0.82 to 0.55, loops
  0.25 to 0): both are read off a gauge, a sum of fields of events no materialization takes, which no sensor can read yet
  (docs/proposals/inferred-dynamics-forms.md §2); the reorder review's loop senses the position, so it goes with it.
- **`lagged`** loses its scaler (loops 0.50 and 1.00 to 0 on two seeds): its action is proportional to the queue
  read late with no level where it stops acting (it crosses 0 at about -18 messages), so no setpoint is implied and it
  is left unexpressed rather than drafted with a made-up one.
- The forecast columns are stage 1's predictor (a drafted law is a subset of dyninfer's), so equal by construction.

### Stage 2 of the joint structure search: the joint score and its trap test (2026-12-03)

`dyntraps.py` holds the joint score (`ergostat/numbers/dyninfer/bits.py`, docs/proposals/joint-structure-search.md
section 15) to the known traps, as `traps.py` holds projinfer's `judge` to its own. On each dataset of a dynamics suite
the true structure (the answer key's materializations; dyninfer's stocks and flows of them; the answer key's loops and
cascades mapped onto them by their series; drivers and orientations from the training record) is scored against itself
with one known mistake made, on the time split's held-out time, by the stage-1 score (`dynbits1.py`, frozen) and by the
joint score. A trap *wins* when it scores at least as well as the truth. Each trap is also scored by the cone
(`Scorer.delta`) and checked against a full re-score.

```sh
uv run python dyntraps.py --suite dyn-tuning --detail --out data/traps-dyn-tuning.json
uv run python dyntraps.py --suite dyn-heldout --out data/traps-dyn-heldout.json      # once, at the end
uv run python dyntraps.py --only fulfil --b-loop 16                                   # one case, another prior
```

The traps (15 kinds; the module docstring says how each is made): remove a stock, remove a flow, remove a loop, add a
decoy loop (the decoy as a second sensor of each controller), flip a loop's sign, a wrong lag, merge two stocks, split
a stock (by its objects' ids), drop a cascade's nesting, remove the dormant stock (`fulfil`), the wrong root
(`accounts`: the requests alone), a materialization re-keyed by an attribute, a materialization split by size (two materializations
of half its objects), per object (a pool as one 0-or-1 stock per object: a discrete-event model), and a wrong time
scale (a trickle input read over one bin). Dormant parts and flows the held-out record never moves are exempt, as the
search will never propose to change them (`ergostat/numbers/exercised.py`).

| trap | trials | stage 1 tuning | joint tuning | stage 1 held-out | joint held-out |
|---|---:|---:|---:|---:|---:|
| remove a stock | 84 | 37 | 3 | 34 | 4 |
| remove a flow | 135 | 28 | 2 | 25 | 1 |
| remove a loop | 27 | 0 | 0 | 0 | 1 |
| add a decoy loop | 27 | 27 | 0 | 27 | 0 |
| flip a loop's sign | 27 | 27 | 0 | 27 | 0 |
| wrong lag | 27 | 25 | 4 | 23 | 2 |
| merge two stocks | 51 | 15 | 2 | 12 | 5 |
| split a stock | 78 | 3 | 2 | 1 | 2 |
| drop a cascade | 6 | 0 | 0 | 0 | 0 |
| remove a dormant stock | 3 | 3 | 0 | 3 | 0 |
| the wrong root | 3 | 3 | 0 | 3 | 0 |
| a materialization re-keyed | 18 | 3 | 0 | 3 | 0 |
| split by size | 21 | 0 | 0 | 0 | 1 |
| per object | 12 | 0 | 0 | 0 | 0 |
| wrong time scale | 9 | 9 | 5 | 9 | 3 |
| **all** | 528 | 180 | **18** | 167 | **19** |

The delta by the cone equalled the full re-score on all 1,056 traps. `b_loop` swept on `dyn-tuning` (the prior is linear
in it, so one run gives every value): 26, 25, 18, 18, 19, 19 and 22 wins at 0, 8, 16, 24, 32, 48 and 64; it stays 24.
What still wins and why is in the proposal's section 15: mostly `inventory`'s backorders (a law that cannot say "only
when the shelf is empty"), a minute-scale loop on a 5-minute grid, and ties on a trickle's time scale.

The materialization layer changed with it (`projinfer.score.judge`: an event in several materializations coded once, under its
most specific object): `traps.py --suite all` still has 0 of 184 traps over the truth, and modelling2 on the
materialization suites (`compare.py`, tuning and held-out, small, seed 0, names and blind, time split) is identical on all
40 units.

### Stage 3 of the joint structure search: the search (2026-12-03)

`methods_search.py`: modelling2's materializations (as stage 1 takes them), then `ergostat/numbers/dyninfer/search`, which
starts from stage 1's layered result and changes it a move at a time, each move judged by the whole system's joint
score on the newest 30% of the training record (never on the time the bench scores it on); the accepted changes are
then made over every event (docs/proposals/joint-structure-search.md section 16 has the rules). `compare.py`, in the
container, budget 60 s, names and blind, both splits; tuned on `dyn-tuning`, `dyn-heldout` run once at the end, with
stage 1 beside it (each row 12 runs). `ERGOSTAT_SEARCH_LOG=FILE` keeps each run's accepted moves and costs.

```sh
uv run python compare.py run --methods methods_search:run,methods_dynamics:run --suites dyn-heldout --budget 60 --out data/dyn-s3.jsonl
uv run python dyntraps.py --suite dyn-heldout                 # the trap test, the laws' gated form in the truth
uv run python dyntraps.py --suite dyn-heldout --no-gates      # stage 2's score as it was
uv run python dyncost.py workqueue,inventory
```

| dataset | method | stocks P | stocks R | flows P | flows R | loops P | loops R | sign | lag | cascade | depth | decoy | dormant | skill 1 | skill h | bits |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| workqueue held-out | stage 1 | 0.94 | 0.45 | 0.92 | 0.51 | 0.50 | 0.08 | 1.00 | 1.00 | 0/0 | 0.1/1.0 | 0 | 0/0 | 0.06 | 0.15 | 11009 |
| workqueue held-out | search | 0.82 | 0.82 | 0.77 | 0.75 | 0.91 | 0.83 | 1.00 | 0.80 | 0/0 | 0.8/1.0 | 0 | 0/0 | 0.25 | 0.30 | 10593 |
| autoscale held-out | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 0.92 | 0.92 | 0.92 | 0.75 | 10/12 | 1.8/2.0 | 0 | 0/0 | 0.16 | 0.26 | 12424 |
| autoscale held-out | search | 1.00 | 1.00 | 1.00 | 1.00 | 0.92 | 0.92 | 0.92 | 0.75 | 10/12 | 1.8/2.0 | 0 | 0/0 | 0.16 | 0.26 | 12424 |
| inventory held-out | stage 1 | 0.90 | 0.83 | 0.89 | 0.82 | 0.50 | 0.25 | 1.00 | 1.00 | 0/12 | 0.5/2.0 | 0 | 0/0 | -0.12 | 0.09 | 12696 |
| inventory held-out | search | 0.93 | 0.83 | 0.93 | 0.82 | 0.70 | 0.42 | 0.88 | 0.75 | 2/12 | 0.8/2.0 | 0 | 0/0 | -0.12 | 0.09 | 12590 |
| accounts held-out | stage 1 | - | 0.00 | - | 0.00 | - | 0.00 | - | - | 0/0 | 0.0/1.0 | 0 | 0/0 | 0.00 | 0.00 | 4787 |
| accounts held-out | search | 0.72 | 1.00 | 0.69 | 0.86 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | 0.05 | 0.06 | 4527 |
| fulfil held-out | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 12/12 | 0.04 | -0.04 | 6862 |
| fulfil held-out | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 12/12 | 0.04 | -0.04 | 6862 |
| farm held-out | stage 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | -0.13 | 0.27 | 4600 |
| farm held-out | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | -0.13 | 0.27 | 4602 |
| lagged held-out | stage 1 | 0.89 | 0.55 | 0.77 | 0.46 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 0.5/1.0 | 0 | 0/0 | 0.15 | 0.19 | 7512 |
| lagged held-out | search | 0.79 | 0.77 | 0.56 | 0.55 | 0.83 | 0.83 | 1.00 | 1.00 | 0/0 | 0.8/1.0 | 0 | 0/0 | 0.20 | 0.29 | 7240 |
| workqueue tuning | search | 0.92 | 0.90 | 0.89 | 0.86 | 1.00 | 0.83 | 1.00 | 0.80 | 0/0 | 0.8/1.0 | 0 | 0/0 | 0.22 | 0.35 | 11106 |
| autoscale tuning | search | 1.00 | 1.00 | 1.00 | 1.00 | 0.75 | 0.75 | 1.00 | 0.92 | 6/12 | 1.5/2.0 | 0 | 0/0 | 0.19 | 0.31 | 12204 |
| inventory tuning | search | 1.00 | 0.86 | 0.98 | 0.85 | 0.92 | 0.58 | 0.92 | 0.67 | 2/12 | 1.2/2.0 | 0 | 0/0 | -0.08 | 0.13 | 11375 |
| accounts tuning | search | 0.67 | 0.89 | 0.62 | 0.72 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | 0.04 | -0.03 | 4402 |
| fulfil tuning | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 12/12 | 0.03 | 0.12 | 6612 |
| farm tuning | search | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | -0.11 | 0.21 | 4659 |
| lagged tuning | search | 0.80 | 0.80 | 0.57 | 0.57 | 1.00 | 1.00 | 1.00 | 1.00 | 0/0 | 1.0/1.0 | 0 | 0/0 | 0.23 | 0.36 | 7032 |

(Stage 1's tuning rows are the table above, *Stage 1*.) What it says:

- **The wrong root is crossed** (`accounts`): every held-out run keys the customers by the requests' `customer`
  field, their state set by the routes that come once a customer; stage 1's layers on them find the onboarding loop
  (loops R 0.00 to 1.00, stocks R 0.00 to 1.00). Four of the twelve got there through a challenger (another root,
  rebuilt and compared whole).
- **The kinds of object modelling2 dropped are found** (`workqueue`'s agents, `lagged`'s workers), added from the
  families no materialization takes or joined to the fragment modelling2 kept, and the loops on them with them (loops R
  0.08 to 0.83 and 0.50 to 0.83), and the forecast with them (skill h 0.15 to 0.30, 0.19 to 0.29). Precision drops
  (stocks P 0.94 to 0.82, 0.89 to 0.79): the added kind keeps states the truth does not have.
- **`inventory`**: the gated law form taken on 4 of the 12 runs (6 gates), the planning cascade nested on 2 of 12 (0 for stage 1),
  loops R 0.25 to 0.42; sign 0.88 and lag 0.75 where stage 1 matched fewer loops at 1.00.
- **Nothing paid on `autoscale`, `farm` and `fulfil`**: identical to stage 1 (the dormant backlog kept 12 of 12, its
  retry loop still not found: 0.50); no decoy used on any run.
- **Cost**: every run converged inside its budget (2 to 6 steps at the median, 9 at most; the longest search 54 s,
  blind `workqueue`), so a 300 s budget would change nothing and was not run. A dynamics move costs 7 ms at the
  median (its cone re-scored), a materialization change 0.7 s at 5k events (stage 1's layers built again); `dyncost.py`'s
  numbers are in the proposal's section 16.

**The schedulers against each other** (`dyn-tuning`, names, both splits, the three cases where something is found; 6
runs a row): greedy (`run_greedy`) ends exactly where annealing does (no shadow branch was taken whole on these
runs: every valley the annealer opened cost more than it later saved); the population (`run_population`) matches on
`accounts` (median 236 bits saved against 192) and `lagged` (the same), and is worse on `workqueue` (170 against
265; loops R 0.50 against 0.83): it seeds from the moves that pay alone, and the agents' materialization pays only with
the merge that follows it. Annealing stays the default.

**The trap test with the laws' gated form** (`dyntraps.py`; the truth's laws may gate an outflow by a stock's
emptiness, `laws.gates`): trap wins 18 to 13 on `dyn-tuning` and 19 to 14 on `dyn-heldout`; `inventory`'s order-side
wins (the backorders a linear law could not say "only while the shelf is empty") 6 to 0 and 7 to 2. The delta by the
cone still equals the full re-score on all 1,056.

