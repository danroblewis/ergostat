# modelling_gradient: modelling2's structure, relaxed and tuned by the delta rule

`modelling_gradient` infers the materializations the raw event record holds exactly as [modelling2](MODELLING2.md) does
(programs only, no AI, no money; its fold, profiler, candidates, validator, writer, judge and healer), and adds one
loop: the inference's *structure* (its thresholds and its discrete choices) is relaxed to real numbers and improved by
**gradient descent**, the gradient worked out by the delta rule as `~/chirp/iris_gradient` works out its own: summed
over the epoch's folds, a step only once every fold is graded (the barrier), with momentum. Its siblings get the
gradient differently: [modelling_spsa](MODELLING_SPSA.md) (two evaluations a step) and
[modelling_kiefer_wolfowitz](MODELLING_KIEFER_WOLFOWITZ.md) (two a weight). It is used instead of `modelling` or
`modelling2`, never beside one (`check`: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_gradient
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings but `fitness` (here a weight it tunes, starting at modelling2's 0.95): `accept`,
`coverage`, `backfill`, `ignore-events`, `every`; and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed of the draws: the same seed and record, the same structures tried |
| `learning-rate` | 0.5 | the first step's largest move of a weight (log-odds; the first gradient sets the scale), then `lr / (k+1)^0.602` |
| `momentum` | 0.5 | the share of the last step kept in the next (the heavy ball) |
| `draws` | 4 | the structures drawn from the relaxation each epoch: the folds summed into its gradient |
| `spread` | 0.5 | how far a threshold is drawn around its weight (the normal's deviation, log-odds) |
| `steps` | 60 | the epochs at most after the data last changed, before it rests |
| `patience` | 12 | epochs with no better structure (by a thousandth of modelling2's loss) before it rests |
| `sample` | 3000 | the events (whole objects) of the bounded sample each structure is scored on |
| `margin` | 0.01 | the share of modelling2's loss a structure must be under before it is run instead of modelling2's |

Then `ergostat check`, and restart. Going back: change the `use:` line. Its state is modelling2's
(`<state>/modelling2/infer.db`) plus `<state>/modelling2/relax-gradient.json`; the materializations it wrote stay.

## How it works, in plain words

The weights and the loss are the family's (`ergostat/numbers/relax.py`; [MODELLING_SPSA.md](MODELLING_SPSA.md#how-it-works-in-plain-words)
says them in full): 5 thresholds through a sigmoid (`fitness`, the key and join tests' false discovery rates, the key's
effect-size floor, the join's overlap), 2 switches, a softmax over the key fields of each large class that passed the
key tests, a sigmoid on each join near its threshold; the loss is the bounded sample's description length in bits an
event under the rounded structure (each materialization's prior and prequential code, unexplained events at their raw
code, broken invariants as penalties): minus the Bayesian score.

That loss is a count of thresholds crossed: a small change of a weight changes nothing, then everything. It has no
derivative to take. So the relaxation is read as a *distribution over structures*: each switch and join on with
probability `p = sigmoid(theta)`, each key choice drawn from its softmax, each threshold drawn from a normal of
deviation `spread` around its weight. The expected loss under that distribution is smooth, and its gradient is exact:

    d E[L] / d theta  =  E[ (L - b) * d log p(draw) / d theta ]

where `b` is the rounded structure's own loss (the baseline), and `d log p / d theta` is, for a sigmoid or a softmax,
**`y - p`**: the draw (1 or 0) minus its probability. That is the delta rule of iris_gradient (`(p - y) z`, the
softmax cross-entropy gradient of one flower), with the draw's advantage `L - b` in the place of the input `z`. For a
threshold it is `epsilon / spread`, the draw's normal deviate.

**An epoch** draws `draws` structures (the *folds*), grades each on the sample (one run of modelling2's search each),
and grades the rounded structure once when it changed (a structure measured before costs nothing). Only when every
fold is graded does the stepper sum their terms, `g = mean over folds of (L_f - b)(y_f - p)`, and step: `v = momentum
v + g`, `theta -= lr_k v`. A fold whose structure was worse than the rounded one pushes the weights away from what it
drew; a better one pulls them toward it. Every structure graded could be written: the best seen is kept, and once
it is under modelling2's loss by `margin`, its rounding is what the key finder runs.

*An example.* On a dispatch record (orders, couriers' shifts, vehicles checked out and returned, bank accounts and
transfers between two of them; the benchmark's `overlap` case), its 21 weights included the vehicle classes' key
choices (the vehicle id, or the plate, which also passed the key tests). In a run of 8 epochs the best structure found
keyed the check-outs by the plate and lowered the key's effect-size floor, 0.05% shorter on the sample: well under
the 1% margin, so modelling2's structure stays.

**When the data changes** (the record read grew by a quarter since the schedule started), the schedule restarts: `k =
0` (the learning rate back at `lr`), the momentum zeroed, a new bounded sample, the weights carried over.

## What plays the Iris model's parts

| iris_gradient | modelling_gradient |
|---|---|
| the dataset (flowers), graded one at a time | the folds: the structures drawn from the relaxation, each graded on the bounded sample |
| the labels (species), `y` | the draw itself, `y`: no answer key. The teacher is ergostat's own expensive check, the Bayesian score with the validator's invariants, as `L - b` |
| the 15 weights | the 10 to 25 weights of the relaxed structure |
| `(p - y) * z`, summed by `fold: add` over the epoch | `(L - b) * (y - p)`, summed over the epoch's folds |
| the phase states (`even`, `odd`): the barrier | `folds-due` and `epochs-graded`: the step waits for every fold |
| `-lr * gradient / n`, folded into the weights | `theta -= lr_k (momentum v + g)` |
| goal `model-good` | it rests after `patience` epochs with no better structure |

## What you will see, and where

Everything modelling2 shows, and on the modelling system's diagrams:

- stocks `folds-due` (the epoch's folds not yet graded; 1 when the schedule is due to restart), `epochs-graded` (an
  epoch every fold of which is graded, waiting for its step), `steps-taken` (k, back to 0 when the data changes);
- auxiliaries `structure-loss` (the best structure's bits an event), `loss-gain` (its share under modelling2's own on
  the same sample), `learning-rate-now`;
- goals `folds-graded` and `epoch-stepped`, served by the blocks `grader` and `stepper` (programs); `keys-due` also
  counts a better structure not yet run, so the `key-finder` runs it.

## How it differs from modelling2

The same programs make and write the materializations; modelling2 runs them at fixed thresholds and makes each choice by
its own rule. modelling_gradient keeps measuring, on the sample, whether other thresholds and choices describe the
record in fewer bits, and runs the best. An epoch costs `draws` runs of the search on the bounded sample (about half
a second each on 3,000 events), and one more when the rounded structure changed; only while it has not rested.

## Bench smoke

See [MODELLING_KIEFER_WOLFOWITZ.md](MODELLING_KIEFER_WOLFOWITZ.md#kiefer-wolfowitz-against-spsa-evaluations-to-the-goal).
