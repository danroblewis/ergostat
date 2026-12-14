# modelling_least_squares: modelling2 with a least-squares model of its own checks

`modelling_least_squares` is modelling2 (materializations inferred from the raw event record by programs, no AI, no money:
[MODELLING2.md](MODELLING2.md)) with one more loop, after the owner's Iris least-squares model
(`~/chirp/iris_least_squares`): a cheap linear model of what modelling2's validator will say about a candidate, fitted
by ridge least squares from normal equations kept as sums, solved small, its capacity raised only while it misses its
goal. It is used **instead of** `modelling` or `modelling2`, never beside them (`check` refuses two: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_least_squares
    with:
      accept: all          # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`: see
MODELLING2.md) and these:

| Setting | Default | What it does |
|---|---|---|
| `ridge` | 1 | λ: the cheap model's weights shrunk toward 0, every weight but the bias: `(XᵀX + λI) w = Xᵀy` |
| `target` | 0.1 | the error share the cheap model is held to (goal `screen-good`): of its newest 40 verdicts, each predicted before it was folded in, the share it got wrong |
| `screen` | 0.15 | a candidate the cheap model predicts at or under this (of passing the validator) is spared the check, while `screen-good` is met |
| `audit` | 0.2 | the share of those it would spare that are checked anyway, so verdicts keep coming where it is sure |
| `seed` | 1 | the audit's choice is a hash of the seed and the candidate: the same seed, the same choices |

Its state is its own: `<state>/modelling_least_squares/infer.db` (modelling2's is not read or written). Going back:
change the `use:` line; written materializations stay in your model as any materialization does.

## What you will see

Everything modelling2 shows (the materializations pages `ergostat.candidate`, `ergostat.key`, `ergostat.field`,
`ergostat.unexplained`, the Inbox under `accept: owner`), and on the modelling system's diagrams:

- stock **`labels-unsolved`**: verdicts folded into the sums since the cheap model was last solved (the data-version
  gate). Goal **`screen-current`** holds it at 0; block **`solver`** (a program) solves the sums.
- stock **`basis-degree`**: the cheap model's capacity (1 linear, 2 quadratic). Flow `degree-raised` into it.
- auxiliary **`screen-error`**: the cheap model's prequential error share (−1 until it has judged 10 verdicts). Goal
  **`screen-good`** holds it at or under `target`; block **`escalator`** (a program) raises the degree while it is
  missed, and at quadratic rests (exhausted: nothing is spared, every candidate checked, as modelling2 does).
- auxiliaries **`labels-summed`** (verdicts in the sums: the training set, kept as sums) and **`checks-spared`**.
- On each candidate validated or rejected by the check: its `features` (the example's x) and `predicted` (the cheap
  model's prediction before the verdict). A candidate spared is `rejected` with `screened: true` and the why
  ("the least-squares screen: predicted 0.04 ..."); it is drafted and judged again at the next key search.

## How it works

modelling2's validator is its expensive step: each drafted candidate's variants (full, its kinds as states, without
states, its main kind of event alone) compiled, folded over the sample's events of its families, and scored on held-out
time, the best kept or the candidate rejected. The key search, which drafted the candidate, already knows cheap things
about it. The cheap model predicts the validator's verdict (1 validated, 0 rejected) from ten of those, values only:

    log2 objects, log2 events, log2 events an object, log2 kinds of event, log2 states, log2 fields,
    key fields, families (source and type), links to other kinds, whether a field holds its state

**The normal equations as folds.** A linear fit `y ≈ w·φ(x)` by ridge least squares is `(XᵀX + λI) w = Xᵀy`, and
every entry of `XᵀX` and `Xᵀy` is a sum over the examples. So each verdict is folded into the sums and forgotten: the
whole training pass is summing. The sums are kept for the largest basis (quadratic: 1, the 10 features, and the 55
products of two, 66 in all); the linear basis is a prefix of it, so its equations are a corner of the same sums, and
raising the degree never needs an example again (as the Iris model keeps every monomial to degree 4 so that degree 2 is
always solvable). The solve is a 11×11 or 66×66 Gaussian elimination in pure Python: milliseconds.

**The teacher** is the validator itself. No answer key is read: the labels are ergostat's own expensive verdicts, and
the cheap model only decides where to spend them.

**Prequential.** Each verdict is predicted *before* it is folded in; `screen-error` is the share of the newest 40 it
got wrong. Only while that is at or under `target` does the screen spare anything, and then only candidates predicted
at or under `screen` (sure to fail), `audit` of them checked anyway. Off target, every candidate is checked: it is
modelling2. The validator always takes the folded candidates likeliest first, so the ones most likely to be written are
judged and written soonest.

**The regulator on capacity.** Like the Iris model's escalator: while the goal is missed with at least 10 verdicts
judged, the degree is raised (linear to quadratic: interactions such as "many objects *and* many kinds") and solved
from the same sums; its newest errors are cleared so the new capacity is judged afresh. At quadratic it rests, missing
its goal visibly on the page, rather than growing without end.

**An example.** On a record with readings, orders and their payments, the first 12 verdicts are checked with no
prediction. The solve finds two-object, one-kind candidates (a constant key, a pair of events) fail, and hundred-object,
four-kind ones pass. From the next search on, a candidate with 3 objects and 1 kind is predicted 0.03: spared, unless
the seed's hash picks it for an audit; a candidate with 180 objects and 5 kinds is predicted 0.94 and is checked
first.

**What plays the Iris model's parts.** Dataset: the candidates the validator has judged (kept only as sums). Labels:
its verdicts. Weights: `w`, solved from the sums. Capacity: the basis's degree. Training error: `screen-error`
(prequential, so held out by construction). λ: `ridge`.

**How it differs from modelling2.** Same key search, drafting, validation, writing, judge and healing (its functions are
modelling2's, called on its own state). The differences: the order the validator takes candidates in, the checks it
spares when sure, and the loop that keeps the cheap model honest. With the screen off target (the first verdicts, or a
record it cannot predict) it does exactly what modelling2 does.

**Why this framing.** Least squares wants a target that is a sum over examples and a model that is linear in fixed
features. Of the framings the brief offered, predicting a candidate's next event kind from its counts is already
what modelling2's held-out score does better (a prequential code of each object's next kind given its state), and
refitting candidate scores would only move a decision modelling2 already makes by bits. Predicting the expensive
check's verdict from what is known before it is the one place a linear model is cheap where the alternative is dear:
it orders the work (anytime: the likely materializations first) and spares checks that would only say no.

## Stage 2: the inferred materializations' stocks and flows, fitted

Least squares is most at home here. For each validated or written candidate with two states or more (block
**`dynamics-fitter`**, stock **`dynamics-due`** held at 0 by goal **`dynamics-current`**; `numbers/lsqdynamics.py`):

1. **Stocks and flows.** Its drafted materialization is folded over the sample's events of its families. Each state becomes a
   stock (the objects in it at the end of each bin of time), each transition a flow (moves per bin), and an object's
   first move an inflow from outside. A bin is a third of the median time an object stays in a state, from 24 to 400
   bins. Rare transitions (under 5% of a state's moves) are left out of the structure.
2. **The balance.** `stock(t) − stock(t−1) = Σ β·flow(t)` is fitted per stock by least squares. β comes out +1 for
   inflows and −1 for outflows, with R² near 1, when the kept flows account for the stock. What they do not account
   for is the residual, which is shown (`balance_r2`) and never dropped.
3. **The laws (first-order dynamics).** Each flow is a linear function of the stocks at the end of the bin before. An
   outflow is proportional to its source stock (`a → b` at `k·stock[a]`, a mean stay of `1/k`). An arrival from
   outside is a constant rate: it is reported, but in prediction it is a measured input, since arrivals are a
   disturbance. Each law is fitted from normal equations kept as sums and solved small.
4. **The regulator on capacity.** The bins are split in time: the first 60% are fitted, the next 20% judge the law,
   and the last 20% are held out. While first-order laws predict the judging bins no better than persistence (the
   stocks held where they were), the order is raised to 2 (a constant plus every stock). The higher order is kept only
   if it predicts better. Still no better at order 2, the fit is marked `exhausted`.
5. **Held out.** The stocks are simulated over the held-out bins from the fit's end, with each step's flows taken from
   the laws and the simulated stocks (an outflow never takes more than is there). `skill = 1 − SSE/SSE(persistence)`
   is taken over the states objects leave (above 0 is better than saying nothing changes), along with one-step-ahead
   skill and NRMSE against persistence. Auxiliary **`dynamics-skill`** is the median skill over the fitted candidates.

Each fitted candidate carries its `dynamics` (each flow's law per hour, its order, the held-out skill, the balance's
R²) and `dynamics_yaml`. That YAML drafts its stocks and flows as you would write them, with each flow's fitted law as
its `equation:`, marked inferred. It is shown on the candidate.

**Proposed to the judge.** Once the candidate is a written materialization and its dynamics beat persistence on held-out
time (skill above 0), the same stocks and flows go to the judge as an ordinary structure change (evidence
`dynamics:ITEM`, the candidate). The judge replays them on the record that comes **after** the change was made against
persistence: the new stocks with no flows, held where their record stood when the change was made (`judge.baseline`).
The new stocks have no readings of their own yet, so their counts are folded from the materialization's moves for the
window alone (`observe.folded_level`). A change that is better near its stocks, and no worse elsewhere, passes; with
`accept: all` (or `structure: auto`, since its stocks are its own) it is written, then scored again later
(`verify.py`) and reverted if it regresses. One that is worse fails and nothing is written. A candidate has one such
change at a time: it is proposed again only after a refit, once the last one failed, was inconclusive or regressed.

**Example** (the bench's `single` case, an order's lifecycle): 6 stocks and 6 flows, first-order, held out over 80
bins, skill 0.63 (NRMSE 0.27 against persistence's 0.44). On the `mix` case, of 15 candidates with dynamics, 8 beat
persistence on held-out time (a ticket 0.95, a CI run 0.78, a sequence 0.87 at order 2) and 1 ties it. 4 do worse (a run's steps,
whose stocks only fill within the sample's window, −172 for the worst; marked `exhausted` when even order 2 is no
better on the judging bins), and the rest have too few held-out bins to say.

## The benchmark

`research/materialization-inference/bench/methods_least_squares.py`, function `run(events, apply_to, budget_s, seed, log,
curve)`: modelling2's method with this validator, stopping when the budget is spent, and an anytime curve (seconds,
expensive checks spent, held-out bits the validated candidates save, validated, spared, degree, error).

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_least_squares:run --only single,composite2 --conditions names
```
