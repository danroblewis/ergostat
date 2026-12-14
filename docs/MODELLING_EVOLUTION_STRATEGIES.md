# modelling_evolution_strategies: the inferred structure chosen by evolution strategies

`modelling_evolution_strategies` is modelling2 (docs/MODELLING2.md) with one step changed: the structure its key
search writes (each kind of event's key, which kinds of event are one kind of object, each kind's state field) is
chosen by **evolution strategies** over a continuous relaxation of that structure, not taken as the inference made it.
Everything else is modelling2's own: the fold, the profiler, the candidate finder, the validator, the writer, the
judge, the healer, the same state (`<state>/modelling2/infer.db`). No AI and no money.

It comes from the owner's Iris model `~/chirp/iris_evolution_strategies` (OpenAI-style ES with mirrored pairs).

## Switching to it

Use it in place of `modelling` or `modelling2` (never beside them: `check` says `two-modellings`):

```yaml
uses:
  modelling:
    use: modelling_evolution_strategies
    with:
      accept: all          # write each materialization the judge passes (else it waits for you in the Inbox)
      # seed: 0            # the draws' seed: a search is the same given its seed and its sample
      # pairs: 6           # mirrored pairs a generation
      # sigma: 1.5         # the step size it starts from (the step-sizer moves it)
      # alpha: 1           # the learning rate
      # generations: 3     # generations a run at most
      # patience: 5        # generations with no better structure before the search is settled
      # informative: 0.5   # the least share of pairs that must tell the update something
      # thresholds: 0      # 1: a mirrored pair a run on the inference's thresholds too
      # budget: 20         # seconds a run's search may take
```

Every modelling2 setting (`fitness`, `coverage`, `backfill`, `ignore-events`, `every`) is there too, with its default.
Switching from modelling2 keeps its state: the cursor, the sample and the candidates carry on.

## What it shows

The Dynamics, Blocks and Process diagrams have all of modelling2's stocks, flows, goals and blocks, and these:

| part | what it is |
|---|---|
| stock `step-size` | sigma, the perturbations' scale (in logits) |
| stock `generations` | generations run, a running total (items of `es-generation` updated) |
| auxiliary `informative-share` | the share of the last generation's mirrored pairs whose two sides scored differently |
| auxiliary `structure-loss` | the written structure's loss in bits (minus its Bayesian score; invariants as penalties) |
| auxiliary `fitness-spread` | the last generation's fitness standard deviation |
| auxiliary `search-open` | 1 while the search is not settled |
| goal `pairs-informative` | informative-share at or over `informative`: held by the **step-sizer** |
| goal `search-settled` | search-open at 0: held by the **improver** |
| flows `step-size-grown`, `step-size-shrunk`, `generations-run` | the step size's moves; the generations as they run |
| materialization `es-generation` | one item a generation: each member scored (`es-generation.scored`, its fitness) folded into `fitness_mean`, `fitness_sd` (`mean`, `stdev`), `fitness_best`, `members`; then its update (`es-generation.updated`: sigma, the informative share, the loss, the step's norm) |

So the method's own state is on the page: the step size as a stock, each generation an object with its history, the
fitness spread as a fold of the members, the two loops holding it.

## How it works

**The relaxation.** The key finder runs modelling2's inference over the sample. The inference makes choices; each
option of each choice gets a number (a logit), its weight that number through a sigmoid:

- each class of events' key: the field (or fields together) it chose, the others its key search tried and passed
  against chance, or none;
- each pair of classes the inference made one kind of object, or whose key values are each contained in the other's:
  one kind or two (on when its weight is over a half);
- each class's state field: one of its fields with 2 to 12 values, or none (the states its kinds of event).

The **rounded** structure takes each choice's heaviest option. Started at the inference's own options (logit +2, the
others -2), it rounds to what modelling2 would write, so an untouched search changes nothing.

**The loss** of a structure is minus projinfer's shared score of it on the bounded sample ([the score every strategy climbs](MODELLING2.md#the-score-every-strategy-climbs),
`score.judge`), in bits: the prior (each kind of object, each class and field it names) plus every event's
prequential code in one code (fitted on the earlier, scored on the later), each event breaking an invariant (a key of
few values, records, objects born twice: a step of a lifecycle coming twice in one object, two of the inference's
lifecycles merged, kinds whose objects never meet, a constraint of the fit broken) or of a kind predicting nothing of
its new objects charged as unexplained and more. Field names are never read: everything compared is values.

**A generation.** Draw `pairs` directions `e` (a normal number per parameter). For each, score the structure
`theta + sigma e` rounds to and the one `theta - sigma e` rounds to: their fitness is minus their loss. Rank the
generation's fitnesses (centred, -0.5 to 0.5: a pair's say does not depend on how many bits the sample holds, the
fix the Iris model's README names for its mislabelled flowers), and move

```
theta += alpha / (2 sigma n) * sum over pairs (F+ - F-) * e
```

The best rounded structure seen is kept. When it beats the inference's own by at least 0.1% of the loss, the
inference is run again with it in place (each class's key put in before the joins, the kinds made from its joins
after) and that is what is drafted, validated and written; else the inference's own is. Drafts of classes whose
chosen state field is none lose their state-field variant, so the validator chooses among those without.

**The loops.** A pair whose two sides round to equally good structures tells the update nothing. The step-sizer
holds the informative share at or over `informative`: it grows sigma by 1.3 while too few pairs differ (the
perturbations are too small to change the rounded structure) and shrinks it by 0.85 when over 90% do. The improver
runs generations on the sample as it is, every minute, while the search is open; it is settled after `patience`
generations with no better structure, and the key finder's next run (the sample grown by a quarter) opens it again.

**Thresholds** (`thresholds: 1`): one mirrored pair a run on the inference's own thresholds (the key search's false
discovery rate and gains, the joins' and the domains' levels, each a logit mapped into its range), each side a whole
inference scored by the loss of the structure it chooses. Off by default: on the bench the score then preferred
thresholds that join kinds sharing values (a CI run and the rollout named by its number), which loses a kind (measured
before 2026-12-02; the shared score now charges two lifecycles merged, not yet measured with thresholds on).

**An example.** A shop's order events (`order.created`, `paid`, `shipped`) carry `order_id`, a customer and a host
of three values. The inference keys each kind by `order_id`. The relaxation also offers each kind's key as `host`
(it passed the key test: its groups agree on other fields) and a state field (`status`). A perturbation that rounds
`order.paid`'s key to `host` merges every order paid on a host into one object: `paid` comes once an order under
`order_id`, dozens of times a host, so that structure breaks the lifecycle invariant hundreds of times and scores far
worse; the pairs move the weight of `host` down. A perturbation dropping the state field `status` changes the code
little (its values follow the kinds of event); whichever codes the later events in fewer bits wins.

## What plays the Iris model's parts

| Iris model | here |
|---|---|
| the dataset (flowers) | the bounded sample of the event record (modelling2's store), no answer key |
| the labels | none: the teacher is ergostat's own expensive check, the Bayesian score (prequential prediction of later events) with the invariants |
| the 15 weights | the logits of every structural choice (and, with `thresholds: 1`, the thresholds) |
| fitness (summed log-probability of the true species) | minus the structure's code length in bits, ranked |
| a generation of antithetic pairs | the same: `pairs` mirrored pairs |
| `lr`, `sigma` | `alpha`, `sigma` (sigma held by the step-sizer) |
| the goal (at most 5% misclassified) | `search-settled` (no better structure in `patience` generations) and modelling2's own goals |
| the generation materialization (mean fitness, stdev) | `es-generation` (`fitness_mean`, `fitness_sd` folded from its members) |

## How it differs from modelling2

modelling2 takes each choice as its tests made it, one after another (a key, then the joins over the keys found).
This template treats the choices together as one structure and searches around the inference's own for one that
codes the sample in fewer bits without breaking an invariant. It is never worse by its own score: a structure is
written only when it beats the inference's own. It costs more: a generation scores `2 x pairs` structures (each
kind's code is cached by what it holds, so a structure met again is free), and the improver keeps running while the
search is open.

## The bench

`research/materialization-inference/bench/methods_evolution_strategies.py` (`run(events, apply_to=None, budget_s=60,
seed=0, log=None, curve=None)`): the same pipeline under a wall-clock budget, the step-size loop run inline after each
generation, the anytime curve `(seconds, evaluations, best bits)` told to `curve`:

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_evolution_strategies:run --only shared-101,numeric-101
```
