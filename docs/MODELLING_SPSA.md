# modelling_spsa: modelling2's structure, relaxed and tuned by simultaneous perturbation

`modelling_spsa` infers the materializations the raw event record holds exactly as [modelling2](MODELLING2.md) does
(programs only, no AI, no money; its fold, profiler, candidates, validator, writer, judge and healer), and adds one
loop: the inference's *structure* (its thresholds and its discrete choices) is made real numbers and improved by
**SPSA**, simultaneous perturbation stochastic approximation (Spall), as `~/chirp/iris_spsa` trains its classifier.
It is one of three templates of one family; the others get the gradient differently:
[modelling_gradient](MODELLING_GRADIENT.md) (the delta rule) and [modelling_kiefer_wolfowitz](MODELLING_KIEFER_WOLFOWITZ.md)
(a finite difference per weight). It is used instead of `modelling` or `modelling2`, never beside one (`check`:
`two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_spsa
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings but `fitness` (here a weight the method tunes, starting at modelling2's 0.95):
`accept`, `coverage`, `backfill`, `ignore-events`, `every`; and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed of every random draw (the perturbations' signs): the same seed and record, the same structures tried |
| `gain` | 0.5 | a: the first step's largest move of a weight (log-odds; the first gradient sets the scale) |
| `perturbation` | 1 | c: how far every weight is moved either way to estimate the gradient (a choice at its start flips under 1) |
| `stability` | 2 | A, Spall's stability constant: `a_k = a (1+A)^alpha / (k+1+A)^alpha` |
| `alpha`, `gamma` | 0.602, 0.101 | how fast `a_k` and `c_k = c / (k+1)^gamma` fall with the steps `k` (0: constant) |
| `steps` | 200 | the steps taken at most after the data last changed, before it rests |
| `patience` | 30 | steps with no better structure (by a thousandth of modelling2's loss) before it rests |
| `sample` | 3000 | the events (whole objects) of the bounded sample each structure is scored on |
| `margin` | 0.01 | the share of modelling2's loss a structure must be under before it is run instead of modelling2's |

Then `ergostat check`, and restart (or let the engine reload). Going back: change the `use:` line. Its state is
modelling2's (`<state>/modelling2/infer.db`) plus `<state>/modelling2/relax-spsa.json`; the materializations it wrote stay.

## How it works, in plain words

modelling2's key search decides, among other things: which field keys each kind of event (the field that passed its
tests against chance, or another that passed too), whether two kinds of event are about the same objects (a join, an
inclusion dependency between their keys' values), and it compares numbers with thresholds (the key and join tests'
false discovery rates, the effect a key needs beyond chance, how much of one side's values a join needs, the share of
its events a materialization must take). Here each of those is a real number, a *weight* `theta`
(`ergostat/numbers/relax.py`):

- 5 thresholds (`fitness`, `key-fdr`, `key-gain`, `join-fdr`, `join-overlap`), each through a sigmoid into its range;
- 2 switches (`state-by-score`: a materialization's state field chosen by the score; `template-split`: an id mined from a
  message template keys a class only when none of its own fields does), on when the weight is positive;
- a key choice for each of the largest 4 classes with an alternative: a softmax over the search's own key and up to
  two other fields that passed; the largest weight is the key (a forced key);
- the 4 joins nearest the overlap threshold, each kept when its weight is positive.

So 10 to 25 weights. At the start they round to modelling2's own structure exactly. The **loss** of a set of weights is
the bounded sample's description length, in bits an event, under its rounding: modelling2's search run on the sample
with those thresholds and choices, scored by projinfer's shared score of a structure ([the score every strategy climbs](MODELLING2.md#the-score-every-strategy-climbs), `score.judge`):
each materialization it finds costing its prior, every event coded in one *prequential* code (fitted on the first half of
the events' time, scored window by window after), each event no materialization takes its raw code, each event breaking an
invariant (a key of few values, records, objects born twice, two of modelling2's lifecycles merged, kinds whose objects
never meet, constraints broken on held-out time) charged as unexplained and more; plus 4 bits for each of
`infer.validate`'s violations (two starts, events after a finished state, a transition seen once, an attribute
changing).

**A step** draws a random sign for every weight, scores the two structures `theta + c_k delta` and `theta - c_k delta`
(two runs of the search on the sample, whatever the number of weights), estimates the whole gradient from the
difference, `g_i = (L+ - L-) / (2 c_k delta_i)`, and moves `theta` by `-a_k g`. Every structure scored is one that could
be written: the best seen is kept, and once it is under modelling2's loss by `margin` (1%: the loss of a sample is an
estimate, and a smaller gain is no reason to leave modelling2's structure), its rounding is what the key finder runs.

*An example.* On a CI record (runs, their steps, rollouts named by a run's number, issues and pull requests; the
benchmark's `shared` case), the 21 weights are the 5 thresholds, the 2 switches, key choices for four forge classes
(the number, or a host field that also passed), and four joins (pull opened with merged, issue opened with closed, a
rollout's progress with a run's end). In the smoke run its third step found a structure with the join of a rollout's
progress and a run's end left out (kept in modelling2) and the key test's false discovery rate down, 0.3% shorter on
the sample. Written, it scored worse on the benchmark (the rollouts merged into their runs: event F1 1.00 -> 0.86);
under the 1% margin it is not written, and modelling2's structure stays. (That was before 2026-12-02: the shared score
now charges the rollouts' events, two lifecycles merged, as unexplained and more, so that structure scores worse.)

**When the data changes** (the record read grew by a quarter since the schedule started), the schedule restarts:
`k = 0` (the gains back at `a` and `c`), a new bounded sample, the weights carried over. Robbins-Monro decay suits a
loss measured once; a regulator asked to learn again needs its gain back (the Iris Kiefer-Wolfowitz README's
"Resetting the schedule").

## What plays the Iris model's parts

| iris_spsa | modelling_spsa |
|---|---|
| the dataset (flowers) | the bounded sample of the record (whole objects, at most `sample` events) |
| the labels (species) | none: no answer key. The teacher is ergostat's own expensive check, the Bayesian score (prior and prequential code) with the validator's invariants |
| the 15 weights | the 10 to 25 weights of the relaxed structure |
| the loss (misclassified flowers) | bits an event of the sample's code under the rounded structure |
| `perturbation` items, `score_perturbation.py`, `update_weights.py` | the step's two perturbed structures (`perturbations-due`), the scorer, the updater |
| goal `model-good` | the method rests (no step due) after `patience` steps without a better structure |
| a published version | the best structure, run by the key finder and written through the judge |

## What you will see, and where

Everything modelling2 shows (its materializations pages, `/ergostat.unexplained`, its stocks, goals and blocks), and on the
modelling system's diagrams:

- stocks `perturbations-due` (the step's perturbed structures not yet scored; 1 when the schedule is due to restart),
  `perturbations-scored` (a step waiting for its update), `steps-taken` (k);
- auxiliaries `structure-loss` (the best structure's bits an event), `loss-gain` (its share under modelling2's own on
  the same sample), `gain-now` (`a_k`);
- goals `perturbations-clear` and `perturbations-applied`, served by the blocks `perturbation-scorer` and `updater`
  (programs); `keys-due` also counts a better structure not yet run, so the `key-finder` runs it.

## How it differs from modelling2

The same programs make and write the materializations; modelling2 runs them at fixed thresholds and makes each choice by
its own rule, once. modelling_spsa keeps measuring, on the sample, whether other thresholds and choices describe the
record in fewer bits, and runs the best. It costs two searches on the bounded sample a step (about half a second each
on 3,000 events), only while it has not rested.

## Bench smoke

See [MODELLING_KIEFER_WOLFOWITZ.md](MODELLING_KIEFER_WOLFOWITZ.md#kiefer-wolfowitz-against-spsa-evaluations-to-the-goal)
for the comparison of the three methods in evaluations and against modelling2.
