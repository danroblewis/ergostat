# Iris by a genetic algorithm, v2: diversity held by a goal's `adapt:`

A copy of the owner's `iris_genetic`, rewritten on ergostat's newer features. The original is untouched; this folder
carries only its Iris CSV and samples. The algorithm is the same: a population of 20 genomes (the classifier's 15
weights), each scored on the training flowers, ranked by ergostat (fittest first), elites surviving, the best 10
breeding by uniform crossover and Gaussian mutation of size `sigma`, and the champion adopted as the model while it
misclassifies more than 5% of the training flowers. A second loop holds the population's diversity (the mean standard
deviation per weight) near 0.3 by stepping `sigma`.

```sh
cd research/iris-v2/genetic
ergostat check
ergostat run            # takes in incoming/iris.csv, founds, breeds, publishes, rests
```

## What moved from Python into the model

| v1 (Python, or a workaround) | v2 (the model) | Feature |
|---|---|---|
| `mutation_size.py` stepped `log_sigma` by `gain x error`; an `off_band` field (0.3 ± 0.1 written again) and a `tuning` state routed the model to it; `diversity` and `log-mutation-size` were SQL stocks over the model item; `mutation-size` an SQL auxiliary | goal `diverse` measures `mean: model.diversity` and has an `adapt:` section: the setting `sigma` (`scale: log`, `gain: 2`, `limits: [0.1, 3]`, one step per `classifier.adopted`, `leak: 0.2` back to `base: 0.1` while in band) | goal type `adapt` with leak to base (F8) |
| `rank.py` read the generation item to count its ranks | `rank`: a `type: emit` block; the individual's `next_rank` reads `item('generation/g' + str(gen)).ranked` | cross-item reads (F4), emit block (F11) |
| `evaluate.py` adopted the champion (reading the generation item) and classified | `adopt`: a `type: emit` block, taken when the model's `champion_ready` (a cross-item read of the generation in flight) is true, copying its champion; `evaluate.py` only classifies | F4, F11 |
| `--size 20 --elites 2 --parents 10 --rate 0.3 --sigma 0.1 --spread 1.0` on a command line, `elites` / `parents` copied onto every generation and individual | parameters `population`, `elites`, `parents`, `mutation-rate`, `founder-spread`, read as `${param.NAME}` in `run:` and `param.elites` in the individual's state | the model's numbers everywhere (F1) |
| `0.05 * train_total` in `good`, 5 in the goal | `good` reads `goal['model-good'].setpoint` | F1 |
| bred until exactly 6/120 | `breed` has `until: "<= 4.2"` | hysteresis |
| `mislabelled.csv`: bred for ever | `model-good` has `stall: {by: 0.5, within: {runs: 40, time: 20m}}` | stall supervision (F5) |
| diversity stepped while the model rested | `diverse` has `while-missed: model-good` | conditional goals (F5) |
| a generation bred on a stale error | `breed`'s `goal: {name: model-good, fresh: true}` | fresh readings (F7) |
| `passed` / `holding` states just for publishing | `save-model` gated `{name: model-good, when: met}`, `where: {unpublished: true}`, `cycle: true` | F5, F3 |
| `iris_data.items()` asked the web API, else `ergostat item`, and `flowers(expect=N)` polled until the listing caught up | `$ERGOSTAT_READ`: milliseconds, and it reads every event recorded before the run began | B3, B8 |
| `(var ** 0.5)` | `sqrt(var)` | math (F9) |
| nothing kept the best champion | `best: argmin(data.loss, data.adopted)` on the model | replace-if-better (F9) |
| (none) | `train-error-smoothed: SMOOTH(...)`, an equation with no sensor, worked out live | live equations (F2) |

## Line counts

| | v1 | v2 |
|---|---|---|
| Python programs a block runs | 8 (`ingest`, `init_population`, `score`, `rank`, `evaluate` x2, `mutation_size`, `breed`, `save_model`) | 6 (`ingest`, `init_population`, `score`, `evaluate`, `breed`, `save_model`) |
| Python lines (all `.py`) | 367 | 265 |
| `ergostat.yaml` lines | 637 | 639 |

Deleted: `rank.py`, `mutation_size.py`.

## Run (2026-12-02, ai off, an isolated `ERGOSTAT_HOME`, a temp copy)

- Fresh start: 11 generations in about 30 seconds; ranks 1–20 unique and in loss order each generation (the emit
  block reading its generation item, `pool: {..., exact: true}`); the champion of generation 11 misclassifies 5 of
  120 (4.17%, the release point); published as `models/iris-generation-11.json`; at rest.
- `mislabelled.csv`: breeding restarted, the error came down from 14% to 8.6% (11 of 128: the 8 mislabelled flowers
  make 6.25% the floor), then 40 generations without half a point better: `goal model-good: stuck`, and breeding
  stopped at generation 94. Diversity, at 0.13 when the first training ended, was held at 0.20–0.24 by the adapt loop
  while it bred.

## Still not expressible, or found wrong

- **Breeding, scoring and classifying stay Python** (`breed.py`, `score.py`, `evaluate.py`): crossover draws two
  parents from a set of items, and scoring is an aggregate over every flower; neither is an expression of one item.
- **15 variance fields.** The population's spread per weight is still 15 `fold: variance` fields: `add` and `ewma`
  fold lists element by element, `variance` does not.
- **The CLI's goal word** says `correcting` for `diverse` while `model-good` is met (the engine holds it met:
  `while-missed:`). The setting `sigma` is flagged as an unexplained change (the adapt block's steps are not counted
  as `sigma-steps`).
