# modelling_random_forest: modelling2, with each key voted on by a forest of shallow trees

`modelling_random_forest` is modelling2 ([docs/MODELLING2.md](MODELLING2.md)) with one decision learned: **which field
names a class's objects** (its key). It is an ensemble of weak rules that vote: a random forest of shallow trees,
taught by ergostat's own expensive check. Everything else is modelling2's, run by the same code. Like modelling2, it
uses programs only (no AI, no money). It is used **instead of** `modelling` or `modelling2`, never beside them (`check`
refuses two: `two-modellings`). Its family twin is [modelling_adaboost](MODELLING_ADABOOST.md): the same examples,
teacher and vote, but a different learner.

## Switching

```yaml
uses:
  modelling:
    use: modelling_random_forest
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes every modelling2 setting (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`), and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed of every bootstrap and feature subset: the same seed and record give the same forest |
| `margin` | 0.3 | the vote (from -1, not objects, to 1, objects) a key candidate needs either way before it is trusted without the teacher; and before modelling2's choice of key is traded for another |
| `teach` | 6 | the key candidates the teacher labels at most a run (the least sure first) |
| `trees` | 60 | the forest's size at most; full, it retires its oldest tree grown on a quarter less data than there is now for each tree it plants, else it stops |
| `min-trees` | 15 | the trees grown before the out-of-bag error may stop growth |
| `target` | 0.1 | the out-of-bag error it stops growing at (the goal `ensemble-fit`) |
| `plateau` | 0.01 | the plateau detector: it grows on while its out-of-bag error fell more than this over its last four plantings |
| `depth` | 3 | each tree's levels at most |

Then `ergostat check`, and restart. Its state is modelling2's store (`<state>/modelling2/infer.db`): the counters
and sample are shared. The teacher's labels (`ens.examples`) are shared with modelling_adaboost, so switching between
the two keeps them. The forest is `ens.random_forest`.

## What you will see

Everything modelling2 shows (the Materializations pages for `ergostat.candidate`, `ergostat.key`, `ergostat.field`,
`/ergostat.unexplained`, the Inbox), and on the modelling system's diagrams, besides modelling2's stocks, goals and
blocks:

- **stock `examples-unsure`**: key candidates the forest's vote is within `margin` of zero on, not yet labelled.
  Goal `examples-labelled` holds it at 0; block **`teacher`** drains it (flow `candidates-labelled`).
- **stock `trees-standing`**: the forest. Flow `trees-planted` fills it; flow `trees-retired` drains it as the forest
  follows drift.
- **auxiliary `oob-error`**: the out-of-bag error, the forest's live and honest measure. Goal `ensemble-fit` holds it
  at or under `target`; block **`grower`** acts on it.
- The **`key-finder`** block runs modelling2's key search with the forest's vote.

## How it works

1. **Examples and the teacher**: as in [modelling_adaboost](MODELLING_ADABOOST.md#how-it-works). Each (class, field)
   that passes the key search is a row of 16 value-only features. The teacher is ergostat's Bayesian object-ness
   evidence, asked only where the forest is unsure, at most `teach` a run.
2. **A tree** is a CART tree (Gini impurity), at most `depth` levels deep. Each split chooses among a random
   √16 = 4 of the features, and the tree is grown on a bootstrap: as many draws, with replacement, as there are
   labelled examples. The forest's vote is the mean of its trees' leaf shares, from −1 to 1.
3. **Out of bag.** An example a tree's bootstrap left out is out of bag for that tree. The vote of only those trees
   on it is a free validation estimate. `oob-error` is the share of labelled examples it gets wrong; one with no such
   vote counts as wrong, so a small forest is not flattered.
4. **Growth.** The grower plants two trees a run while fewer than `min-trees` stand, while `oob-error` is over
   `target`, or while the error fell more than `plateau` over the last four plantings (the plateau detector: growing
   still helps). Otherwise it rests.
5. **Drift.** Once `trees` stand, the forest is full. For each tree it plants it retires its oldest tree that was
   grown on a quarter less labelled data than there is now. It also retires a tree whose examples have all been
   dropped from the bounded store. When no tree is stale it stops (`full`): a cap on a regulator whose goal cannot be
   reached.
6. **The vote**: the same rule as modelling_adaboost's. modelling2's choice is kept unless it scores `-margin` or
   lower and another passing field scores `margin` or higher. A fit that would change a class's key makes its family
   due a key search.

**An example.** Documents edited for months, each event naming the document and its editor. modelling2 keys them by
`editor`. The teacher labels the editor not objects and the document id objects. The trees, grown on bootstraps of
those labels, learn the pattern. The forest's vote keys the documents by their id. On the bench's `longlife` case
(5,001 events) keys right went from 2 of 3 to 3 of 3, and merged objects from 9% to 0%.

## What plays the iris model's parts here

| iris_random_forest | here |
|---|---|
| a flower (four measurements) | a key candidate: a (class, field) of a key search, 16 value-only features |
| its species | the teacher's verdict, objects or not, asked only where the forest is unsure |
| a tree on a bootstrap of 120 flowers, 2 measurements a split | a tree on a bootstrap of the labelled candidates, 4 features a split |
| `oob-error-share`, goal `oob-good` | `oob-error`, goal `ensemble-fit` (`target`) |
| `enough-trees` (25), `still-helping` (the delay block) | `min-trees` and `plateau`, rules of the grower |
| `full` at 120 trees | `full` at `trees`; the oldest trees grown on old data retired so it follows drift |

## How it differs from modelling2

modelling2 decides a class's key by fixed rules. This template learns that one decision from ergostat's own evidence,
with an honest out-of-bag estimate of how well it learned it. It differs from modelling_adaboost in the learner:
averaged trees on bootstraps do not chase a few mislabelled examples as boosting does, and old trees can be retired
when the record changes. It costs a few evidence checks a run and a few milliseconds of tree growing.

On the bench: `methods_random_forest:run` (`budget_s`, `seed`, the same anytime curve as modelling_adaboost's).

## Going back

Change `use:` back to `modelling2` (and drop the settings above) or `modelling`. The materializations it wrote stay in your
model.
