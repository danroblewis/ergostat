# modelling_perceptron: modelling2's validator steered by an averaged perceptron

`modelling_perceptron` is modelling2 ([docs/MODELLING2.md](MODELLING2.md)) with one thing changed: its validator, the
expensive check, is steered by a cheap linear classifier that learns, from the validator's own verdicts, what the
validator will say. Its sibling with another learning rule is
[modelling_passive_aggressive](MODELLING_PASSIVE_AGGRESSIVE.md). It comes from the owner's Iris model
`~/chirp/iris_perceptron` (an Iris classifier trained by the averaged perceptron, mistakes the training signal).
Programs only: no AI, no money. Used **instead of** `modelling` or `modelling2`, never beside one (`check` refuses
it: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_perceptron
    with:
      accept: all                 # write each materialization the judge passes, at once
      # seed: 0                   # the classifier's draws and orders: the same seed and record, the same steps
      # mistakes: 0.15            # the classifier's error on its kept verdicts that is enough (goal classifier-good)
      # doubt: 0.5                # the doubt band, in standard deviations of margin
```

It takes modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`: the same
meaning and defaults) and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the seed of the classifier's draws and orders (ties, the trainer's passes) |
| `mistakes` | 0.15 | the goal `classifier-good`: its error on its kept verdicts at or under this; it turns candidates away itself only while the goal holds |
| `doubt` | 0.5 | the doubt band: a candidate whose margin (the averaged weights' score over their norm, in standard deviations of the features) is under this is *doubtful*, checked first; past it on the reject side, once trusted, it is turned away without the check |
| `explore` | 0.2 | the share of the candidates it is sure of that still go to the check (1: every one is checked, the classifier only orders them) |
| `checks` | 6 | the validator's expensive checks a run at most (the key finder's pass, back to back, takes up to 50) |
| `epochs` | 1 | the trainer's passes over the kept verdicts a run, while its goal is off |

There is no learning rate: with standardised features and weights from zero, a perceptron's decisions do not depend on
one (every weight is a sum of whole points; scaling them all scales the score, never its sign or the order of the
margins).

Back to modelling2: change the `use:` line back. The store (`<state>/modelling2/infer.db`) is shared: the classifier
is kept in it beside modelling2's counters and is left unused.

## What you will see

Everything modelling2 shows (its six loops, its stocks, the candidates, fields and keys pages), and a seventh loop:

- **stocks** `verdicts-kept` (the validator's verdicts kept as the classifier's labelled examples, at most 400),
  `verdicts-wrong` (those it decides wrong now), `checks-spared` (a running total: candidates it turned away itself,
  sparing the check);
- **auxiliary** `classifier-error` (`verdicts-wrong` over `verdicts-kept`), held by **goal** `classifier-good` at or
  under `mistakes`;
- **block** `trainer` (a program, function learn): while the goal is off, `epochs` passes over the kept verdicts in a
  seeded order, the perceptron's update on each it gets wrong; flow `mistakes-learned` drains `verdicts-wrong`;
- the **validator** block's description says the order it takes candidates in; each `ergostat.candidate.validated` or
  `.rejected` event it writes carries `margin` (the classifier's, before the verdict), `said` (what the classifier
  said), `mistake` and `explored`; one the classifier turned away carries `ruled: classifier` and its margin, and is
  drafted again when its evidence grows by a quarter (modelling2's hysteresis).

## How it works, in plain words

Every candidate materialization modelling2 drafts is a point of 22 numbers read from it as drafted and from the value
profiles of its key's fields: how many events and objects it has, events per object, how many kinds of event, states,
fields, families and links, the key's arity; how distinct, keyable, numeric, recurring and long-lived its key's values
are. They are standardised (a running mean and variance over every candidate seen). The validator's check (compile
each variant, fold it over the sample, score it on held-out time) says validated (+1) or rejected (-1).

The perceptron is a weight per number and a bias. Before each check it says its guess (the sign of its score), and
after it compares: right, nothing changes; wrong (a *mistake*), every weight moves by the point, `w += y x`. It decides
with the *averaged* weights (their mean over every check), which settle where the plain ones keep swinging when no
line separates the verdicts.

It is used three ways:

1. **the order** the validator takes candidates in: the most doubtful first (the least margin), so the checks go where
   the classifier would learn most and is least able to stand in;
2. **sparing the check**: once it is trusted (12 verdicts of both kinds kept, its error on them at or under
   `mistakes`), a candidate whose margin is past `doubt` on the reject side is turned away without the check, except a
   seeded share `explore` of them, still checked, so its labels never come only from where it agrees with itself;
3. **the trainer**: its error on the kept verdicts is a measured auxiliary, and while it is over `mistakes` the trainer
   passes over them again (the epochs of the Iris model).

An example. A record of orders and of queue-depth readings: the first search drafts an `order` candidate (300 events,
80 objects, four kinds of event, three states; its key's values distinct, keyable, short-lived) and a reading
candidate per queue (30 events, 30 objects, one kind, no state; its key numeric and recurring). The first dozen
candidates are all checked (it knows nothing yet; every guess at zero weights is a mistake). Then the readings, which
the validator always rejected, score far below zero: the next one is turned away without the check (four in five of
them; the fifth is still checked), while an odd one, a small kind with two states, sits in the doubt band and is
checked first.

## What plays the Iris model's parts

| Iris (`iris_perceptron`) | here |
|---|---|
| a flower (4 measurements) | a candidate materialization (22 features from its draft and its key's value profiles) |
| its species, the label | the validator's verdict (validated or rejected): ergostat's own expensive check, never an answer key |
| the 15 weights, folded from the mistakes | 23 weights (22 and a bias), the averaged ones deciding, kept in modelling2's store |
| a check of one flower | a check of one candidate by the validator, the perceptron scored against it first |
| train-error-share, goal model-good | `classifier-error`, goal `classifier-good` |
| epochs, the least recently checked first | the trainer's passes in a seeded order; live, the most doubtful candidate first |

## How it differs from modelling2

The inference (fold, profiles, keys tested against chance, joins, drafting), the writer, the judge and the healer are
modelling2's own code, unchanged. Only the validator's order and its spared checks differ, and the classifier's loop is
added. On a small record every candidate is still checked (it is not trusted yet), so it writes what modelling2 writes;
on a big one with many candidates it spends the validator where it is unsure. Its risk: a true kind turned away by a
classifier that is wrong about it; `explore`, and the redraft when evidence grows, are the guards. `explore: 1` makes it
modelling2 with a different order.

The bench method is `research/materialization-inference/bench/methods_perceptron.py` (`run`, with `budget_s`, `seed` and
an anytime `curve(seconds, evaluations, best)`; `best` is its own objective, the share of the events read taken by a
validated candidate).
