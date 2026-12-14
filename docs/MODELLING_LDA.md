# modelling_lda: modelling2 with discriminant analysis, its complexity chosen by a control loop

`modelling_lda` infers the materializations in the raw event record with programs only (no AI, no money), as
[modelling2](MODELLING2.md) does. It adds a **Gaussian discriminant model** of the events each kind of object
produces. The model is learned by folding sums (n, Σx, Σxxᵀ) as events arrive. The loop controls the model's
**complexity**, as iris_lda does: it climbs a ladder of rungs and goes up one rung only when the simpler model misses
its error goal. The key search is spent only on the families the model is unsure of. It shares its learner with
[modelling_naive_bayes](MODELLING_NAIVE_BAYES.md) (`ergostat/numbers/projgen`). The two templates differ in the model
and in the loop on it. It is used **instead of** `modelling` or `modelling2`, never beside one of them
(`two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_lda
    with:
      accept: all
```

| Setting | Default | What it does |
|---|---|---|
| `seed` | 1 | the seed of the tokens' random codes and of the evaluation's share of events. The same seed and record give the same model |
| `confidence` | 0.9 | the posterior a guess needs before the model counts as sure of an event |
| `doubt` | 0.1 | the share of a family's scored events the model may be unsure of before its key search is spent |
| `error` | 5 | goal `model-good`: the latest evaluation guesses at most this % of the learned events wrong |
| `top` | 5 | the top rung the model may climb to |
| `ridge` | 0.01 | added to every covariance's diagonal (regularisation) |
| `batch` | 2000 | new sampled events the learner scores per step, at most |
| `accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every` | | as in modelling2 |

Its state is its own: `<state>/modelling_lda/infer.db`.

## What it shows

It has all of modelling2's parts. The key finder and `keys-due` are gated by the model, and these parts are added:

| Part | What it is |
|---|---|
| stock `events-waiting` | sampled events not yet scored, and labelled events not yet learned. Goal `events-scored`, block `learner` |
| stock `events-learned`, `events-misfit` | the dataset. Events in the model, guessed right or wrong now |
| stock `model-rung` | the controlled variable: 0 nearest mean, 1 LDA, 2–4 RDA, 5 QDA |
| stock `searches-spared` | families due a key search that the model explained, so the search was not run |
| auxiliary `arrival-error` | the prequential error over the newest 1000 verdicts |
| auxiliary `train-error` | the latest evaluation's error. Goal `model-good` (≤ error), block `escalator` |

## How it works

Every event's vector has 14 numbers:

- the 8 dense features of its values (see modelling_naive_bayes);
- a 6-number seeded random code of its categorical tokens: its family, and the kinds of object whose ids it names.

Each token is a fixed ±1 direction, so a categorical value becomes something a linear boundary can use. Each kind
keeps n, Σx and Σxxᵀ. The pooled within-kind covariance W is Σ_k scatter_k / (N − K). The ladder:

| Rung | Model | Covariance for kind k |
|---|---|---|
| 0 | nearest mean | mean variance of W × I |
| 1 | LDA | W |
| 2, 3, 4 | RDA (Friedman), α = 0.25, 0.5, 0.75 | α Σ_k + (1 − α) W |
| 5 | QDA | Σ_k |

Every covariance gets `ridge`·I, and the regularisation grows if a Cholesky factorisation fails. A kind's score is
log prior − ½ log|Σ| − ½ Mahalanobis², and the posterior is the softmax of the scores.

The **learner** scores each new event before learning it (the prequential guess) and learns it under its label.
The labels come from the same teacher as modelling_naive_bayes: the key search's drafts and the validator's verdicts.

The **escalator** runs while `model-good` is missed. It judges the model at its rung on a seeded share of the learned
events (600 at most). If the model misses `error`, the rung goes up one. The model rests at the first rung that meets
the goal, or stays stuck at `top`. It is judged again only when the learned events have grown by a quarter or the rung
has changed. It never climbs down.

**An example.** Two kinds of object have events of the same shape, told apart only by their spread. Nearest mean and
LDA (shared covariances) misclassify about a fifth of them. The escalator fails rung 0, then rung 1, and goes up to RDA
or QDA, where each kind's own covariance separates them. There it passes and rests (`tests/test_modelling_generative.py`).
In the usual record, a kind's family is its strongest feature, so rung 1 (LDA) meets the goal and the model rests
there.

## The iris model's parts here

| iris_lda | here |
|---|---|
| a flower | a sampled event |
| its species | the kind of object the key search and the validator put it in, or `none` |
| `species` and `pooled` sums | each kind's n, Σx, Σxxᵀ; W computed from them |
| `classifier.rung` | stock `model-rung` |
| an evaluation (judging, passed, failed, stuck) | the escalator's judgement, kept in the learner's state (`eval`, `evals`) |
| `prequential-error-share` | `arrival-error` |
| `model-good` | `model-good` |

## How it differs from modelling2

The materializations come from the same inference, validation, judge and healer. modelling_lda differs in three ways:

- It spends the key search only on families its model is unsure of. A model that misses its goal is trusted with
  nothing, so every due family is searched until the goal is met.
- Its model's complexity is chosen by a control loop.
- It shows the prequential error, the train error and the rung.

The bench method is `research/materialization-inference/bench/methods_lda.py:run`.
