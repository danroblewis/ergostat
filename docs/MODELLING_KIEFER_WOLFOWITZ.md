# modelling_kiefer_wolfowitz: modelling2's structure, relaxed and tuned by finite differences

`modelling_kiefer_wolfowitz` infers the materializations the raw event record holds exactly as [modelling2](MODELLING2.md)
does (programs only, no AI, no money; its fold, profiler, candidates, validator, writer, judge and healer), and adds
one loop: the inference's *structure* (its thresholds and its discrete choices) is relaxed to real numbers and
improved by **Kiefer-Wolfowitz stochastic approximation** (1952), as `~/chirp/iris_kiefer_wolfowitz` trains its
classifier: the gradient estimated one weight at a time by central finite differences. It is the ancestor of
[modelling_spsa](MODELLING_SPSA.md) (two evaluations a step, whatever the number of weights); its other sibling is
[modelling_gradient](MODELLING_GRADIENT.md) (the delta rule). It is used instead of `modelling` or `modelling2`, never
beside one (`check`: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_kiefer_wolfowitz
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings but `fitness` (here a weight it tunes, starting at modelling2's 0.95): `accept`,
`coverage`, `backfill`, `ignore-events`, `every`; and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed (Kiefer-Wolfowitz draws nothing; kept for the family's settings) |
| `gain` | 0.5 | a: the first step's largest move of a weight (log-odds; the first gradient sets the scale) |
| `perturbation` | 1 | c: how far each probe moves its weight either way (a choice at its start flips under 1) |
| `stability` | 0 | A: `a_k = a (1+A)^alpha / (k+1+A)^alpha` |
| `alpha`, `gamma` | 0.602, 0.101 | how fast `a_k` and `c_k = c / (k+1)^gamma` fall with the steps `k` (0: constant) |
| `steps` | 20 | the steps taken at most after the data last changed, before it rests |
| `patience` | 3 | steps with no better structure (by a thousandth of modelling2's loss) before it rests |
| `sample` | 3000 | the events (whole objects) of the bounded sample each structure is scored on |
| `margin` | 0.01 | the share of modelling2's loss a structure must be under before it is run instead of modelling2's |

Then `ergostat check`, and restart. Going back: change the `use:` line. Its state is modelling2's
(`<state>/modelling2/infer.db`) plus `<state>/modelling2/relax-kiefer_wolfowitz.json`; the materializations it wrote stay.

## How it works, in plain words

The weights and the loss are the family's (`ergostat/numbers/relax.py`;
[MODELLING_SPSA.md](MODELLING_SPSA.md#how-it-works-in-plain-words) says them in full): 5 thresholds through a sigmoid,
2 switches, a softmax over the key fields of each large class that passed the key tests, a sigmoid on each join near
its threshold, 10 to 25 weights in all, rounding at the start to modelling2's own structure; the loss is the bounded
sample's description length in bits an event under the rounded structure (minus the Bayesian score, with penalties
for broken invariants).

**A step** makes two *probes* a weight: the structure with that weight at `theta_i + c_k` and at `theta_i - c_k`, the
others held. Each is run as modelling2's search on the sample and scored. The weight's gradient is the central finite
difference `(L+ - L-) / (2 c_k)`, and once every probe is in, `theta` moves by `-a_k` times the whole gradient. So
`2p` evaluations a step for `p` weights (about 40), where SPSA spends 2. A probe that rounds to a structure measured
before costs nothing (a nudge of a threshold that moves no test is the same structure), so a step usually costs fewer.
Every structure scored could be written: the best seen is kept, and once it is under modelling2's loss by `margin`,
its rounding is what the key finder runs.

*An example.* On the dispatch record (orders, couriers' shifts, vehicles checked out and returned, bank accounts and
transfers between two of them; the benchmark's `overlap` case), each step probes the 5 thresholds, the 2 switches,
the vehicle classes' key choices and 4 joins one by one; the threshold probes mostly round to the same structure and
cost nothing; the switch, key and join probes each run the search.

**Resetting the schedule.** The gains are schedules of the steps `k` since the data last changed: when the record
read grows by a quarter, `k` returns to 0 (the gains back at `a` and `c`), a new bounded sample is drawn, and the
weights carry over. The Iris model's README names this as the thing it could not do (`step` only grows, so retraining
after new data starts slow); here it is how the schedule works.

## What plays the Iris model's parts

| iris_kiefer_wolfowitz | modelling_kiefer_wolfowitz |
|---|---|
| the dataset (flowers) | the bounded sample of the record (whole objects, at most `sample` events) |
| the labels (species) | none: no answer key. The teacher is ergostat's own expensive check, the Bayesian score with the validator's invariants |
| the 15 weights, 30 evaluations a step | the 10 to 25 weights, two evaluations a weight a step |
| `probe` items, `score_probe.py`, `update_weight.py` | the step's probes (`probes-due`), the `probe-scorer`, the `updater` |
| `gain_a`, `gain_c` computed from `step` | `a_k`, `c_k` from the steps since the data last changed (`gain-now`) |
| goal `model-good` | it rests after `patience` steps with no better structure |

## What you will see, and where

Everything modelling2 shows, and on the modelling system's diagrams:

- stocks `probes-due` (the step's probes not yet scored; 1 when the schedule is due to restart), `probes-scored` (a
  step whose probes are all in, waiting for its update), `steps-taken` (k, back to 0 when the data changes);
- auxiliaries `structure-loss` (the best structure's bits an event), `loss-gain` (its share under modelling2's own on
  the same sample), `gain-now` (`a_k`);
- goals `probes-clear` and `probes-applied`, served by the blocks `probe-scorer` and `updater` (programs); `keys-due`
  also counts a better structure not yet run, so the `key-finder` runs it.

## How it differs from modelling2

The same programs make and write the materializations; modelling2 runs them at fixed thresholds and makes each choice by
its own rule. This keeps measuring, on the sample, whether other thresholds and choices describe the record in fewer
bits, and runs the best once it is clearly better. A step costs up to `2p` runs of the search on the bounded sample
(about half a second each on 3,000 events); only while it has not rested.

## Kiefer-Wolfowitz against SPSA: evaluations to the goal

Spall's point is that SPSA estimates the whole gradient from 2 loss evaluations where Kiefer-Wolfowitz needs 2p. The
Iris README measured the opposite on its smooth, exact 15-weight loss: KW spent 1.2x to 4x SPSA's evaluations but
reached the goal every time, because each KW step is a full gradient. Here the same comparison, on the family's own
loss: each method alone (`relax.start`, `evaluate`, `update`) on the bounded sample (3,000 events) of three benchmark
cases of the tuning suite (synthetic, seed 101, 5,000 events, names), 45 seconds each, seeds 1 and 2, no `patience`
or `steps` limit. One evaluation is one run of the search on the sample and its score (about 0.5 s); a structure
measured before is not counted again. The *goal* is 90% of the best gain over modelling2's loss any run found on the
case; "-" is never within the 45 s.

| case | method | seed | weights | steps | evaluations | best gain over modelling2 | evaluations to goal |
|---|---|---|---:|---:|---:|---:|---:|
| shared | SPSA | 1 | 21 | 46 | 92 | 0.000% | - |
| shared | SPSA | 2 | 21 | 41 | 82 | 0.245% | 16 |
| shared | gradient | 1, 2 | 21 | 17 | 89 | 0.000% | - |
| shared | KW | 1, 2 | 21 | 7 | 92 | 0.000% | - |
| overlap | SPSA | 1 | 21 | 44 | 90 | 0.074% | 17 |
| overlap | SPSA | 2 | 21 | 47 | 96 | 0.074% | 39 |
| overlap | gradient | 1, 2 | 21 | 20 | 100 | 0.054% | - |
| overlap | KW | 1, 2 | 21 | 9 | 104 | 0.050% | - |
| longlife | SPSA | 1 | 20 | (*) | 45 | 0.005% | 9 |
| longlife | SPSA | 2 | 20 | 63 | 127 | 0.000% | - |
| longlife | gradient | 1, 2 | 20 | 23 | 119 | 0.005% | 39, 27 |
| longlife | KW | 1, 2 | 20 | 11 | 123 | 0.005% | 12 |

(*) Its steps from the 45th evaluation on each rounded to two structures measured before: free steps, no move (the
step count is not meaningful; under the template's `patience` it rests).

What it says:

- **SPSA reached the goal in the fewest evaluations** where there was a gain to find (16 to 39), as Spall's argument
  says and the Iris README did not find. The loss here is a count of thresholds crossed: most of KW's probes move one
  weight by `c_k` and round to the same structure (a deadband), so its finite differences are mostly zero, while
  SPSA's perturbation moves every weight at once and flips several choices together. KW spends about 40 evaluations a
  step (fewer when probes repeat a structure) and took 7 to 11 steps in the time; it found 0.050% on `overlap` against
  SPSA's 0.074%, and the same 0.005% on `longlife` in 12 evaluations against SPSA's 9.
- **The gains are small**: at most 0.25% of the sample's description length, under the templates' 1% `margin`, so on
  these cases every method writes modelling2's own structure, and its materializations score as modelling2's. modelling2's
  thresholds and choices are near the optimum of this loss on the tuning cases. The one larger gain (SPSA on `shared`,
  the join of a rollout's progress and a run's end left out) scored worse against the answer key when written (event F1
  1.00 -> 0.86: rollouts merged into their runs), which is why the margin is there: a description length shorter by a
  quarter of a percent is no evidence of a better model.
- Not run here: the held-out suite, aws-sim, larger sizes and longer budgets (the coordinator's comparison).

### Bench smoke against modelling2

`methods_spsa.run`, `methods_gradient.run`, `methods_kiefer_wolfowitz.run` (`research/materialization-inference/bench`),
30 s each, against `methods.modelling2`, names, split all, synthetic tuning cases (5,000 events), before the `margin`
was added (each wrote its best structure, however small its gain):

| case | method | types R | key | ev F1 | states | merges | seconds |
|---|---|---:|---|---:|---|---:|---:|
| shared | modelling2 | 1.00 | 5/5 | 1.00 | 4/5 | 0 | 2 |
| shared | SPSA | 1.00 | 5/5 | 0.86 | 4/5 | 1 | 12 |
| shared | gradient | 1.00 | 5/5 | 1.00 | 4/5 | 0 | 17 |
| shared | KW | 1.00 | 5/5 | 1.00 | 4/5 | 0 | 27 |
| overlap | modelling2 | 1.00 | 4/4 | 1.00 | 3/4 | 0 | 3 |
| overlap | SPSA | 1.00 | 4/4 | 1.00 | 3/4 | 0 | 9 |
| overlap | gradient | 1.00 | 4/4 | 1.00 | 3/4 | 0 | 15 |
| overlap | KW | 1.00 | 4/4 | 1.00 | 3/4 | 0 | 27 |

With the margin, none of these gains is written, and each method's materializations are modelling2's.
