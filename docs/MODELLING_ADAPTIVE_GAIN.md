# modelling_adaptive_gain: the optimiser as a control system

`modelling_adaptive_gain` is modelling2 (docs/MODELLING2.md) with one step changed: the structure its key search
writes (each kind of event's key, which kinds of event are one kind of object, each kind's state field) is chosen by
an optimiser in which **every parameter has its own controller**, over the same continuous relaxation of the structure
as modelling_evolution_strategies (docs/MODELLING_EVOLUTION_STRATEGIES.md, `numbers/projinfer_relax`). Everything else
is modelling2's own, on modelling2's state. No AI and no money.

It comes from the owner's Iris model `~/chirp/iris_adaptive_gain` (each of 15 weights an item with its own Rprop
controller, momentum, and a bold driver on the gain).

## Switching to it

Use it in place of `modelling` or `modelling2` (never beside them: `check` says `two-modellings`):

```yaml
uses:
  modelling:
    use: modelling_adaptive_gain
    with:
      accept: all          # write each materialization the judge passes (else it waits for you in the Inbox)
      # seed: 0            # the draws' seed: a search is the same given its seed and its sample
      # samples: 8         # structures drawn a step for the gradient estimate
      # steps: 6           # steps a run at most
      # step: 0.5          # each parameter's first step size (Rprop moves each within 0.01 and 2)
      # momentum: 0.5      # the share of the last smoothed gradient kept
      # sign-z: 1          # standard errors a gradient estimate needs from zero before its parameter moves
      # gain: 1            # the bold driver's starting gain
      # patience: 5        # steps with no fall before the search is settled
      # thresholds: 0      # 1: a simultaneous perturbation a run on the inference's thresholds too
      # budget: 20         # seconds a run's search may take
```

Every modelling2 setting (`fitness`, `coverage`, `backfill`, `ignore-events`, `every`) is there too.

## What it shows

All of modelling2's parts, and:

| part | what it is |
|---|---|
| materialization `ag-parameter` | one item a parameter (a soft weight on one option of one structural choice): its step size, its gradient's last sign, its momentum, its phase (`growing`, `shrinking`, `still`, `settled`), told each time its phase changes |
| stocks `parameters-growing`, `parameters-shrinking`, `parameters-settled` | the parameters in each phase: the per-parameter controllers seen as stocks |
| stock `step-size` | the parameters' step sizes, their geometric mean |
| stock `gain` | the bold driver's gain |
| auxiliary `structure-loss` | the written structure's loss in bits |
| auxiliary `loss-fall` | the share the loss fell over the last run (negative when it rose): **the rate the loss falls** |
| auxiliary `search-open` | 1 while the search is not settled |
| goal `loss-falling` | loss-fall at or over 0: held by the **gain-adapter** (the bold driver) |
| goal `search-settled` | search-open at 0: held by the **improver** |
| flows | `steps-taken`, `steps-overshot`, `steps-settled`, `parameters-reopened` (parameters between phases); `step-sizes-grown`, `step-sizes-shrunk`; `gain-grown`, `gain-cut` |

## How it works

**The relaxation and the loss** are modelling_evolution_strategies' (see there): a logit for each option of each
choice the inference leaves (a key passing the key test, two classes as one kind when their key values are each
contained in the other's, a state field), the structure written the rounded one, the loss minus the Bayesian score of
the sample with 64 bits for every object breaking an invariant. Started from the inference's own options, it writes
what modelling2 writes.

**A step.** Draw `samples` structures from the soft weights (each choice's option with the chance its weight's share;
a join on with its weight) and score each. Each parameter's gradient of the expected loss is estimated by the score
function: each draw's loss against the draws' mean, times the gradient of its log-probability. Then:

- **the sign test**: a parameter moves only when its estimate is at least `sign-z` standard errors from zero;
- **Rprop with momentum**: the estimate is smoothed (`momentum`, the integral term: plain descent is a P controller,
  momentum makes it PI); while its sign holds from step to step the parameter's own step size grows 1.2 times, when it
  flips (an overshoot) it halves, within 0.01 and 2; the parameter moves against the sign by its step size times the
  gain;
- **the bold driver**: one gain over every parameter. A run whose loss fell grows it 1.1 times. A run whose loss rose
  turns `loss-falling` off, and the gain-adapter takes that run's step back (the parameters as they were) and halves
  the gain.

The search is settled when every step size is at its floor, or `patience` steps bring no fall; the key finder's next
run (the sample grown by a quarter) opens it again. The rounded structure is written only when it beats the
inference's own by 0.1% of the loss; drafts of classes whose chosen state field is none lose their state-field variant.

**Thresholds** (`thresholds: 1`): one simultaneous perturbation a run (SPSA: every threshold moved at once by plus or
minus its own step, an inference each way), each threshold then stepped by its own Rprop controller. Off by default:
the score alone prefers thresholds that join kinds sharing values, which loses a kind on the bench.

**An example.** Orders keyed by `order_id`, with a host of three values on each event, the key search passing `host` too. The parameter of
`order.paid`'s key `host` starts at -2. Draws that pick `host` merge the orders on a host, break the lifecycle
invariant many times and cost thousands of bits more than draws that keep `order_id`, so its estimate is clearly
positive (raising it raises the loss): the sign test passes, it moves down, and while the sign holds its step size
grows (`growing`); once it is pinned at the bottom the draws stop picking it, its estimate goes to zero and it is left
`still`. A parameter the draws disagree on (a state field that codes the sample about as well as none) fails the sign
test and stays where it is.

## What plays the Iris model's parts

| Iris model | here |
|---|---|
| the dataset (flowers) | the bounded sample of the event record (modelling2's store), no answer key |
| the labels | none: the teacher is ergostat's own check, the Bayesian score (prequential prediction of later events) with the invariants |
| 15 weights, each an item with its own controller | every structural option's logit, each an `ag-parameter` item with its own Rprop controller |
| the gradient (from the flowers' grading) | the score-function estimate from `samples` structures drawn from the soft weights |
| the sign test, Rprop's step, momentum | the same, per parameter |
| the bold driver's gain (up 5% while the loss falls, halved when it rises) | the same (up 10%), the halving its own block on the goal `loss-falling` |
| the goal (at most 5% misclassified) | `search-settled` and `loss-falling`, and modelling2's own goals |

## How it differs from modelling2

modelling2 takes each choice as its tests made it. This template treats the choices together and descends the
expected loss of the structure, each parameter at its own rate, from the inference's own structure; it writes another
structure only when that codes the sample in fewer bits without breaking an invariant. It costs more: a step scores
`samples` structures (each kind's code cached by what it holds), and the improver keeps stepping while the search is
open. It differs from modelling_evolution_strategies in using a gradient estimate per parameter, each with its own
controller, where the evolution strategy moves every parameter together along random directions with one step size.

## The bench

`research/materialization-inference/bench/methods_adaptive_gain.py` (`run(events, apply_to=None, budget_s=60, seed=0,
log=None, curve=None)`; the bold driver inline after each step; the anytime curve `(seconds, evaluations, best bits)`
told to `curve`):

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_adaptive_gain:run --only shared-101,numeric-101
```
