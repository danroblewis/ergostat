# Iris by simulated annealing, v2: the temperature as a goal's `anneal:`

A copy of the owner's `iris_annealing`, rewritten on ergostat's newer features. The original is untouched; this folder
carries only its Iris CSV and samples. The method is the same: one model, a random Gaussian move of all 15 weights per
candidate, each training flower's loss summed by ergostat, the Metropolis test (`loss rise <= -T ln u`) made by the
candidate's own computed field, an accepted move added into the weights, the temperature cooled per candidate and
reheated when new flowers come.

```sh
cd research/iris-v2/annealing
ergostat check
ergostat run            # takes in incoming/iris.csv, anneals, publishes, rests
```

## What moved from Python into the model

| v1 (Python, or a workaround) | v2 (the model) | Feature |
|---|---|---|
| the temperature folded on the model item (`* 0.98` in one kind, `+ 0.5 a flower, capped at 5` in another), an SQL stock reading it back, and `cooling` / `reheating` flows restating the arithmetic for the replay | `model-good` has an `anneal:` section: the setting `temperature` (start 5, `cool: 0.98` per `classifier.proposed`, `reheat: 2` per `classifier.data-changed`, `limits: [0.01, 5]`), read as `inputs['stock.temperature']` | goal type `anneal` |
| `init_model.py` | `init-model`: a `type: emit` block on `on: {missed: a-model}`, 15 `gauss(0, 0.1)` draws | emit block (F11), seeded random numbers (F9) |
| `propose.py` (the move, and `-T ln u`) | `propose`: a `type: emit` block, `move: [gauss(0, param['move-size']), ...]`, `threshold: -T * ln(1 - random())` | emit block, `ln()`, `random()`, `gauss()` (F9) |
| `settle.py` (two blocks: apply, discard) | `settle`: one `type: emit` block gated by `{any: [accepted-clear, rejected-clear]}`; the model's kind adds `data.move` when accepted | emit block, several gates (F5) |
| 15 weight fields `w_setosa_sepal_length ...`, each `fold: add`, and 15 deltas in every event | `weights: {type: list of number, fold: add}`: a move added element by element | list folds (F9) |
| `--move-size 0.3` on a command line | parameter `move-size`, read as `param['move-size']` | the model's numbers everywhere (F1) |
| `0.05 * train_total` in `good`, 5 in the goal | `good` reads `goal['model-good'].setpoint` | F1 |
| annealed until exactly 6/120 | `propose` has `until: "<= 4.2"` | hysteresis |
| annealing for ever on an infeasible goal | `model-good` has `stall: {by: 0.5, within: {runs: 400, time: 20m}}` | stall supervision (F5) |
| a candidate proposed on a stale error | `propose`'s `goal: {name: model-good, fresh: true}` | fresh readings (F7) |
| `passed` / `holding` states just for publishing | `save-model` gated `{name: model-good, when: met}`, `where: {unpublished: true}`, `cycle: true` | F5, F3 |
| candidate unkeyed, written by programs about `candidate/NAME` | `candidate` keyed by its name, made by the model's `classifier.proposed`, settled by `classifier.settled` | keyed leases (B1, B2) |
| `ergostat item` per run | `$ERGOSTAT_READ` | B3, B8 |
| (none) | `train-error-smoothed: SMOOTH(...)`, an equation with no sensor, worked out live | live equations (F2) |

## Line counts

| | v1 | v2 |
|---|---|---|
| Python programs a block runs | 8 (`ingest`, `init_model`, `evaluate`, `propose`, `score`, `settle` x2, `save_model`) | 4 (`ingest`, `evaluate`, `score`, `save_model`) |
| Python lines (all `.py`) | 273 | 209 |
| `ergostat.yaml` lines | 486 | 487 |

Deleted: `init_model.py`, `propose.py`, `settle.py`.

## Run (2026-12-02, ai off, an isolated `ERGOSTAT_HOME`, a temp copy)

- Fresh start: 104 candidates (37 accepted, 67 rejected) in about 3.5 minutes; the temperature cooled from 5 to 0.62
  (5 x 0.98^104); the published model (`iris-move-37`) misclassifies 4 of 120 training flowers (3.3%) and 3 of 30 test
  flowers. v1 took 24 minutes for 83 candidates on a loaded machine.
- `small-versicolor.csv`: the temperature was reheated from 0.62 to 2.62 (+2 on `classifier.data-changed`), three
  candidates were annealed at it, all accepted, and the model came to 5 of 124 (4.03%) and was published again
  (`iris-move-40`).
- `mislabelled.csv` was not run here; the same `stall:` stopped the other two models.

## Still not expressible, or found wrong

- **Scoring and classifying stay Python** (`score.py`, `evaluate.py`): each is an aggregate over every flower of a
  function of another item's weights.
- **A candidate's weights** are its parent's plus its move: written in `score.py`, since expressions have no
  element-wise list addition (only the `add` fold has).
- **15 draws written out.** `move` is fifteen `gauss(0, param['move-size'])` calls: there is no list-valued draw.
- **The CLI** called `model-good` stuck, "the save-model has never run (it runs while model-good misses its
  setpoint)", while it was annealing: `save-model` is gated on the goal only while it is met. The setting
  `temperature` is flagged as an unexplained change (the anneal block's steps are not counted as
  `temperature-steps`).
