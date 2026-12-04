# Iris by the (1+1)-ES, v2: the 1/5 rule as a goal's `adapt:`

A copy of the owner's `iris_one_plus_one` (the (1+1) evolution strategy with Rechenberg's 1/5 success rule), rewritten
on ergostat's newer features. The original is untouched; this folder carries only its Iris CSV and samples. What the
model does is the same: one parent, one child a generation (every weight moved by `sigma` times a normal draw), the
child adopted when its training loss is no worse, `sigma` held so that about one child in five succeeds, and the model
trained while it misclassifies more than 5% of the training flowers.

```sh
cd research/iris-v2/one-plus-one
ergostat check
ergostat run            # takes in incoming/iris.csv, trains, publishes, rests
```

## What moved from Python into the model

| v1 (Python, or a workaround) | v2 (the model) | Feature |
|---|---|---|
| `step_size.py` stepped `log_sigma` by `gain x error` once a generation; a `tuning` state routed the model to it; `log-step-size` and `step-size` read it back with SQL | `one-fifth-success` has an `adapt:` section: the setting `sigma` (`scale: log`, `gain: -0.2`, `limits`, one step per `classifier.settled`), read as `${sigma}` / `stock.sigma` | goal type `adapt` (F8) |
| `success-rate`: a hand-written windowed SQL auxiliary over `item_labels` | `share: child.better`, `over: {last: 20}` on the goal | measured from items |
| `init_model.py` (15 random weights) | `init-model`: a `type: emit` block started by `on: {missed: a-model}`, its weights 15 `gauss(0, 0.1)` draws | emit block (F11), seeded random numbers (F9) |
| `mutate.py` (weights + sigma x normal draw) | `mutate`: a `type: emit` block reading `inputs['stock.sigma']`, `data.weights[i] + sigma * gauss(0, 1)` per weight | emit block, `gauss()` |
| `settle.py --adopt` / `settle.py` (two blocks) | `settle`: one `type: emit` block; the model's kind takes `data.weights if data.adopted else current` | emit block |
| `0.05 * train_total` in `good`, and 5 in the goal | `good` reads `goal.accurate.setpoint`: 5% written once | the model's numbers everywhere (F1) |
| the model stopped exactly at 6/120 and restarted on one flower | `mutate` has `until: "<= 4.2"`: trained down to 5 wrong, met at 6 | hysteresis (`until:`) |
| `mislabelled.csv`: bred for ever, the loss hedging while errors rose | `accurate` has `stall: {by: 0.5, within: {runs: 300, time: 20m}}`: stuck, mutate's gates closed until the data changes | stall supervision (F5) |
| the 1/5 goal judged (and sigma stepped) while the model rested | `one-fifth-success` has `while-missed: accurate` | conditional goals (F5) |
| a child made on a stale error | `mutate`'s `goal: {name: accurate, fresh: true}` | fresh readings (F7) |
| `passed` / `holding` states just for publishing | `save-model` gated by `{name: accurate, when: met}`, `where: {unpublished: true}`, `cycle: true` (leaves the model where it took it) | gates while met (F5), `cycle` (F3) |
| child unkeyed (`child/NAME` items), copied into model events by programs | `child` keyed by its name, made by the model's own `classifier.mutated`, settled by `classifier.settled` | keyed leases (B1), B2 |
| nothing kept the best child ever | `best: argmin(data.loss, data.child)` on the model | replace-if-better fold (F9) |
| `weights: list` | `weights: list of number` | typed lists |
| `ergostat item` per program run (1–12 s under load) | `$ERGOSTAT_READ` in `iris_data.items()` (milliseconds, reads its writes) | B3, B8 |
| (none) | `train-error-smoothed: SMOOTH(auxiliary.train-error-share, trend-time)`: an equation with no sensor, worked out live | live equations (F2) |

## Line counts

| | v1 | v2 |
|---|---|---|
| Python programs a block runs | 8 (`ingest`, `init_model`, `evaluate`, `mutate`, `step_size`, `score`, `settle` x2, `save_model`) | 4 (`ingest`, `evaluate`, `score`, `save_model`) |
| Python lines (all `.py`) | 291 | 208 |
| `ergostat.yaml` lines | 469 | 499 (the mutate block's 15 weights written out are 16 of them) |

Deleted: `init_model.py`, `mutate.py`, `settle.py`, `step_size.py`.

## Run (2026-12-02, ai off, an isolated `ERGOSTAT_HOME`, a temp copy)

- Fresh start: 150 flowers taken in, the model made by the emit block, 65 children in about 2 minutes (one per ~2 s:
  `fresh:` waits for the error's next reading), 11 adopted, training error 30% → 4.17% (5 of 120: the release
  point), published as `models/iris-step-11.json`; every goal met, nothing running.
- `mislabelled.csv` (8 setosa labelled virginica): training restarted; the smooth loss rewards hedging, so the errors
  rose to 31 of 128 while the loss fell; after 300 children without the error improving by half a point,
  `goal accurate: stuck: ... its gates close until its reading moves`, and mutation stopped (child 215). In v1 it bred
  for ever.

## Still not expressible, or found wrong

- **Classifying the dataset and scoring a child stay Python** (`evaluate.py`, `score.py`): each is an aggregate, over
  every flower, of a function of another item's weights. A flower's computed field could read `item('model/iris')`
  (F4), but such a field is never folded, so the flower stocks and the SQL error share could not count it.
- **List arithmetic.** `weights + sigma * normal` is written as 15 terms: expressions have no element-wise list
  operations or comprehensions (only the `add` fold adds lists).
- **The CLI's goal word** says `correcting` for a goal under `while-missed:` while its condition is met (the engine
  holds it met), and `correcting` for a goal the stall detector made stuck (the record says `goal.stuck`).
- **A setting's residual.** `sigma` is flagged "changed 0.09, the known flows explain 0": the adapt block's steps along
  `sigma-steps` are not counted as that flow's measurement.
- `ergostat` blamed `save-model` ("has never run, it runs while accurate misses") for a goal it is gated on only while
  met, in the minute before training started.
