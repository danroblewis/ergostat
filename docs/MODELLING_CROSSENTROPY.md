# modelling_crossentropy: materializations inferred by the cross-entropy method

`modelling_crossentropy` is modelling2 ([MODELLING2.md](MODELLING2.md)) with one part changed: the **structure** of
the materializations it infers (each kind of event's key, and which kinds of event are one kind of object) is chosen by a
stochastic search, the **cross-entropy method**, rather than taken from the inference's own rules alone. Everything
else is modelling2's: the fold of the record into a bounded sample, the field profiles, the key tests, the joins, the
Bayesian score, the drafts, the validator, the judge, the healer. No AI, no money. It is one of several templates that
differ only in their search, so they can be compared.

## Switching

In your `ergostat.yaml`, change the `use:` line of your modelling entry:

```yaml
uses:
  modelling:
    use: modelling_crossentropy
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
      seed: 0                     # the same seed and data give the same structures
```

It is used instead of `modelling` or `modelling2`, never beside either (`check` refuses: `two-modellings`). It takes
all of modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`) and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | seeds the structures drawn: the same seed and data, the same result |
| `population` | 30 | structures drawn from the distribution each generation (the best so far scored beside them) |
| `elite` | 0.2 | the best share of a generation kept; the distribution moves toward it |
| `smoothing` | 0.7 | how far each probability moves toward the elite's frequency in one generation (the step size) |
| `floor` | 0.02 | the least probability a choice's other options keep together: nothing reaches 0 or 1 too early |
| `generations` | 8 | generations one run makes at most |
| `rest-entropy` | 0.15 | settled at or under this entropy (and its best unchanged two generations), the search rests |
| `margin` | 0.005 | the share of the inference's own structure's bits the best must save to be written instead |
| `doubt` | 8 | bits each event costs for a choice about it moved away from the inference's own (see below) |
| `budget` | 20 | seconds one run's generations may take at most |

Its state is its own, `<state>/modelling_crossentropy/infer.db` (the distribution under the meta key `cem`), never
modelling2's. To go back, change the `use:` line again; materializations it wrote stay in your model.

## What you will see

Everything modelling2 shows (the materializations pages, `/ergostat.unexplained`, the Inbox, `# inferred:` materializations in
your `ergostat.yaml`), and on the modelling system's diagrams (Dynamics, Blocks), beside modelling2's stocks, goals and
blocks:

- the auxiliary **`structure-entropy`**: the distribution's entropy over the structural choices, each a share of its
  most, averaged: 1 when nothing is decided, 0 when everything is;
- the stock **`decisions-open`**: the choices whose likeliest option is still under 0.9, with the flows
  `choices-reopened` (rises: new data, a new kind of event) and `choices-settled` (falls: the elite agreed);
- the goal **`structure-settled`**: `structure-entropy <= rest-entropy`;
- the block **`structure-search`** (a program): runs generations while the goal is off, and writes the best structure
  through the same drafting, validating and judging as the key finder.

The key finder (`key-finder`) runs the method too, every time new families are due, with the distribution re-opened.

## How the search works

modelling2's inference makes each structural choice by rule: one key per kind of event, chosen by tests against
chance; kinds of event joined into one kind of object by inclusion tests on their keys' values. Those rules leave
alternatives behind (the other fields and keys of several fields the key search tried, the pairs of kinds whose
values were related). This template turns each into a **choice** with a probability per option:

- `k:CLASS`: the key of a kind of event: the inference's own, another field or key of several fields it tried
  (passed or not), or none (the events left unexplained);
- `j:A|B`: whether two kinds of event are one kind of object (on/off): every pair the inference joined, and every pair
  its join tests found related beyond chance (except two kinds it found related as two objects, one living a life of
  its own beside the other's: those stay two, an invariant).

A **structure** is one option for every choice. Its **score** is the bits it codes the sample in (modelling2's
Bayesian score, `projinfer/score.py`): the prior (each kind, each class, each field named), the prequential code of the
later events from counts fitted on the earlier ones (an object's next event, its kind, its values), 8 bits for each
object that breaks a constraint (born mid-life, born twice, moving after it finished, an attribute changing), and
`doubt` bits for each event a choice moves away from the inference's own (the evidence of its tests, which the code
alone does not see). Fewer bits is better.

Each **generation**: draw `population` structures from the distribution (seeded), score each (with the best so far),
keep the best `elite` share, and move each probability toward the elite's frequency of it:
`p <- (1 - smoothing) p + smoothing f`, floored (each choice's other options keep `floor` between them) and normalised.
New choices start leaning 0.6 to the inference's own option. When the entropy is at most `rest-entropy` and the best
has stayed the same for two generations, the search rests; new data mixes every choice a tenth back toward uniform
(it re-opens). The best is written in place of the inference's own only when it saves `margin` of its bits.

**Example.** A shop's orders, three kinds of event (`order.created`, `order.paid`, `order.shipped`), each with
`order_id`, `customer` and `host`. The inference keys each by `order_id` and joins the three. The choices: for each
kind, `order_id`, `customer`, `host` or none; three joins. The first generation draws 30 structures; most key by
`order_id` (0.6), some by `host`. Keyed by `host`, three "objects" each see hundreds of `order.created`, and every
`order_id` must be coded as a value; keyed by `order_id`, each id is coded once and each later event is cheap.
The 6 elite all key by `order_id` and join the three, so after a generation `order_id`'s probability is
`0.3 * 0.6 + 0.7 * 1 = 0.88`, after two 0.96, and the entropy falls under 0.15 within a few generations: settled.
On data where the inference's rules are wrong (a key its tests passed over, two kinds it failed to join), the
elite find the cheaper structure and it is written instead.

## How it differs from modelling2

| | modelling2 | modelling_crossentropy |
|---|---|---|
| the key and join choices | made once, by rule (tests against chance) | the rule's answer is the starting lean; a distribution over the alternatives, searched by sampling and scored by bits |
| what it can find | what its tests pass | any key it tried or join it tested, when it codes the sample in fewer bits |
| cost per key search | one inference | one inference, generations of scored structures (each kind's code cached), and one more inference when the best differs |
| new measures | | `structure-entropy`, `decisions-open`, goal `structure-settled`, block `structure-search` |

On the bench's synthetic cases it agrees with modelling2 (the inference's own structure is the best it finds), at
about two to three times the time. Its score is projinfer's shared score of a structure ([the score every strategy climbs](MODELLING2.md#the-score-every-strategy-climbs)), which charges
coarse keys and merged relations as unexplained and more; `doubt` and the relation invariant stay as the inference's
own evidence.

## The bench

`research/materialization-inference/bench/methods_crossentropy.py`: `run(events, apply_to=None, budget_s=60, seed=0,
log=None, curve=None)`, output as `methods.modelling2`'s; `curve(seconds, evaluations, best_bits)` after each
generation.

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_crossentropy:run --only single,composite2 --conditions names
```
