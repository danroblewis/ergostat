# modelling_passive_aggressive: modelling2's validator steered by a passive-aggressive classifier

`modelling_passive_aggressive` is modelling2 ([docs/MODELLING2.md](MODELLING2.md)) with its validator, the expensive
check, steered by an online linear classifier trained by the passive-aggressive rule (PA-I, Crammer et al. 2006) on
the validator's own verdicts. It is the sibling of [modelling_perceptron](MODELLING_PERCEPTRON.md): the same features,
the same uses of the classifier, the same seventh loop; only the learning rule and its knob differ. It comes from the
owner's Iris model `~/chirp/iris_passive_aggressive`. Programs only: no AI, no money. Used **instead of** `modelling`
or `modelling2`, never beside one (`check` refuses it: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_passive_aggressive
    with:
      accept: all                 # write each materialization the judge passes, at once
      # aggressiveness: 0.1       # C, the cap on each step
      # mistakes: 0.15            # the classifier's error on its kept verdicts that is enough (goal classifier-good)
      # seed: 0
```

It takes modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`) and these:

| Setting | Default | What it does |
|---|---|---|
| `aggressiveness` | 0.1 | C, the cap on each step: `tau = min(C, loss / |x|^2)`. Small: each verdict moves the weights a little, and a noisy verdict little; large: each mistake corrected at once (C infinite is plain PA) |
| `mistakes` | 0.15 | the goal `classifier-good`: its error on its kept verdicts at or under this; it turns candidates away itself only while the goal holds |
| `explore` | 0.2 | the share of the candidates it is sure of that still go to the check |
| `checks` | 6 | the validator's expensive checks a run at most (the key finder's pass, back to back, takes up to 50) |
| `epochs` | 1 | the trainer's passes over the kept verdicts a run, while its goal is off |
| `seed` | 0 | the seed of its draws and orders |

Back to modelling2: change the `use:` line back (the store is shared; the classifier is left unused in it).

## What you will see

modelling2's loops and stocks, and the classifier's loop, as in modelling_perceptron: stocks `verdicts-kept`,
`verdicts-wrong`, `checks-spared`; auxiliary `classifier-error` held by goal `classifier-good` at or under `mistakes`;
block `trainer` (a program, function learn) draining `verdicts-wrong` through flow `mistakes-learned`. One more
auxiliary: **`hinge-loss`**, the mean hinge loss a check, `max(0, 1 - y w.x)` on each verdict as it came (0 while every
verdict is right by its margin of 1). Each validator event carries the classifier's `margin`, what it `said`, whether
it was a `mistake`, and whether it was `explored`; one it turned away itself carries `ruled: classifier`.

## How it works, in plain words

Each candidate is a point of 22 standardised features (its size and shape as drafted, its key fields' value profiles:
docs/MODELLING_PERCEPTRON.md lists them), labelled by the validator: validated +1, rejected -1. The classifier's score
is `w.x`; its margin on a verdict is `y w.x`. The rule:

- right by a margin of 1 or more (no hinge loss): **passive**, nothing changes;
- otherwise, with loss `1 - y w.x`, **aggressive**: the weights move by `tau y x`, `tau = min(C, loss / |x|^2)`, the
  least step that would make the point right by its margin, capped at C.

So unlike the perceptron it learns from the verdicts it got right but only just, and it never steps further than it
must. It decides with its online weights; a candidate is *doubtful* while its score is inside the margin (|w.x| < 1),
and the validator takes those first. Once trusted (12 verdicts of both kinds kept, its error on them at or under
`mistakes`), a candidate scoring -1 or less is turned away without the check, except a seeded share `explore`. The
trainer passes over the kept verdicts while its error is over `mistakes` (the epochs).

An example. After a dozen verdicts its weights say that a candidate with one kind of event, no state and a numeric,
recurring key is rejected (the validator turned all such away: readings). A new candidate like that scores -2.4: past
the margin, so it is turned away, the check spared. A small kind with two states scores -0.3: inside the margin,
checked first; validated, the loss is 1.3, `|x|^2` is 26, so `tau = min(0.1, 0.05) = 0.05`, and the weights move a
twentieth of the way along it.

## What plays the Iris model's parts

| Iris (`iris_passive_aggressive`) | here |
|---|---|
| a flower | a candidate materialization (22 features) |
| its species | the validator's verdict: ergostat's own expensive check, never an answer key |
| 15 weights, `w_y += tau x` | 23 weights (22 and a bias), `w += tau y x`, kept in modelling2's store |
| margin, hinge loss, `tau = min(C, loss / 2|x|^2)` | the same for two classes: `tau = min(C, loss / |x|^2)` |
| aggressiveness C | `aggressiveness` |
| goal model-good, passes | goal `classifier-good`, the trainer's epochs |

## How it differs from modelling2

As modelling_perceptron: the inference, writer, judge and healer are modelling2's code, unchanged; only the validator's
order and its spared checks differ, and the classifier's loop is added. With `explore: 1` it is modelling2 with a
different order.

The bench method is `research/materialization-inference/bench/methods_passive_aggressive.py` (`run`, with `budget_s`,
`seed`, `C`, and an anytime `curve(seconds, evaluations, best)`).
