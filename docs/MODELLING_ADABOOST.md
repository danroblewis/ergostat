# modelling_adaboost: modelling2, with each key voted on by boosted stumps

`modelling_adaboost` is modelling2 ([docs/MODELLING2.md](MODELLING2.md)) with one decision learned: **which field names
a class's objects** (its key). It is an ensemble of weak rules that vote, AdaBoost over decision stumps, taught by
ergostat's own expensive check. Everything else is modelling2's, run by the same code: the fold, the profiler, the
key search's tests against chance, drafting, validation, the judge, healing. Like modelling2, it uses programs only (no
AI, no money). It is used **instead of** `modelling` or `modelling2`, never beside them (`check` refuses two:
`two-modellings`). Its family twin is [modelling_random_forest](MODELLING_RANDOM_FOREST.md).

## Switching

```yaml
uses:
  modelling:
    use: modelling_adaboost
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes every modelling2 setting (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`), and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed of its random draws: the same seed and record give the same ensemble |
| `margin` | 0.3 | the vote (from -1, not objects, to 1, objects) a key candidate needs either way before it is trusted without the teacher; and before modelling2's choice of key is traded for another |
| `teach` | 6 | the key candidates the teacher labels at most a run (the least sure first) |
| `rounds` | 40 | the round budget: stumps fitted at most since the labels last changed (new labels reset it) |
| `target` | 0.05 | the training error the booster stops at (the goal `ensemble-fit`) |
| `rate` | 1 | the learning rate: each stump's vote is `alpha = rate × ln((1 − err) / err)` |

Then `ergostat check`, and restart. Its state is modelling2's store (`<state>/modelling2/infer.db`): the counters
and sample are shared, so switching between modelling2 and its ensembles keeps what was folded; the ensemble's own
state (`ens.examples`, `ens.decisions`, `ens.adaboost`) is in the same file's meta.

## What you will see

Everything modelling2 shows (the Materializations pages for `ergostat.candidate`, `ergostat.key`, `ergostat.field`,
`/ergostat.unexplained`, the Inbox), and on the modelling system's diagrams, besides modelling2's stocks, goals and
blocks:

- **stock `examples-unsure`**: key candidates the ensemble's vote is within `margin` of zero on, not yet labelled by
  the teacher. Goal `examples-labelled` holds it at 0; block **`teacher`** drains it (flow `candidates-labelled`).
- **stock `stumps`** (cumulative): the ensemble's rounds. Flow `rounds-boosted` fills it.
- **auxiliary `training-error`**: the share of the teacher's labels the ensemble's vote gets wrong. Goal
  `ensemble-fit` holds it at or under `target`; block **`booster`** acts on it.
- The **`key-finder`** block runs modelling2's key search with the ensemble's vote. Each `ergostat.key` item says the
  key chosen; a key the ensemble changed is the one written as `keyed`.

## How it works

1. **Examples.** Every key search sees, per class of events, the fields that pass its tests (a field whose groups
   agree on the class's other fields beyond chance, whose values come and go, ...). Each such (class, field) is an
   example, a row of 16 value-only features: how many values and their share of the events, how often they recur,
   how well its groups agree on the class's other fields and how well a shuffle does, how long its values live, their
   cadence, how often they appear elsewhere, its path's depth, numeric or not. Never the field's name.
2. **The teacher** (no answer key): ergostat's own expensive check, the Bayesian object-ness evidence
   (`score.evidence`: lives bounded, attributes determined by the id, the same in each window of time, each against
   the same events shuffled). It says *objects* (+1) when the field's objects show more than one bit of evidence, *not*
   (−1) otherwise, or nothing when its objects are mostly one event each. It is spent only where the ensemble is unsure,
   at most `teach` a run, at the key search and by the `teacher` block between searches.
3. **The booster** (SAMME, two classes). Each round fits the stump (one feature, one cut, a side) with the least
   boosting weight on its mistakes, and gives it the vote `alpha`. An example's log weight is the sum of the alphas of
   the stumps that got it wrong: a fold over the stumps, never stored. It boosts at most five rounds a run while
   `training-error` is over `target`. It stops **fit** (at its goal), **spent** (`rounds` since the labels last
   changed), or **stuck** (no stump better than chance). New labels start it again: that is its response to new data.
4. **The vote.** At the next key search each candidate's score is its teacher's label when it has one, else the
   ensemble's vote. modelling2's choice is kept unless it scores `-margin` or lower *and* another passing field scores
   `margin` or higher. That field becomes the key, and its objects are kept only when most have several events, as
   modelling2's `by_evidence` keeps them. When a fit would change a class's key, the booster makes that family due a
   key search (`keys-due`). The change then flows through candidates, the validator and the judge like any of
   modelling2's.

**An example.** Documents edited for months, each event naming the document and its editor. modelling2 keys them by
`editor`, the field of most values its family agreed on, so each editor's edits become one object, documents merged.
The teacher finds the editor's "objects" show no bounded life and no determined attributes (−1), and the document id's
do (+1). After a few such labels the stumps learn that pattern (a value that lives a long time with few events per
value, whose groups agree on the class's other fields). The vote then keys the documents by their id, here and in
classes the teacher never saw. On the bench's `longlife` case (5,001 events) this took keys right from 2 of 3 to 3 of
3, and merged objects from 9% to 0%.

## What plays the iris model's parts here

| iris_adaboost | here |
|---|---|
| a flower (four measurements) | a key candidate: a (class, field) of a key search, 16 value-only features |
| its species (the label) | the teacher's verdict, objects or not (ergostat's object-ness evidence), asked only where the vote is unsure |
| the ballot's `logw` (a fold) | `log_weight`: the alpha of each stump that got the example wrong |
| `train-error-share`, goal `model-good` | `training-error`, goal `ensemble-fit` (`target`) |
| `spent` (40 rounds) / `stuck` (alpha ≤ 0) | the same: `rounds`, and no stump better than chance |
| new flowers in `incoming/` | new key candidates and new labels as the record grows: the budget resets |

## How it differs from modelling2

modelling2 decides a class's key by fixed rules (most values, its family's vote, the lifetime test). This template
makes that one decision learned, from ergostat's own evidence, and generalises it to classes the teacher never asked
about. Nothing else differs: the same store, the same candidates, the same judge. It costs a few evidence checks a run
(each a few milliseconds to a second on the bounded sample). Set `teach: 0` and the vote falls back to what the
stumps have learned. With no stumps it is modelling2's choice.

On the bench (`research/materialization-inference/bench`, `methods_adaboost:run`, with `budget_s` and `seed`; its anytime
curve is the seconds, the teacher's evaluations, and the validated candidates' summed confidence):

```sh
uv run python bench.py run --suite tuning --method methods_adaboost:run
```

## Going back

Change `use:` back to `modelling2` (and drop the settings above) or `modelling`. The materializations it wrote stay in your
model.
