# modelling_kalman: materializations inferred by programs, each candidate decided by a Kalman filter

`modelling_kalman` infers the materializations the raw event record holds exactly as [modelling2](MODELLING2.md) does
(the fold, field profiles, key tests against chance, joins, drafting, the Bayesian score, the judge, the healer), with
programs only (no AI, no money). What differs is how a candidate materialization is decided. modelling2 validates a
candidate once, on the sample as it is when the candidate is drafted. modelling_kalman treats the candidate's structure
as a state to estimate: every new batch of events is a measurement, the estimate carries its own uncertainty, and the
candidate is decided only once that uncertainty is small. Use it **instead of** `modelling` or `modelling2`, never
beside them (`check` refuses two: `two-modellings`).

The code: the template `ergostat/library/templates/modelling_kalman/template.yaml`, its programs
`ergostat/library/run/modelling_kalman.py`, the filter `ergostat/numbers/projinfer_kalman.py`.

## Switching

```yaml
uses:
  modelling:
    use: modelling_kalman
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings and five of its own:

| Setting | Default | What it does |
|---|---|---|
| `accept` | owner | as modelling2: `all` writes each materialization the judge passes at once; owner: each waits in the Inbox |
| `fitness` | 0.95 | the least *estimated* share of the events a candidate reads that it must take with a key |
| `coverage` | 0.05 | the share of events read that may stay unexplained before the candidate finder stops drafting |
| `backfill` | 100000 | the first read starts this many events back from the record's end; never the whole record |
| `ignore-events` | [] | events left unexplained on purpose |
| `every` | 10s | how often new events are folded, and the least time between each step's runs |
| `uncertainty` | 0.01 | the goal: a candidate is decided once its trace(P) (over its three shares) is at or under this |
| `process-noise` | 0.0001 | Q: the variance a share may drift between batches; larger follows drift faster and settles less |
| `measurement-noise` | 1 | R's scale over a batch's binomial variance; larger trusts each batch less |
| `gate` | 0.999 | the innovation gate, as the chi-square probability an honest batch passes |
| `drift-after` | 3 | outlier batches in a row that count as drift (the level moved), not as outliers |

Then `ergostat check`, and restart (or let the engine reload). Its state is `<state>/modelling_kalman/infer.db`, apart
from modelling2's: switching between the two starts each from its own store.

## What you will see

- **The modelling system's diagrams.** Dynamics: modelling2's stocks (`fields-waiting`, `keys-due`,
  `candidates-folded`, `candidates-validated`, `candidates-written`, `unexplained-events`, `violations`,
  `materializations-drifting`) and one more, **`uncertainty`**: the sum of trace(P) over the candidates being estimated.
  New candidates and process noise fill it (`uncertainty-added`); each batch's evidence drains it (`evidence-learned`).
  The auxiliary **`innovation`** is the mean normalised innovation squared, per degree of freedom, of the newest
  updates: near 1 while the filter's model fits the record, large while the record drifts. Blocks: `profiler`,
  `key-finder`, `candidate-finder`, **`estimator`** (in modelling2's `validator`'s place, goal `candidates-checked`),
  `candidate-writer`, `drift-checker` (the filter on the written materializations, then modelling2's healer) and `judge`.
  The filter's settings are the estimator's and drift checker's run lines.
- **`/ergostat.candidate`**: each candidate's events carry `kalman`: its `estimate` and `variance` of each part, its
  `uncertainty` (trace(P)), `updates`, `outliers` (gated batches), `drifts`, `nis` and whether its innovations look
  `white`. A folded candidate says its estimate again each time its uncertainty halves; a decided one says why.
- `/ergostat.key`, `/ergostat.field`, `/ergostat.unexplained`, the Inbox and your `ergostat.yaml` (each written
  materialization stamped `# inferred:`) are as with modelling2.

## How the strategy works

Each candidate has a state of four structural parameters, each with a variance (the diagonal of P):

| part | measured on a batch as |
|---|---|
| `fit` | the share of the batch's events it reads that it takes with a key (its key's consistency on new events) |
| `clean` | one less the share of those events that are violations (refused, split, merged, rare moves) |
| `whole` | one less the share of its objects breaking a lifecycle constraint (born twice, born mid-life, ...) |
| `saved` | the bits an event its fold saves over leaving it unexplained, on held-out time |

The first look at a candidate chooses its variant as modelling2's validator does (full, kinds, without states, its
main kind of event alone: of those that pass, the fewest bits) and measures it on the whole sample. After that, each
time 20 or more new events of its families are sampled, the estimator folds the candidate over just those (a batch)
and measures the four again. The measurement noise R is the share's binomial variance at the batch's size (smoothed so
a perfect batch is never certain), the bits' 4/n.

- **Predict**: P grows by Q (a random walk: the true values may drift a little each batch).
- **Gate**: the innovation (measured less estimated) normalised by its expected spread, squared and summed, is
  chi-square; over the gate's quantile, the batch is an outlier and is not learned from.
- **Update**: each part moves by the gain K = P / (P + R) times its innovation, and P shrinks by (1 - K).
- **Drift**: `drift-after` outliers in a row is not noise but a moved level: P is reset to the prior and the batch
  learned from, so the estimate re-acquires the new level at once.
- **Decide**: once trace(P) over fit, clean and whole is at or under `uncertainty`: validated when fit is at least
  `fitness`, clean at least 0.99 and whole over a half; else rejected with the part that failed.

**An example.** A candidate `order` is drafted from 10 sampled events, all taken with a key. Its fit is estimated at
0.99, but with ten events the variance of each share is about 0.004 and trace(P) is about 0.013, over the goal of
0.01: it stays folded. The next batch of 40 events is also clean: trace(P) falls to about 0.001, and it is validated
and proposed. Later a collector misfires once and a batch has 40% of its events with no key: the normalised innovation
squared is over a hundred, far over the gate (about 16 for three parts), so the batch is gated and the estimate does not move. If the next two
batches look the same, that is drift: the filter re-acquires (fit now about 0.4), its settled estimate stops passing,
and the written materialization is marked drifting, for the healer to propose a repair through the judge.

The estimator rests when every candidate's uncertainty is under the goal and its innovations are white (no batch to
learn from: nothing to do), and wakes when new events are sampled. Nothing in it is random: given the same events it
decides the same.

## How it differs from modelling2

- modelling2 decides on one look: a candidate that passes on the sample it was drafted from is validated, even from a
  handful of events. modelling_kalman waits until the evidence is enough (`uncertainty`), so a thin candidate waits for
  more events, and a lucky one is not written on a small sample.
- modelling2 rejects on any violation in its sample; modelling_kalman estimates the violation share and allows it under
  1%, and an outlier batch (a misfire) moves nothing.
- Drift: modelling2's healer watches a written materialization's score with a CUSUM; modelling_kalman also tracks each
  written materialization's parameters with process noise, so a slow drift is followed and a sustained jump re-acquired,
  and a settled estimate that stops passing is drifting. The healer's repairs are modelling2's.

## Stage 2: stocks and flows

Once a materialization with states is written, its objects say how much work is where: each state is a stock (how many
objects are in it), and objects moving between states are flows. The **flow finder** (block `flow-finder`, every
`flows-every`) finds them from the data, as a Kalman filter too: it counts the written materialization's sampled objects in
each state on a grid of `flows-points` steps over the sample's span, and hands the four fullest states that move to the
structure finder modelling already vendors (sdlab's `kalman_lna`, `ergostat/library/templates/modelling/discover/`, run
through `numbers/discovery.py` as a program of its own, within `flows-budget` seconds). Its linear-noise Kalman filter
finds the flows between the states, their rates, a stock nobody measures between two (hidden), and a drift.

- Each finding is an item of **`/ergostat.discovery`** (found, still-found, gone), **inferred** (invariant 11), with
  its evidence (the log-likelihood the flow gains, its rate, the window).
- A flow found by three searches in a row with a strong gain is proposed to the **judge** as a structure change: the
  two states' stocks (each measured from the materialization: `sensor: {materialization: NAME, state: STATE}`) where the model
  lacks them, and the flow between them (measured as the objects entering its target state). The judge replays it
  on the record after it was made against persistence (the two stocks with no flow, held where they stood), their
  counts folded from the materialization's moves (SPEC §12e, *Stocks and flows drafted from a materialization's states*). Better:
  with `accept: all` it is written (scored again later, reverted if it regresses); worse: failed, never written.
- On the diagrams: the stock `materializations-unsearched` (written materializations whose events grew by a quarter since their
  states were searched), held at zero by the goal `flows-searched` that the `flow-finder` block serves, and the stock
  `structure-found` (the standing findings) with its flows `structure-findings` and `structure-gone`.

| Setting | Default | What it does |
|---|---|---|
| `flows-budget` | 60 | the seconds one search of a materialization's states may take |
| `flows-points` | 120 | the steps of the grid a materialization's states are counted on |
| `flows-every` | 10m | the least time between the flow finder's runs |

The structure finder needs numpy, scipy and numba: the optional extra (`uv tool install 'ergostat[discover]'`), never
installed at runtime and never imported by ergostat. Without it, `materializations-unsearched` reads zero and the flow
finder does nothing.

## The benchmark

`research/materialization-inference/bench/methods_kalman.py` (`run(events, apply_to=None, budget_s=60, seed=0, log=None,
curve=None, ...)`): the strategy under a wall-clock budget, with an anytime curve (seconds, filter evaluations, the
bits the validated candidates save so far) to `curve` and, when set, to the file `$PROJBENCH_CURVE` as JSON lines. At
the end of the events, the candidates not yet settled are decided on their estimate as it stands (the record will
bring no more evidence). Run it as `uv run python bench.py run --method methods_kalman:run` from that folder.

## Going back

Change `use: modelling_kalman` to `use: modelling2` (or `modelling`) and drop the five settings of its own. The
materializations it wrote stay in your model. Delete `<state>/modelling_kalman` to start afresh.
